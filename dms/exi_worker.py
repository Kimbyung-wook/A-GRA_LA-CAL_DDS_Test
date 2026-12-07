"""EXI decoding in a separate, memory-capped process.

exip trusts its input (see docs/dms_gateway.md, "exip: characteristics and limits"). Data received over the
air is untrusted, so the gateway decodes it here instead of inside its own process:

* a crash or hang in exip ends only the worker; the decoder reports an ExiError and starts a new worker,
* the worker's memory is capped (a Windows Job Object or RLIMIT_AS), so a runaway allocation fails inside
  the worker instead of exhausting the PC,
* the worker is recycled after ``max_requests`` decodes, which bounds any slow leak.

Encoding stays in-process: it only handles messages that already passed XSD validation on this side.
"""
from __future__ import annotations

import multiprocessing as mp
import os
import sys
import threading
from typing import Any, Callable

from dms.exi import ExiCodec, ExiError

DEFAULT_MEMORY_LIMIT = 1 << 30      # 1 GiB: the A-GRA grammars and Python need about 0.2 GiB
DEFAULT_TIMEOUT = 5.0               # seconds per decode; a valid DMS payload decodes in about a millisecond
DEFAULT_MAX_REQUESTS = 10_000


# ---------------------------------------------------------------- worker side

def limit_memory(limit: int | None) -> int | None:
    """Cap this process's memory. Returns the applied limit in bytes, or None if none was applied."""
    if not limit:
        return None
    if os.name == "nt":
        return _limit_memory_windows(limit)
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    return limit


_job = None  # keep the job handle for the worker's lifetime


def _limit_memory_windows(limit: int) -> int:
    import ctypes
    from ctypes import wintypes

    class BASIC(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class IO(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOps", "WriteOps", "OtherOps",
                                                     "ReadBytes", "WriteBytes", "OtherBytes")]

    class EXTENDED(ctypes.Structure):
        _fields_ = [("Basic", BASIC), ("Io", IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x100
    JobObjectExtendedLimitInformation = 9
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    job = k32.CreateJobObjectW(None, None)
    if not job:
        raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")
    info = EXTENDED()
    info.Basic.LimitFlags = JOB_OBJECT_LIMIT_PROCESS_MEMORY
    info.ProcessMemoryLimit = limit
    if not k32.SetInformationJobObject(wintypes.HANDLE(job), JobObjectExtendedLimitInformation,
                                       ctypes.byref(info), ctypes.sizeof(info)):
        raise OSError(ctypes.get_last_error(), "SetInformationJobObject failed")
    if not k32.AssignProcessToJobObject(wintypes.HANDLE(job), wintypes.HANDLE(k32.GetCurrentProcess())):
        raise OSError(ctypes.get_last_error(), "AssignProcessToJobObject failed")
    read = EXTENDED()
    if not k32.QueryInformationJobObject(wintypes.HANDLE(job), JobObjectExtendedLimitInformation,
                                         ctypes.byref(read), ctypes.sizeof(read), None):
        raise OSError(ctypes.get_last_error(), "QueryInformationJobObject failed")
    global _job
    _job = job
    return int(read.ProcessMemoryLimit)


def serve(conn, decode: Callable[[bytes], bytes], info: dict[str, Any]) -> None:
    """Request loop shared by the real worker and test doubles."""
    conn.send(("ready", info))
    while True:
        try:
            kind, *rest = conn.recv()
        except (EOFError, OSError):
            return
        if kind == "decode":
            try:
                conn.send(("ok", decode(rest[0])))
            except ExiError as e:
                conn.send(("err", str(e)))
        elif kind == "info":
            conn.send(("ok", info))
        else:  # "stop"
            return


def worker_main(conn, codec_options: dict, memory_limit: int | None) -> None:
    try:
        applied = limit_memory(memory_limit)
        codec = ExiCodec(**codec_options)
    except Exception as e:  # report start-up failures instead of dying silently
        conn.send(("init-error", f"{type(e).__name__}: {e}"))
        return
    serve(conn, codec.decode, {"pid": os.getpid(), "memory_limit": applied})


# ---------------------------------------------------------------- caller side

class IsolatedExiDecoder:
    """Drop-in for ``ExiCodec.decode`` that runs exip in a separate, memory-capped worker process.

    Thread-safe: calls are serialized. Any failure of the worker (crash, timeout, memory cap) surfaces as an
    ExiError for that payload, and the next call starts a fresh worker.
    """

    def __init__(self, timeout: float = DEFAULT_TIMEOUT, memory_limit: int | None = DEFAULT_MEMORY_LIMIT,
                 max_requests: int = DEFAULT_MAX_REQUESTS, startup_timeout: float = 120.0,
                 target: Callable | None = None, **codec_options):
        self.timeout, self.memory_limit, self.max_requests = timeout, memory_limit, max_requests
        self.startup_timeout = startup_timeout
        self.codec_options = codec_options
        self._target = target or worker_main
        self._ctx = mp.get_context("spawn")
        self._lock = threading.Lock()
        self._proc = None
        self._conn = None
        self._served = 0
        self.info: dict[str, Any] = {}
        self.stats = {"decoded": 0, "rejected": 0, "restarts": 0, "crashes": 0, "timeouts": 0, "recycled": 0}

    # -------------------------------------------------- worker lifecycle (call with the lock held)
    def _start(self) -> None:
        parent, child = self._ctx.Pipe()
        proc = self._ctx.Process(target=self._target, args=(child, self.codec_options, self.memory_limit),
                                 name="exi-decoder", daemon=True)
        proc.start()
        child.close()
        if not parent.poll(self.startup_timeout):
            proc.kill()
            raise ExiError("EXI decoder process did not start in time")
        try:
            kind, payload = parent.recv()
        except (EOFError, OSError):
            proc.join(5)
            raise ExiError(f"EXI decoder process ended during start-up (exit code {proc.exitcode})") from None
        if kind != "ready":
            proc.join(5)
            raise ExiError(f"EXI decoder process failed to start: {payload}")
        self._proc, self._conn, self._served, self.info = proc, parent, 0, payload

    def _stop(self, graceful: bool) -> None:
        proc, conn = self._proc, self._conn
        self._proc = self._conn = None
        if proc is None:
            return
        if graceful:
            try:
                conn.send(("stop",))
            except (OSError, ValueError):
                pass
            proc.join(5)
        if proc.is_alive():
            proc.kill()
            proc.join(5)
        conn.close()

    def _restart_after(self, reason: str) -> str:
        exitcode = self._proc.exitcode if self._proc is not None else None
        self._stop(graceful=False)
        self.stats["restarts"] += 1
        return f"{reason} (exit code {exitcode})" if exitcode is not None else reason

    # -------------------------------------------------- public API
    def start(self) -> "IsolatedExiDecoder":
        with self._lock:
            if self._proc is None:
                self._start()
        return self

    def decode(self, data: bytes) -> bytes:
        with self._lock:
            if self._proc is None:
                self._start()
            try:
                self._conn.send(("decode", bytes(data)))
            except (OSError, ValueError):
                self.stats["crashes"] += 1
                raise ExiError(self._restart_after("EXI decoder process is gone")) from None
            if not self._conn.poll(self.timeout):
                self.stats["timeouts"] += 1
                raise ExiError(self._restart_after(f"EXI decoder timed out after {self.timeout} s"))
            try:
                kind, payload = self._conn.recv()
            except (EOFError, OSError):
                self._proc.join(5)
                self.stats["crashes"] += 1
                raise ExiError(self._restart_after("EXI decoder process ended while decoding")) from None
            self._served += 1
            if self._served >= self.max_requests:
                self._stop(graceful=True)
                self.stats["recycled"] += 1
            if kind == "ok":
                self.stats["decoded"] += 1
                return payload
            self.stats["rejected"] += 1
            raise ExiError(payload)

    def close(self) -> None:
        with self._lock:
            self._stop(graceful=True)

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.close()


if __name__ == "__main__":  # pragma: no cover - manual smoke test
    with IsolatedExiDecoder() as dec:
        print(dec.info, file=sys.stderr)
