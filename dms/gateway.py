"""DMS gateway (A-GRA ICD 8.2.5): MA <-> LA-CAL <-> this service <-> DDS over the air <-> other DMSs.

Handles the DMS Minimum Message Set on the CAL side:
  MA_TxDataPayloadCommand                -> MA_TxDataPayloadCommandStatus, wrapper written over the air
  MA_MessagingSubscriptionSettingCommand -> MA_MessagingSubscriptionSettingCommandStatus
  over-the-air wrapper                   -> MA_RxDataPayload
  MA_MessagingSubscriptionStatus at 1 Hz

Over the air every topic carries MA_DataPayloadWrapper (CDR) with the UCI message in EncodedPayload
as EXI. Pub/sub topics are named after the message; each DMS also reads "id_<SYSTEM UUID>" (RELIABLE).
Participants, writers and readers carry the SystemID UUID as UserData.

Not implemented: DDS-Security (the cyclonedds wheels ship no security plugins), the "Additional Comms
Capability" MUC (MA_DataDisseminationPlanMT) and UCI query filters on subscriptions.
"""
import asyncio
import datetime as dt
import logging
import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass

from cyclonedds.core import InstanceState, Policy, Qos, ReadCondition, SampleState, ViewState, GuardCondition, WaitSet
from cyclonedds.domain import Domain, DomainParticipant
from cyclonedds.pub import DataWriter
from cyclonedds.sub import DataReader
from cyclonedds.topic import Topic
from cyclonedds.util import duration
from lxml import etree

from client.lacal_client import LaCalClient
from dms import (ComparableRanking, DateTime, DestinationHandling, MA_DataPayloadWrapper, PayloadEncoding,
                 system_id_topic)
from dms.exi import ExiCodec, ExiError
from server import primitives
from server.omsjson import InvalidMessage, OmsJsonCodec

log = logging.getLogger("dms.gateway")

SCHEMA_VERSION = "006.0.ASK"
# ICD 8.2.5.5: RELIABLE by primitive, plus these three messages.
RELIABLE_MESSAGES = {"MA_SystemNotification", "OperatorNotification", "OperatorNotificationAck"}
DEDUP_SIZE = 4096
MATCH_WAIT_S = 1.0


def discovery_config(peers: list[str] | None = None, transport: str = "udp") -> str | None:
    """Cyclone DDS XML for static discovery (ICD 8.2.5.8) and the transport; None keeps the defaults."""
    if not peers and transport == "udp":
        return None
    general = f"<Transport>{transport}</Transport>" + ("<AllowMulticast>false</AllowMulticast>" if peers else "")
    discovery = ""
    if peers:
        discovery = "<Discovery><Peers>" + "".join(f'<Peer address="{p}"/>' for p in peers) + "</Peers></Discovery>"
    return f"<CycloneDDS><Domain><General>{general}</General>{discovery}</Domain></CycloneDDS>"


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def to_wire_time(text: str) -> DateTime:
    value = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    whole = value.replace(microsecond=0)
    return DateTime(sec=int(whole.timestamp()), nanosec=value.microsecond * 1000)


def from_wire_time(value: DateTime) -> str:
    moment = dt.datetime.fromtimestamp(value.sec, dt.timezone.utc)
    return f"{moment:%Y-%m-%dT%H:%M:%S}.{value.nanosec:09d}Z"


def _expired(value: DateTime | None) -> bool:
    if value is None:
        return False
    return value.sec < int(dt.datetime.now(dt.timezone.utc).timestamp())


@dataclass
class Subscription:
    topic: str
    subscription_id: str
    originators: set[bytes]
    active: bool = True


class DmsGateway:
    def __init__(self, client: LaCalClient, codec: OmsJsonCodec, exi: ExiCodec, cal_topic: str,
                 domain: int = 0, system_uuid: str | None = None, dds_config: str | None = None,
                 rx_decoder=None):
        self.client, self.codec, self.exi, self.cal_topic = client, codec, exi, cal_topic
        # Decodes over-the-air payloads. Pass a dms.exi_worker.IsolatedExiDecoder to keep untrusted input
        # out of this process; the default decodes in-process with ``exi``.
        self.rx_decoder = rx_decoder or exi
        self.domain = domain
        self.system_uuid = system_uuid or client.system_uuid
        self.system_bytes = uuid.UUID(self.system_uuid).bytes
        self.dds_config = dds_config
        self.subscriptions: dict[str, Subscription] = {}   # SubscriptionID -> Subscription
        self.stats = {"tx": 0, "tx_rejected": 0, "rx": 0, "rx_duplicate": 0, "rx_dropped": 0}
        self._seen: OrderedDict[tuple[bytes, bytes], None] = OrderedDict()
        self._writers: dict[str, DataWriter] = {}
        self._readers: dict[str, tuple[DataReader, ReadCondition]] = {}
        self._topics: dict[str, Topic] = {}
        self._lock = threading.Lock()
        self._running = False
        self._tasks: list[asyncio.Task] = []
        self._message_types: dict[str, str] = {}
        userdata = Policy.Userdata(self.system_bytes)
        self._userdata = userdata
        self._reliable = Qos(Policy.Reliability.Reliable(1_000_000_000), Policy.History.KeepLast(100), userdata)
        self._best_effort = Qos(Policy.Reliability.BestEffort, Policy.History.KeepLast(10), userdata)

    # ------------------------------------------------------------------ lifecycle
    async def start(self) -> None:
        self.loop = asyncio.get_running_loop()
        self._domain_obj = Domain(self.domain, self.dds_config) if self.dds_config else None
        self.dp = DomainParticipant(self.domain, qos=Qos(self._userdata))
        self._waitset = WaitSet(self.dp)
        self._wakeup = GuardCondition(self.dp)
        self._waitset.attach(self._wakeup)
        self._running = True
        self._thread = threading.Thread(target=self._rx_loop, name="dms-rx", daemon=True)
        self._thread.start()
        self._add_reader(system_id_topic(self.system_uuid), reliable=True)
        for enum_value in self._message_type_enum():
            self._message_types[enum_value.replace("_", "")] = enum_value
        await self.client.subscribe("MA_MessagingSubscriptionSettingCommand", self.cal_topic, self.on_setting)
        await self.client.subscribe("MA_TxDataPayloadCommand", self.cal_topic, self.on_tx)
        self._tasks.append(asyncio.create_task(self._status_loop()))
        log.info("DMS gateway on DDS domain %d as %s", self.domain, self.system_uuid)

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        self._running = False
        self._wakeup.set(True)
        await asyncio.to_thread(self._thread.join, 2.0)
        self._readers.clear()
        self._writers.clear()
        self.dp = None  # entities are deleted when garbage collected

    def _message_type_enum(self) -> list[str]:
        for qname, xsd_type in self.codec.xs.maps.types.items():
            if qname.endswith("}MessageTypeEnum"):
                return list(xsd_type.enumeration or [])
        return []

    # ------------------------------------------------------------------ CAL helpers
    def _message(self, name: str, data: dict) -> dict:
        return {name: {
            "SecurityInformation": {"Classification": "U", "OwnerProducer": [{"GovernmentIdentifier": "USA"}]},
            "MessageHeader": {"SystemID": {"UUID": self.system_uuid}, "Timestamp": _now_iso(),
                              "SchemaVersion": SCHEMA_VERSION, "Mode": "LIVE"},
            "MessageData": data,
        }}

    async def _status(self, name: str, command_id: str, state: str, **extra) -> None:
        await self.client.publish(self.cal_topic, self._message(name, {
            "CommandID": {"UUID": command_id}, "CommandProcessingState": state, **extra}))

    # ------------------------------------------------------------------ DDS entities
    def _topic(self, name: str, reliable: bool) -> Topic:
        topic = self._topics.get(name)
        if topic is None:
            topic = self._topics[name] = Topic(self.dp, name, MA_DataPayloadWrapper,
                                               qos=self._reliable if reliable else self._best_effort)
        return topic

    @staticmethod
    def _is_reliable(message_name: str) -> bool:
        return message_name in RELIABLE_MESSAGES or primitives.is_reliable(message_name)

    def _add_reader(self, name: str, reliable: bool) -> None:
        if name in self._readers:
            return
        reader = DataReader(self.dp, self._topic(name, reliable), qos=self._reliable if reliable else self._best_effort)
        condition = ReadCondition(reader, SampleState.Any | ViewState.Any | InstanceState.Any)
        with self._lock:
            self._readers[name] = (reader, condition)
        self._waitset.attach(condition)
        self._wakeup.set(True)

    def _remove_reader(self, name: str) -> None:
        with self._lock:
            entry = self._readers.pop(name, None)
        if entry:
            self._waitset.detach(entry[1])

    async def _writer(self, name: str, reliable: bool) -> DataWriter:
        """Writer for a topic; a new one gets a moment to match, or its first samples would be lost."""
        writer = self._writers.get(name)
        if writer is None:
            writer = self._writers[name] = DataWriter(self.dp, self._topic(name, reliable),
                                                      qos=self._reliable if reliable else self._best_effort)
            deadline = self.loop.time() + MATCH_WAIT_S
            while not writer.get_matched_subscriptions() and self.loop.time() < deadline:
                await asyncio.sleep(0.01)
        return writer

    def _subscriber_ids(self, writer: DataWriter) -> list[str]:
        """SystemIDs of the readers matched to a writer, from their UserData (ICD 8.2.5)."""
        found = []
        for handle in writer.get_matched_subscriptions():
            endpoint = writer.get_matched_subscription_data(handle)
            data = endpoint.qos[Policy.Userdata].data if endpoint and Policy.Userdata in endpoint.qos else b""
            if len(data) == 16 and bytes(data) != self.system_bytes:
                found.append(str(uuid.UUID(bytes=bytes(data))))
        return found

    # ------------------------------------------------------------------ transmit
    async def on_tx(self, name: str, msg: dict) -> None:
        data = next(iter(msg.values()))["MessageData"]
        command_id = data["CommandID"]["UUID"]
        status = "MA_TxDataPayloadCommandStatus"
        destinations = [d["UUID"] for d in data.get("SpecificDestinationID", [])]
        specific_only = data["DestinationRouting"] == "SPECIFIC_DESTINATION_ONLY"
        try:
            if data["CommandState"] != "NEW":
                raise ValueError(f"CommandState {data['CommandState']} is not supported")
            if specific_only and not destinations:
                raise ValueError("SPECIFIC_DESTINATION_ONLY without SpecificDestinationID")
            expiry = to_wire_time(data["MessageExpiry"]) if data.get("MessageExpiry") else None
            if _expired(expiry):
                raise ValueError("message already expired")
            xml = bytes.fromhex(data["EncodedPayload"])
            root = etree.fromstring(xml)
            self.codec.validate_xml(root)
            payload = self.exi.encode(xml)
        except (ValueError, KeyError, InvalidMessage, ExiError, etree.XMLSyntaxError) as exc:
            log.warning("rejecting MA_TxDataPayloadCommand: %s", exc)
            self.stats["tx_rejected"] += 1
            await self._status(status, command_id, "REJECTED")
            return
        await self._status(status, command_id, "ACCEPTED")

        message_name = etree.QName(root).localname
        wrapper = MA_DataPayloadWrapper(
            payload_id=uuid.UUID(command_id).bytes,
            originator_id=self.system_bytes,
            message_name=message_name,
            priority=ComparableRanking(data["Priority"]["Priority"], data["Priority"]["PrecedenceWithinPriority"]),
            timestamp=to_wire_time(data["Timestamp"]),
            message_expiry=expiry,
            destination_routing=DestinationHandling[data["DestinationRouting"]],
            specific_destination_ids=[uuid.UUID(d).bytes for d in destinations],
            encoding=PayloadEncoding.EXI,
            encoded_payload=list(payload),
        )
        results: dict[str, str] = {}
        if not specific_only:
            writer = await self._writer(message_name, self._is_reliable(message_name))
            # Without named destinations the targets are the subscribers matched on the topic.
            for system in self._subscriber_ids(writer):
                results[system] = "SUCCESS_NO_EXPECTED_ACK"
            writer.write(wrapper)
        for destination in destinations:
            writer = await self._writer(system_id_topic(destination), reliable=True)
            if writer.get_matched_subscriptions():
                writer.write(wrapper)
                results[destination] = "SUCCESS_NO_EXPECTED_ACK"
            else:
                results[destination] = "FAIL_UNSENT"
        self.stats["tx"] += 1
        if results:
            await self._status(status, command_id, "ACCEPTED", DestinationTransmissionStatus=[
                {"TransmissionStatus": state, "SpecificDestinationID": {"UUID": system}}
                for system, state in results.items()])

    # ------------------------------------------------------------------ subscriptions
    async def on_setting(self, name: str, msg: dict) -> None:
        data = next(iter(msg.values()))["MessageData"]
        command_id = data["CommandID"]["UUID"]
        status = "MA_MessagingSubscriptionSettingCommandStatus"
        adds, changes = data.get("AddTopicSubscription", []), data.get("ChangeTopicSubscription", [])
        if data["CommandState"] != "NEW" or any("SubscriptionFilterType" in s for s in adds) \
                or any(c["SubscriptionID"]["UUID"] not in self.subscriptions for c in changes):
            log.warning("rejecting subscription command %s", command_id)
            await self._status(status, command_id, "REJECTED")
            return
        for sub in adds:
            entry = Subscription(sub["Topic"], sub["SubscriptionID"]["UUID"],
                                 {uuid.UUID(o["UUID"]).bytes for o in sub.get("DataPayloadOriginatorID", [])})
            self.subscriptions[entry.subscription_id] = entry
            self._add_reader(entry.topic, self._is_reliable(entry.topic))
        for change in changes:
            sub_id, kind = change["SubscriptionID"]["UUID"], change["SubscriptionChangeType"]
            if kind == "DELETE":
                removed = self.subscriptions.pop(sub_id)
                if not any(s.topic == removed.topic for s in self.subscriptions.values()):
                    self._remove_reader(removed.topic)
            else:
                self.subscriptions[sub_id].active = kind == "ACTIVATE"
        await self._status(status, command_id, "ACCEPTED")

    async def _status_loop(self) -> None:
        while True:
            topics = [{"Topic": s.topic, "SubscriptionID": {"UUID": s.subscription_id}}
                      for s in self.subscriptions.values() if s.active]
            await self.client.publish(self.cal_topic, self._message(
                "MA_MessagingSubscriptionStatus", {"TopicSubscription": topics} if topics else {}))
            await asyncio.sleep(1.0)

    # ------------------------------------------------------------------ receive
    def _rx_loop(self) -> None:  # dms-rx thread
        while self._running:
            self._waitset.wait(duration(milliseconds=200))
            self._wakeup.set(False)
            with self._lock:
                readers = list(self._readers.items())
            for topic, (reader, _) in readers:
                try:
                    for sample in reader.take(64):
                        if sample.sample_info.valid_data:
                            self.loop.call_soon_threadsafe(self._schedule_rx, topic, sample)
                except Exception:  # keep the thread alive
                    log.exception("DDS receive failed on %s", topic)

    def _schedule_rx(self, topic: str, sample: MA_DataPayloadWrapper) -> None:
        task = asyncio.create_task(self.on_wrapper(topic, sample))
        self._tasks.append(task)
        task.add_done_callback(self._tasks.remove)

    def _wanted(self, topic: str, sample: MA_DataPayloadWrapper) -> bool:
        if topic.startswith("id_"):
            return True
        if sample.destination_routing == DestinationHandling.SPECIFIC_DESTINATION_ONLY:
            return False
        origin = bytes(sample.originator_id)
        return any(s.active and s.topic == topic and (not s.originators or origin in s.originators)
                   for s in self.subscriptions.values())

    def _is_duplicate(self, sample: MA_DataPayloadWrapper) -> bool:
        """A message can arrive on both its topic and the SpecificDestination topic (ICD 8.2.5)."""
        key = (bytes(sample.originator_id), bytes(sample.payload_id))
        if key in self._seen:
            return True
        self._seen[key] = None
        if len(self._seen) > DEDUP_SIZE:
            self._seen.popitem(last=False)
        return False

    def _message_type(self, message_name: str) -> str:
        return self._message_types[message_name.replace("_", "").upper()]

    async def on_wrapper(self, topic: str, sample: MA_DataPayloadWrapper) -> None:
        if bytes(sample.originator_id) == self.system_bytes or not self._wanted(topic, sample):
            return
        if self._is_duplicate(sample):
            self.stats["rx_duplicate"] += 1
            return
        try:
            # MA-L1-011: a message topic carries only messages of that name.
            if not topic.startswith("id_") and sample.message_name != topic:
                raise ValueError(f"message {sample.message_name} on topic {topic}")
            if _expired(sample.message_expiry):
                raise ValueError("message expired")
            payload = bytes(sample.encoded_payload)
            if sample.encoding == PayloadEncoding.EXI:
                xml = await asyncio.to_thread(self.rx_decoder.decode, payload)
            elif sample.encoding == PayloadEncoding.NONE:
                xml = payload
            else:
                raise ValueError(f"unsupported encoding {sample.encoding}")
            root = etree.fromstring(xml)
            if etree.QName(root).localname != sample.message_name:
                raise ValueError(f"payload is {etree.QName(root).localname}, wrapper says {sample.message_name}")
            self.codec.validate_xml(root)  # EXI has no integrity check
            message_type = self._message_type(sample.message_name)
        except (ValueError, KeyError, InvalidMessage, ExiError, etree.XMLSyntaxError) as exc:
            log.warning("dropping over-the-air message on %s: %s", topic, exc)
            self.stats["rx_dropped"] += 1
            return
        data = {
            "RxDataPayloadID": {"UUID": str(uuid.uuid4())},
            "DataPayloadOriginatorID": {"UUID": str(uuid.UUID(bytes=bytes(sample.originator_id)))},
            "EncodedPayload": etree.tostring(root, xml_declaration=True, encoding="UTF-8").hex().upper(),
            "Timestamp": from_wire_time(sample.timestamp),
            "MessageType": message_type,
            "Priority": {"Priority": sample.priority.priority,
                         "PrecedenceWithinPriority": sample.priority.precedence_within_priority},
            "DestinationRouting": sample.destination_routing.name,
        }
        if sample.message_expiry is not None:
            data["MessageExpiry"] = from_wire_time(sample.message_expiry)
        if sample.specific_destination_ids:
            data["SpecificDestinationID"] = [{"UUID": str(uuid.UUID(bytes=bytes(d)))}
                                             for d in sample.specific_destination_ids]
        await self.client.publish(self.cal_topic, self._message("MA_RxDataPayload", data))
        self.stats["rx"] += 1
