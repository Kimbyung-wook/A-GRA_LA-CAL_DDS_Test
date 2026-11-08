"""EXI codec (dms/exi.py + native/exi/agra_exi via exip).

The event-stream tests always run. The schema-informed round trips need the native build
(uv run python tools/build_exi.py) and are skipped without it.
"""
import random
from concurrent.futures import ThreadPoolExecutor

import pytest
from lxml import etree

from dms.exi import DEFAULT_LIB, DEFAULT_SCHEMAS, ExiCodec, ExiError, events_to_xml, xml_to_events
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
        except ExiError:
            pass
    assert [exi.decode(d) for d in bases] == expected
