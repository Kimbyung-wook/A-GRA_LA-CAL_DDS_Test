"""DMS gateway: MA on one system -> LA-CAL -> gateway -> DDS -> gateway -> LA-CAL -> MA on another system."""
import asyncio
import random
import uuid

import pytest
from lxml import etree

from client.lacal_client import LaCalClient
from dms import MA_DataPayloadWrapper, system_id_topic
from dms.exi import DEFAULT_LIB, DEFAULT_SCHEMAS, ExiCodec
from dms.exi_worker import IsolatedExiDecoder
from dms.gateway import DmsGateway, discovery_config, from_wire_time, to_wire_time
from server.omsjson import OmsJsonCodec
from tests.helpers import start_server
from tools.json_skeleton import SkeletonBuilder

built = DEFAULT_LIB.exists() and all(p.exists() for p in DEFAULT_SCHEMAS)
needs_build = pytest.mark.skipif(not built, reason="run: uv run python tools/build_exi.py")

TOPIC = "t.dms"
SYSTEM_A = "aaaaaaaa-0000-4000-8000-000000000001"
SYSTEM_B = "bbbbbbbb-0000-4000-8000-000000000002"


async def wait_for(predicate, timeout=5.0):
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        if asyncio.get_running_loop().time() > deadline:
            return False
        await asyncio.sleep(0.01)
    return True


def test_wire_time_round_trip():
    assert from_wire_time(to_wire_time("2026-11-08T04:58:00.102Z")) == "2026-11-08T04:58:00.102000000Z"


def test_discovery_config():
    assert discovery_config() is None
    xml = discovery_config(["10.0.0.1"], "tcp")
    assert etree.fromstring(xml).find(".//Peer").get("address") == "10.0.0.1"
    assert etree.fromstring(xml).findtext(".//Transport") == "tcp"
    assert etree.fromstring(xml).findtext(".//AllowMulticast") == "false"


@pytest.fixture(scope="module")
def exi():
    with ExiCodec() as codec:
        yield codec


@pytest.fixture(scope="module")
def rx_decoder():
    """Over-the-air payloads decode in a separate, memory-capped process, as in nodes/node_dms.py."""
    if not built:
        pytest.skip("run: uv run python tools/build_exi.py")
    with IsolatedExiDecoder() as decoder:
        yield decoder


@pytest.fixture
async def systems(agra_codec, exi, rx_decoder):
    """Two CAL Servers with no link between them, so only the gateways' DDS path can carry messages."""
    domain = random.randint(201, 230)
    a_srv = await start_server(agra_codec, server_id="a")
    b_srv = await start_server(agra_codec, server_id="b")
    ma_a = LaCalClient(f"ws://127.0.0.1:{a_srv.port}", "svc_a")
    ma_b = LaCalClient(f"ws://127.0.0.1:{b_srv.port}", "svc_a")
    dms_a = LaCalClient(f"ws://127.0.0.1:{a_srv.port}", "svc_b")
    dms_b = LaCalClient(f"ws://127.0.0.1:{b_srv.port}", "svc_b")
    for client in (ma_a, ma_b, dms_a, dms_b):
        await client.connect()
    gw_a = DmsGateway(dms_a, agra_codec, exi, TOPIC, domain=domain, system_uuid=SYSTEM_A, rx_decoder=rx_decoder)
    gw_b = DmsGateway(dms_b, agra_codec, exi, TOPIC, domain=domain, system_uuid=SYSTEM_B, rx_decoder=rx_decoder)
    await gw_a.start()
    await gw_b.start()
    yield ma_a, ma_b, gw_a, gw_b
    await gw_a.stop()
    await gw_b.stop()
    for client in (ma_a, ma_b, dms_a, dms_b):
        await client.close()
    await a_srv.stop()
    await b_srv.stop()


def _tx(codec, inner_name, routing="TOPIC_AND_SPECIFIC_DESTINATION", destinations=(), mutate=None):
    builder = SkeletonBuilder(codec)
    inner = builder.message(inner_name)
    msg = builder.message("MA_TxDataPayloadCommand")
    data = msg["MA_TxDataPayloadCommand"]["MessageData"]
    data["CommandID"]["UUID"] = str(uuid.uuid4())
    data["EncodedPayload"] = codec.to_xml_bytes(inner).hex().upper()
    data["DestinationRouting"] = routing
    data.pop("MessageExpiry", None)
    if destinations:
        data["SpecificDestinationID"] = [{"UUID": d} for d in destinations]
    else:
        data.pop("SpecificDestinationID", None)
    if mutate:
        mutate(data)
    return msg, data["CommandID"]["UUID"], inner


async def _subscribe(codec, ma, topic):
    msg = SkeletonBuilder(codec).message("MA_MessagingSubscriptionSettingCommand")
    data = msg["MA_MessagingSubscriptionSettingCommand"]["MessageData"]
    data["CommandID"]["UUID"] = str(uuid.uuid4())
    data.pop("ChangeTopicSubscription", None)
    data["AddTopicSubscription"] = [{"Topic": topic, "SubscriptionID": {"UUID": str(uuid.uuid4())}}]
    await ma.publish(TOPIC, msg)
    return data["AddTopicSubscription"][0]["SubscriptionID"]["UUID"]


class Collect:
    def __init__(self):
        self.status, self.rx, self.sub_status = [], [], []

    async def attach(self, ma):
        await ma.subscribe("MA_TxDataPayloadCommandStatus", TOPIC, lambda n, m: self.status.append(self.data(m)))
        await ma.subscribe("MA_RxDataPayload", TOPIC, lambda n, m: self.rx.append(self.data(m)))
        await ma.subscribe("MA_MessagingSubscriptionSettingCommandStatus", TOPIC,
                           lambda n, m: self.sub_status.append(self.data(m)))
        return self

    @staticmethod
    def data(msg):
        return next(iter(msg.values()))["MessageData"]

    def states(self, command_id):
        return [s for s in self.status if s["CommandID"]["UUID"] == command_id]


@needs_build
async def test_specific_destination_end_to_end(agra_codec, systems):
    ma_a, ma_b, gw_a, gw_b = systems
    a, b = await Collect().attach(ma_a), await Collect().attach(ma_b)
    msg, cid, inner = _tx(agra_codec, "SystemStatus", "SPECIFIC_DESTINATION_ONLY", [SYSTEM_B])
    await ma_a.publish(TOPIC, msg)
    assert await wait_for(lambda: b.rx), gw_a.stats
    rx = b.rx[0]
    assert rx["MessageType"] == "SYSTEM_STATUS"
    assert rx["DataPayloadOriginatorID"]["UUID"] == SYSTEM_A
    assert rx["SpecificDestinationID"] == [{"UUID": SYSTEM_B}]
    root = etree.fromstring(bytes.fromhex(rx["EncodedPayload"]))
    agra_codec.validate_xml(root)
    assert agra_codec.xml_to_json(root) == agra_codec.xml_to_json(etree.fromstring(agra_codec.to_xml_bytes(inner)))
    assert await wait_for(lambda: len(a.states(cid)) == 2)
    assert a.states(cid)[0]["CommandProcessingState"] == "ACCEPTED"
    assert a.states(cid)[1]["DestinationTransmissionStatus"] == [
        {"TransmissionStatus": "SUCCESS_NO_EXPECTED_ACK", "SpecificDestinationID": {"UUID": SYSTEM_B}}]


@needs_build
async def test_topic_subscription_and_duplicate_filter(agra_codec, systems):
    ma_a, ma_b, gw_a, gw_b = systems
    a, b = await Collect().attach(ma_a), await Collect().attach(ma_b)
    await _subscribe(agra_codec, ma_b, "MA_RxDataPayload")
    assert await wait_for(lambda: b.sub_status and b.sub_status[0]["CommandProcessingState"] == "ACCEPTED")
    # Delivered through both the message topic and id_<B>: MA must see it once.
    msg, cid, _ = _tx(agra_codec, "MA_RxDataPayload", destinations=[SYSTEM_B])
    await ma_a.publish(TOPIC, msg)
    assert await wait_for(lambda: gw_b.stats["rx"] == 1), (gw_a.stats, gw_b.stats)
    assert await wait_for(lambda: len(b.rx) == 1)
    await asyncio.sleep(0.3)
    assert len(b.rx) == 1


@needs_build
async def test_subscription_status_is_published(agra_codec, systems):
    _, ma_b, _, _ = systems
    seen = []
    await ma_b.subscribe("MA_MessagingSubscriptionStatus", TOPIC, lambda n, m: seen.append(Collect.data(m)))
    assert await wait_for(lambda: seen, 3.0)
    sub_id = await _subscribe(agra_codec, ma_b, "SystemStatus")
    assert await wait_for(lambda: seen[-1].get("TopicSubscription"), 3.0)
    assert seen[-1]["TopicSubscription"][0]["SubscriptionID"]["UUID"] == sub_id


@needs_build
async def test_unsubscribed_topic_is_not_delivered(agra_codec, systems):
    ma_a, ma_b, gw_a, gw_b = systems
    b = await Collect().attach(ma_b)
    msg, _, _ = _tx(agra_codec, "SystemStatus")
    await ma_a.publish(TOPIC, msg)
    await asyncio.sleep(0.5)
    assert not b.rx and gw_b.stats["rx"] == 0


@needs_build
async def test_unreachable_destination_reports_fail(agra_codec, systems):
    ma_a, _, gw_a, _ = systems
    a = await Collect().attach(ma_a)
    nobody = "cccccccc-0000-4000-8000-000000000003"
    msg, cid, _ = _tx(agra_codec, "SystemStatus", "SPECIFIC_DESTINATION_ONLY", [nobody])
    await ma_a.publish(TOPIC, msg)
    assert await wait_for(lambda: len(a.states(cid)) == 2)
    assert a.states(cid)[1]["DestinationTransmissionStatus"][0]["TransmissionStatus"] == "FAIL_UNSENT"


@needs_build
@pytest.mark.parametrize("mutate", [
    lambda d: d.update(EncodedPayload="00"),                              # not XML
    lambda d: d.update(CommandState="CANCEL"),
    lambda d: d.update(MessageExpiry="2001-01-01T00:00:00Z"),
])
async def test_bad_commands_are_rejected(agra_codec, systems, mutate):
    ma_a, _, gw_a, _ = systems
    a = await Collect().attach(ma_a)
    msg, cid, _ = _tx(agra_codec, "SystemStatus", mutate=mutate)
    await ma_a.publish(TOPIC, msg)
    assert await wait_for(lambda: a.states(cid))
    assert a.states(cid)[0]["CommandProcessingState"] == "REJECTED"
    assert gw_a.stats["tx"] == 0


@needs_build
async def test_corrupted_over_the_air_payload_is_dropped(agra_codec, exi, systems):
    _, ma_b, gw_a, gw_b = systems
    b = await Collect().attach(ma_b)
    msg, cid, _ = _tx(agra_codec, "SystemStatus", "SPECIFIC_DESTINATION_ONLY", [SYSTEM_B])
    data = msg["MA_TxDataPayloadCommand"]["MessageData"]
    payload = bytes.fromhex(data["EncodedPayload"])
    from dms import ComparableRanking, DateTime, DestinationHandling, PayloadEncoding
    good = list(exi.encode(payload))
    base = dict(originator_id=uuid.UUID(SYSTEM_A).bytes, priority=ComparableRanking(0, 0),
                timestamp=DateTime(1_700_000_000, 0), message_expiry=None,
                destination_routing=DestinationHandling.SPECIFIC_DESTINATION_ONLY,
                specific_destination_ids=[uuid.UUID(SYSTEM_B).bytes], encoding=PayloadEncoding.EXI)
    topic = system_id_topic(SYSTEM_B)
    await gw_b.on_wrapper(topic, MA_DataPayloadWrapper(payload_id=uuid.uuid4().bytes, message_name="SystemStatus",
                                                       encoded_payload=[0xFF, 0, 1], **base))
    await gw_b.on_wrapper(topic, MA_DataPayloadWrapper(payload_id=uuid.uuid4().bytes, message_name="Wrong",
                                                       encoded_payload=good, **base))
    assert gw_b.stats["rx_dropped"] == 2 and not b.rx
    await gw_b.on_wrapper(topic, MA_DataPayloadWrapper(payload_id=uuid.uuid4().bytes, message_name="SystemStatus",
                                                       encoded_payload=good, **base))
    assert await wait_for(lambda: b.rx)


def test_message_types_cover_all_messages(agra_codec):
    gateway = DmsGateway.__new__(DmsGateway)
    gateway.codec = agra_codec
    table = {v.replace("_", ""): v for v in gateway._message_type_enum()}
    gateway._message_types = table
    missing = [n for n in agra_codec.message_names() if n.replace("_", "").upper() not in table]
    assert not missing, missing[:10]
