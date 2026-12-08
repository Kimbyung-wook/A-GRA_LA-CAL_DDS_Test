"""Python CAL Client for OMS LA-CAL (OWP 1.0 over WebSocket).

Needs only the `websockets` package; copy this folder into another project to use it there.
"""
from .lacal_client import CalError, LaCalClient
from .messages import body, new_uuid, now_iso, uci_message

__all__ = ["CalError", "LaCalClient", "body", "new_uuid", "now_iso", "uci_message"]
