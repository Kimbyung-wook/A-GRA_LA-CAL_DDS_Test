"""Client side of the OMS WebSocket Protocol (OWP 1.0): parsing operations from the server.

Standard library only, so that the client/ folder can be copied into another project. The
server side (client operations, formatting) is server/owp_codec.py; tests check that both agree.
As on the server, the last field of INFO and MSG is the remainder of the frame (OMS JSON).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

SUBPROTOCOL = "owp"
_DELIM = re.compile(r"[ \t]+")


class FrameError(ValueError):
    """A frame from the server that is not an OWP server operation."""


@dataclass(frozen=True)
class ServerOp:
    name: str                # INFO, MSG, +OK, -ERR
    args: tuple[str, ...]    # INFO: (json,), MSG: (sub_id, json), -ERR: (code[, detail])


def _split(text: str, maxsplit: int = 0) -> list[str]:
    return _DELIM.split(text.strip(" \t"), maxsplit=maxsplit)


def parse_server(text: str) -> ServerOp:
    head = _split(text, 1)[0] if text.strip(" \t") else ""
    if head == "INFO":
        return ServerOp(head, tuple(_split(text, 1)[1:]))
    if head in ("MSG", "-ERR"):
        return ServerOp(head, tuple(_split(text, 2)[1:]))
    if head == "+OK":
        return ServerOp(head, ())
    raise FrameError(f"unknown server operation {head[:32]!r}")
