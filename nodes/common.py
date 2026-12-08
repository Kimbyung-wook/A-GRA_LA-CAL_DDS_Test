"""Helpers shared by the demo nodes: UCI message envelopes and EncodedPayload handling."""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lxml import etree  # noqa: E402

from client.messages import SCHEMA_VERSION, body, new_uuid, now_iso, uci_message  # noqa: E402,F401
from server.omsjson import OmsJsonCodec  # noqa: E402

DEFAULT_URL = "ws://127.0.0.1:8765"
DMS_TOPIC = "ms.dms"


def message_type_enum(message_name: str) -> str:
    """SystemStatus -> SYSTEM_STATUS (MessageTypeEnum naming)."""
    name = message_name.removeprefix("MA_")
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", name).upper()


def encode_payload(codec: OmsJsonCodec, msg: dict) -> str:
    """UCI message -> UTF-8 XML -> hexBinary (MS L1 Volume: EncodedPayload across the L1 boundary)."""
    return codec.to_xml_bytes(msg).hex().upper()


def decode_payload(codec: OmsJsonCodec, hex_text: str) -> dict:
    root = etree.fromstring(bytes.fromhex(hex_text))
    codec.validate_xml(root)
    return codec.xml_to_json(root)
