"""Acceptance check: A-GRA messages exchanged between exip (C), EXIficient (Java) and rexi (Rust).

Runs tools/exi_interop.py on the minimal corpus (all 860 messages, required members only) with whichever of EXIficient and rexi are set up under
third_party/ (see docs/exi_survey.md); skipped when neither is. tests/test_exi_rcs.py covers the same ground
without them through EXIficient-encoded fixtures. The rich corpus (optional members, see
docs/exi_survey.md) still has known exip defects and is run by hand: tools/exi_interop.py --corpus rich.
"""
import pytest

from dms.exi import DEFAULT_LIB, DEFAULT_SCHEMAS
from tools import exi_interop

built = DEFAULT_LIB.exists() and all(p.exists() for p in DEFAULT_SCHEMAS)


@pytest.mark.skipif(not (built and exi_interop.available()),
                    reason="needs the EXI build and EXIficient (JDK) or rexi under third_party/")
def test_all_messages_interoperate_across_implementations():
    result = exi_interop.run(log=lambda *_: None, corpus="minimal")
    total = result["total"]
    assert total >= 860 and len(result["impls"]) >= 2
    failed = {k: dict(list(v.items())[:3]) for k, v in result["failures"].items() if v}
    assert not failed, failed                               # every encoder -> every decoder
    assert all(n == total for n in result["identical"].values()), result["identical"]  # same bytes
