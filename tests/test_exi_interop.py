"""Acceptance check: A-GRA messages exchanged between exip (C), EXIficient (Java) and rexi (Rust).

Runs tools/exi_interop.py with whichever of EXIficient and rexi are set up under third_party/ (see
docs/exi_survey.md); skipped when neither is. tests/test_exi_rcs.py covers the restricted character sets
without them through EXIficient-encoded fixtures.

- Minimal corpus (860 messages, required members only): every available implementation.
- Rich corpus (optional members, varied values; 2,580 documents with the minimal ones): exip and rexi.
  EXIficient 1.0.7 is left out because of its grammar defect for bounded maxOccurs after an optional
  sibling (docs/exi_survey.md, section 4).
"""
import pytest

from dms.exi import DEFAULT_LIB, DEFAULT_SCHEMAS
from tools import exi_interop

built = DEFAULT_LIB.exists() and all(p.exists() for p in DEFAULT_SCHEMAS)


def _assert_all_pass(result):
    total = result["total"]
    failed = {k: dict(list(v.items())[:3]) for k, v in result["failures"].items() if v}
    assert not failed, failed                               # every encoder -> every decoder
    assert all(n == total for n in result["identical"].values()), result["identical"]  # same bytes


@pytest.mark.skipif(not (built and exi_interop.available()),
                    reason="needs the EXI build and EXIficient (JDK) or rexi under third_party/")
def test_all_messages_interoperate_across_implementations():
    result = exi_interop.run(log=lambda *_: None, corpus="minimal")
    assert result["total"] >= 860 and len(result["impls"]) >= 2
    _assert_all_pass(result)


@pytest.mark.skipif(not (built and exi_interop.rexi_available()),
                    reason="needs the EXI build and rexi under third_party/")
def test_rich_documents_interoperate_with_rexi():
    result = exi_interop.run(log=lambda *_: None, impls="cr", corpus="all")
    assert result["total"] >= 2580 and result["impls"] == ["c", "r"]
    assert result["rcs_patterns"][0] == result["rcs_patterns"][1]  # every restricted-set pattern used
    _assert_all_pass(result)
