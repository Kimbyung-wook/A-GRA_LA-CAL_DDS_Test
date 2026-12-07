"""Restricted Character Sets (EXI 1.0 7.1.10.1): derivation, and agreement with EXIficient.

The fixtures in tests/fixtures/exificient/ were encoded by EXIficient 1.0.7 (tools/exificient/ExiBridge.java),
so exip must produce the same bytes and read them back without a JDK on this machine.
"""
import base64
import tempfile
from pathlib import Path

import pytest
from lxml import etree

from dms.exi import DEFAULT_LIB, DEFAULT_SCHEMAS, ExiCodec, source_schemas
from dms.exi_rcs import restricted_set, schema_patterns
from tools import exi_interop

FIXTURES = Path(__file__).parent / "fixtures" / "exificient"
built = DEFAULT_LIB.exists() and all(p.exists() for p in DEFAULT_SCHEMAS)
needs_build = pytest.mark.skipif(not built, reason="run: uv run python tools/build_exi.py")
needs_java = pytest.mark.skipif(not exi_interop.available(), reason="needs a JDK and EXIficient under third_party/")


@pytest.mark.parametrize("pattern,expected", [
    ("[0-7]{4}", list(range(ord("0"), ord("7") + 1))),
    ("[m]", [ord("m")]),
    ("[TSCRU]", sorted(map(ord, "TSCRU"))),
    ("IMO[0-9]{7}", sorted(set(map(ord, "IMO0123456789")))),
    ("[A-Za-z0-9 \\-_]{10}", sorted(set(range(65, 91)) | set(range(97, 123)) | set(range(48, 58)) | {32, 45, 95})),
    ("[ -~]{1,256}", list(range(0x20, 0x7F))),
])
def test_bounded_patterns(pattern, expected):
    assert restricted_set(pattern) == expected


@pytest.mark.parametrize("pattern", [".+Z", "\\d{4}", "[^a]", "\\w+", "\\p{L}", "(.|\n|\r){0,4096}"])
def test_open_patterns_have_no_restricted_set(pattern):
    assert restricted_set(pattern) is None


@needs_java
def test_restricted_sets_match_exificient_for_every_schema_pattern():
    patterns = schema_patterns(source_schemas(DEFAULT_SCHEMAS))
    with tempfile.TemporaryDirectory() as tmp:
        src, out = Path(tmp) / "patterns.b64", Path(tmp) / "rcs.txt"
        src.write_text("\n".join(base64.b64encode(p.encode()).decode() for p in patterns) + "\n")
        exi_interop.run_java(exi_interop.find_java(), "RcsDump.java", src, out)
        reference = out.read_text(encoding="utf-8").split("\n")
    mismatched = []
    for pattern, ref in zip(patterns, reference):
        want = None if ref == "*" else [int(x) for x in ref.split()]
        if restricted_set(pattern) != want:
            mismatched.append(pattern)
    assert len(patterns) > 100 and not mismatched, mismatched[:5]


def _content(codec, xml):
    root = etree.fromstring(xml)
    codec.validate_xml(root)
    return codec.xml_to_json(root)


@needs_build
@pytest.mark.parametrize("name", sorted(p.stem for p in FIXTURES.glob("*.exi")))
def test_exificient_fixture_bytes_and_content(agra_codec, name):
    xml, exificient = (FIXTURES / f"{name}.xml").read_bytes(), (FIXTURES / f"{name}.exi").read_bytes()
    with ExiCodec(dtr=False) as exi:
        assert exi.encode(xml) == exificient                     # exip writes what EXIficient writes
        assert _content(agra_codec, exi.decode(exificient)) == _content(agra_codec, xml)


@needs_build
def test_without_rcs_the_stream_differs(agra_codec):
    """Guards the hook: the old exip encoding (rcs=False) must not match EXIficient."""
    xml, exificient = (FIXTURES / "AMTI_Activity.xml").read_bytes(), (FIXTURES / "AMTI_Activity.exi").read_bytes()
    with ExiCodec(dtr=False, rcs=False) as legacy:
        assert legacy.encode(xml) != exificient
