"""Isolated EXI decoding: the worker process absorbs crashes, hangs and runaway allocations."""
import os
import random
import time

import pytest

from dms.exi import DEFAULT_LIB, DEFAULT_SCHEMAS, ExiCodec, ExiError
from dms.exi_worker import IsolatedExiDecoder, limit_memory, serve
from tools.json_skeleton import SkeletonBuilder

built = DEFAULT_LIB.exists() and all(p.exists() for p in DEFAULT_SCHEMAS)
needs_build = pytest.mark.skipif(not built, reason="run: uv run python tools/build_exi.py")


# ---------------------------------------------------------------- stand-in workers (no exip, fast to start)

def _fake_decode(data: bytes) -> bytes:
    if data == b"crash":
        os._exit(3)
    if data == b"hang":
        time.sleep(60)
    if data == b"bad":
        raise ExiError("rejected")
    if data == b"alloc":
        bytearray(1 << 30)  # 1 GiB, above the 256 MiB cap used below
    return data.upper()


def fake_worker(conn, codec_options, memory_limit):
    applied = limit_memory(memory_limit)
    serve(conn, _fake_decode, {"pid": os.getpid(), "memory_limit": applied})


def test_worker_rejects_and_keeps_running():
    with IsolatedExiDecoder(target=fake_worker, memory_limit=None) as dec:
        pid = dec.info["pid"]
        assert dec.decode(b"abc") == b"ABC"
        with pytest.raises(ExiError, match="rejected"):
            dec.decode(b"bad")
        assert dec.decode(b"x") == b"X" and dec.info["pid"] == pid
        assert dec.stats["restarts"] == 0


def test_worker_crash_is_an_error_and_the_next_call_restarts():
    with IsolatedExiDecoder(target=fake_worker, memory_limit=None) as dec:
        pid = dec.info["pid"]
        with pytest.raises(ExiError, match="ended while decoding.*exit code 3"):
            dec.decode(b"crash")
        assert dec.decode(b"ok") == b"OK"
        assert dec.info["pid"] != pid and dec.stats["crashes"] == 1 and dec.stats["restarts"] == 1


def test_worker_hang_times_out():
    with IsolatedExiDecoder(target=fake_worker, memory_limit=None, timeout=0.5) as dec:
        with pytest.raises(ExiError, match="timed out"):
            dec.decode(b"hang")
        assert dec.decode(b"ok") == b"OK" and dec.stats["timeouts"] == 1


def test_memory_cap_stops_a_runaway_allocation_inside_the_worker():
    with IsolatedExiDecoder(target=fake_worker, memory_limit=256 << 20) as dec:
        assert dec.info["memory_limit"] == 256 << 20
        with pytest.raises(ExiError, match="ended while decoding"):
            dec.decode(b"alloc")  # MemoryError ends the worker, not this process
        assert dec.decode(b"ok") == b"OK"


def test_worker_is_recycled_after_max_requests():
    with IsolatedExiDecoder(target=fake_worker, memory_limit=None, max_requests=2) as dec:
        first = dec.info["pid"]
        dec.decode(b"a")
        dec.decode(b"b")
        assert dec.stats["recycled"] == 1
        dec.decode(b"c")
        assert dec.info["pid"] != first


# ---------------------------------------------------------------- real exip worker

@pytest.fixture(scope="module")
def isolated():
    if not built:
        pytest.skip("run: uv run python tools/build_exi.py")
    with IsolatedExiDecoder() as dec:
        yield dec


@needs_build
def test_isolated_decode_matches_in_process(agra_codec, isolated):
    assert isolated.info["memory_limit"] == 1 << 30
    b = SkeletonBuilder(agra_codec)
    with ExiCodec() as exi:
        for name in ("MA_TxDataPayloadCommand", "SystemStatus", "MA_MessagingSubscriptionStatus"):
            data = exi.encode(agra_codec.to_xml_bytes(b.message(name)))
            assert isolated.decode(data) == exi.decode(data)


@needs_build
def test_isolated_decoder_survives_corrupted_streams(agra_codec, isolated):
    with ExiCodec() as exi:
        base = exi.encode(agra_codec.to_xml_bytes(SkeletonBuilder(agra_codec).message("SystemStatus")))
        expected = exi.decode(base)
    rng = random.Random(20261207)
    for _ in range(300):
        d = bytearray(base)
        for _ in range(rng.randint(1, 4)):
            d[rng.randrange(len(d))] ^= 1 << rng.randrange(8)
        try:
            isolated.decode(bytes(d))
        except ExiError:
            pass
    assert isolated.decode(base) == expected
    assert isolated.stats["crashes"] == 0 and isolated.stats["timeouts"] == 0
