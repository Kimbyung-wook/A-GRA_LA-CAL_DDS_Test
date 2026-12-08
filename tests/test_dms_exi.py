"""EXI codec (dms/exi.py + native/exi/agra_exi via exip).

The event-stream tests always run. The schema-informed round trips need the native build
(uv run python tools/build_exi.py) and are skipped without it.
"""
import random
from concurrent.futures import ThreadPoolExecutor

import pytest
from lxml import etree

from dms.exi import (DEFAULT_LIB, DEFAULT_SCHEMAS, SCALED_DECIMAL, ExiCodec, ExiError, events_to_xml, grammar_xsd,
                     xml_to_events)
from server.omsjson import OmsJsonCodec
from tools.json_skeleton import SkeletonBuilder

built = DEFAULT_LIB.exists() and all(p.exists() for p in DEFAULT_SCHEMAS)
needs_build = pytest.mark.skipif(not built, reason="run: uv run python tools/build_exi.py")


def test_events_sort_attributes_and_round_trip():
    xml = b'<a xmlns="urn:x" xmlns:p="urn:p" z="1" p:b="2" b="3"><c>t\tx</c><d/></a>'
    ev = xml_to_events(xml).decode().splitlines()
    assert [line.split("\t")[2] for line in ev if line.startswith("AT")] == ["b", "b", "z"]
    assert "CH\tt\\tx" in ev
    back = etree.fromstring(events_to_xml(xml_to_events(xml)))
    assert back.find("{urn:x}c").text == "t\tx"
    assert back.get("{urn:p}b") == "2"


def test_xsi_type_event():
    xml = (b'<a xmlns="urn:x" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
           b'<b xsi:type="T"/></a>')
    assert "XT\turn:x\tT" in xml_to_events(xml).decode().splitlines()


@pytest.fixture(scope="module")
def oms():
    return OmsJsonCodec()


@pytest.fixture(scope="module")
def exi():
    return ExiCodec()


def _round_trip(oms, exi, msg):
    xml = oms.to_xml_bytes(msg)
    data = exi.encode(xml)
    back = etree.fromstring(exi.decode(data))
    oms.validate_xml(back)
    assert oms.xml_to_json(back) == oms.xml_to_json(etree.fromstring(xml))
    return xml, data


@needs_build
def test_tx_data_payload_command_round_trip(oms, exi):
    msg = SkeletonBuilder(oms).message("MA_TxDataPayloadCommand")
    md = msg["MA_TxDataPayloadCommand"]["MessageData"]
    md["EncodedPayload"] = "3C3F786D6C2076657273696F6E3D22312E30223F3E"
    # fractional seconds with an inner zero exercise the exip decode fix in tools/build_exi.py
    md["Timestamp"] = "2026-11-08T04:58:00.102Z"
    xml, data = _round_trip(oms, exi, msg)
    assert len(data) < len(xml) / 5
    assert data[:1] != b"$"  # no cookie (ICD Table 8-31)


@needs_build
def test_system_status_round_trip(oms, exi):
    _round_trip(oms, exi, SkeletonBuilder(oms).message("SystemStatus"))


@needs_build
def test_reuse_is_stable_and_survives_errors(oms, exi):
    xml = oms.to_xml_bytes(SkeletonBuilder(oms).message("SystemStatus"))
    first = exi.encode(xml)
    with pytest.raises(ExiError):
        exi.encode(b'<NotAMessage xmlns="urn:nope"/>')
    with pytest.raises(ExiError):
        exi.decode(b"\xff\x00garbage")
    for _ in range(200):
        assert exi.encode(xml) == first
    assert exi.decode(first) == exi.decode(exi.encode(xml))


@needs_build
def test_concurrent_calls(oms, exi):
    xml = oms.to_xml_bytes(SkeletonBuilder(oms).message("MA_RxDataPayload"))
    expected = exi.encode(xml)
    with ThreadPoolExecutor(8) as pool:
        assert all(r == expected for r in pool.map(lambda _: exi.encode(xml), range(200)))


@needs_build
def test_non_strict_stream_is_rejected(oms, exi):
    xml = oms.to_xml_bytes(SkeletonBuilder(oms).message("SystemStatus"))
    with ExiCodec(strict=False) as relaxed:
        data = relaxed.encode(xml)
    with pytest.raises(ExiError, match="strict"):
        exi.decode(data)


@needs_build
def test_corrupted_streams_do_not_break_the_codec(oms, exi):
    b = SkeletonBuilder(oms)
    bases = [exi.encode(oms.to_xml_bytes(b.message(n))) for n in ("MA_TxDataPayloadCommand", "SystemStatus")]
    expected = [exi.decode(d) for d in bases]
    rng = random.Random(20261108)
    for _ in range(3000):
        d = bytearray(rng.choice(bases))
        if rng.random() < 0.3:
            d = d[:rng.randrange(len(d))]
        elif rng.random() < 0.7:
            for _ in range(rng.randint(1, 4)):
                d[rng.randrange(len(d))] ^= 1 << rng.randrange(8)
        else:
            d = d[:2] + bytearray(rng.randbytes(rng.randint(0, 200)))
        try:
            exi.decode(bytes(d))
        except ExiError as e:
            # Lengths read from corrupted input must be rejected before malloc: a granted multi-GB
            # allocation leaked and later broke grammar generation in the same process.
            assert "exip error 6)" not in str(e), f"allocation sized from corrupted input: {e}"
    assert [exi.decode(d) for d in bases] == expected


def _with_datetimes(oms, values):
    """MA_TxDataPayloadCommand whose two dateTime fields carry the given values."""
    msg = SkeletonBuilder(oms).message("MA_TxDataPayloadCommand")
    root = msg["MA_TxDataPayloadCommand"]
    root["MessageHeader"]["Timestamp"], root["MessageData"]["Timestamp"] = values
    return msg


@needs_build
@pytest.mark.parametrize("second", [
    "2026-11-08T04:58:00.5Z",       # repeat
    "2026-11-08T04:58:00.75Z",      # special year -1: fraction differs
    "2026-11-08T04:58:17Z",         # -2: seconds differ
    "2026-11-08T04:21:09.102Z",     # -3: minutes and seconds differ
    "2026-11-08T23:01:02Z",         # -4: time differs
    "2026-11-30T12:00:00.001Z",     # -5: day differs
    "2026-01-08T04:58:00Z",         # no match, same year
    "1999-12-31T23:59:59.999Z",     # year before 2000
    "2000-01-01T00:00:00Z",         # first coded year
])
def test_datetime_table_round_trip(oms, exi, second):
    msg = _with_datetimes(oms, ("2026-11-08T04:58:00.5Z", second))
    _round_trip(oms, exi, msg)


@needs_build
def test_datetime_table_makes_repeats_smaller(oms, exi):
    same = exi.encode(oms.to_xml_bytes(_with_datetimes(oms, ("2026-11-08T04:58:00.5Z", "2026-11-08T04:58:00.5Z"))))
    other = exi.encode(oms.to_xml_bytes(_with_datetimes(oms, ("2026-11-08T04:58:00.5Z", "2025-03-01T10:11:12.5Z"))))
    assert len(same) < len(other)


def test_scaled_decimal_rounding():
    xml = (b'<a xmlns="urn:x"><Latitude>0.123456789</Latitude><Altitude>1234.56</Altitude>'
           b'<Yaw>1.005</Yaw><Heading><Value>1.239</Value></Heading><Value>1.239</Value>'
           b'<Percent>5</Percent><Confidence>HIGH</Confidence><Azimuth>1.5E0</Azimuth></a>')
    ev = xml_to_events(xml, precision=SCALED_DECIMAL).decode().splitlines()
    texts = [line.split("\t")[1] for line in ev if line.startswith("CH")]
    assert texts == ["0.1234567", "1234.5", "1.00", "1.23", "1.239", "5", "HIGH", "1.50"]


def test_grammar_xsd_makes_uuid_a_string():
    xsd = (b'<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
           b'<xs:simpleType name="UniversallyUniqueIdentifierType"><xs:restriction base="xs:hexBinary">'
           b'<xs:length value="16"/></xs:restriction></xs:simpleType></xs:schema>')
    r = etree.fromstring(grammar_xsd(xsd))[0][0]
    assert r.get("base") == "xs:string" and len(r) == 0


@needs_build
def test_repeated_uuid_is_compact(oms, exi):
    msg = SkeletonBuilder(oms).message("MA_TxDataPayloadCommand")
    root = msg["MA_TxDataPayloadCommand"]
    root["MessageData"]["CommandID"]["UUID"] = root["MessageHeader"]["SystemID"]["UUID"]
    repeated = len(exi.encode(oms.to_xml_bytes(msg)))
    distinct = len(exi.encode(oms.to_xml_bytes(SkeletonBuilder(oms).message("MA_TxDataPayloadCommand"))))
    assert repeated < distinct


@needs_build
def test_simple_type_only_schema_survives_repeated_streams(tmp_path):
    # exip freed the caller's schema after the first stream when it had no grammars beyond the built-in
    # simple types (tools/build_exi.py, "Own schema"); the second call then crashed the process.
    from dms.exi import encode_schemaless, xsd_to_events
    xsd = (b'<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema" targetNamespace="urn:foo">'
           b'<xs:element name="A" type="xs:nonNegativeInteger"/></xs:schema>')
    (tmp_path / "s.xsd").write_bytes(xsd)
    grammar = tmp_path / "s.xsd.exi"
    grammar.write_bytes(encode_schemaless(xsd_to_events(xsd)))
    with ExiCodec(schemas=[grammar], sources=[tmp_path / "s.xsd"], dtr=False) as codec:
        streams = [codec.encode(b'<A xmlns="urn:foo">17179869175</A>') for _ in range(3)]
        assert len(set(streams)) == 1
        for _ in range(3):
            assert etree.fromstring(codec.decode(streams[0])).text == "17179869175"
