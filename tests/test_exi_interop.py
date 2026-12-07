"""Acceptance check: A-GRA messages exchanged between exip (C) and EXIficient (Java) in all four directions.

Runs tools/exi_interop.py on all 860 messages when a JDK and the EXIficient jars are under third_party/
(see docs/dms_gateway.md); skipped otherwise. tests/test_exi_rcs.py covers the same ground without Java
through EXIficient-encoded fixtures.
"""
import pytest

from dms.exi import DEFAULT_LIB, DEFAULT_SCHEMAS
from tools import exi_interop

built = DEFAULT_LIB.exists() and all(p.exists() for p in DEFAULT_SCHEMAS)


@pytest.mark.skipif(not (built and exi_interop.available()),
                    reason="needs the EXI build and a JDK with EXIficient under third_party/")
def test_all_messages_interoperate_with_exificient():
    result = exi_interop.run(log=lambda *_: None)
    total = result["total"]
    assert total >= 860
    failed = {k: dict(list(v.items())[:3]) for k, v in result["failures"].items() if v}
    assert not failed, failed                       # C->C, Java->Java, C->Java, Java->C
    assert result["identical_bytes"] == total       # both encoders write the same bytes
