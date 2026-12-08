"""exip against the reference streams of the W3C EXI test suite (tools/exi_w3c.py).

Skipped unless the suite is unpacked under third_party/exi-testsuite-dl/ (see docs/exi_survey.md).
The known disagreements are exip limits outside the A-GRA schemas (docs/exi_survey.md, W3C section);
this guards against crashes and against losing streams that agree today.
"""
import pytest

from dms.exi import DEFAULT_LIB
from tools import exi_w3c

pytestmark = pytest.mark.skipif(not (DEFAULT_LIB.exists() and exi_w3c.SUITE.exists()),
                                reason="needs the EXI build and the W3C EXI test suite under third_party/")


def test_reference_streams():
    res = exi_w3c.run(log=lambda *_: None)
    assert len(res) >= 550
    assert not [r for r in res if "child exit" in r["decode"]]  # no crash in exip
    assert sum(r["decode"] == "ok" for r in res) >= 282
    assert sum(r["encode"] == "ok" for r in res) >= 248
