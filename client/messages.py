"""A-GRA (UCI) message helpers for CAL Clients: the header every message carries.

Standard library only, like the rest of the client/ folder.
"""
from __future__ import annotations

import datetime as dt
import uuid

SCHEMA_VERSION = "006.0.ASK"


def now_iso() -> str:
    """Current UTC time as an xs:dateTime with microseconds."""
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def new_uuid() -> str:
    return str(uuid.uuid4())


def uci_message(name: str, system_uuid: str, message_data: dict) -> dict:
    """Wrap MessageData with the mandatory SecurityInformation and MessageHeader."""
    return {name: {
        "SecurityInformation": {"Classification": "U", "OwnerProducer": [{"GovernmentIdentifier": "USA"}]},
        "MessageHeader": {"SystemID": {"UUID": system_uuid}, "Timestamp": now_iso(),
                          "SchemaVersion": SCHEMA_VERSION, "Mode": "LIVE"},
        "MessageData": message_data,
    }}


def body(msg: dict) -> dict:
    """MessageData of an OMS JSON message."""
    return next(iter(msg.values()))["MessageData"]
