"""DMS (Decentralized Messaging Service, A-GRA ICD 8.2.5) support code.

Generated IDL bindings live in dms/generated (regenerate with tools/gen_idl.py). idlc emits
absolute imports of the top-level IDL module (``import AGRA``), so that folder is put on sys.path.
"""
import sys
from pathlib import Path

_GEN = str(Path(__file__).resolve().parent / "generated")
if _GEN not in sys.path:
    sys.path.insert(0, _GEN)

from AGRA.DMS import (  # noqa: E402
    ComparableRanking,
    DateTime,
    DestinationHandling,
    MA_DataPayloadWrapper,
    PayloadEncoding,
)

__all__ = [
    "ComparableRanking",
    "DateTime",
    "DestinationHandling",
    "MA_DataPayloadWrapper",
    "PayloadEncoding",
    "system_id_topic",
]


def system_id_topic(uuid: str) -> str:
    """SpecificDestination topic name for a SystemID (ICD 8.2.5): "id_" + upper case, "-" -> "_"."""
    return "id_" + uuid.upper().replace("-", "_")
