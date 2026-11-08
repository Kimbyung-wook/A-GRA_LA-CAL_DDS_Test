"""EXI codec for DMS payloads (A-GRA ICD 8.2.5.7, Table 8-31) on top of exip via native/exi/agra_exi.

exip has no XML parser, so this module turns XML into the line-based event stream agra_exi reads
(and back). Build the shared library and the schema EXI files first:

    uv run python tools/build_exi.py

Table 8-31 settings applied by ExiCodec defaults: schema-informed, strict, no compression,
no cookie, options in the header. Not yet applied: the UUID and ScaledDecimal datatype
representation maps (DTR), because exip 0.5.4 does not implement DTR.
"""
import ctypes
import os
import threading
from ctypes import POINTER, byref, c_char, c_char_p, c_int, c_size_t, c_void_p
from pathlib import Path

from lxml import etree

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "native" / "exi" / "build"
DEFAULT_LIB = BUILD / ("agra_exi.dll" if os.name == "nt" else "libagra_exi.so")
DEFAULT_SCHEMAS = [
    BUILD / "schema" / "A-GRA_MessageDefinitions_v6_0_a.xsd.exi",
    BUILD / "schema" / "A-GRA_SecurityMarkings_v6_0_a.xsd.exi",
]
XSI = "http://www.w3.org/2001/XMLSchema-instance"


class ExiError(RuntimeError):
    pass


# ---------------------------------------------------------------- event stream

def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")


def _unesc(s: str) -> str:
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            i += 1
            out.append({"t": "\t", "n": "\n", "r": "\r"}.get(s[i], s[i]))
        else:
            out.append(c)
        i += 1
    return "".join(out)


def _split(tag: str) -> tuple[str, str]:
    if tag.startswith("{"):
        uri, local = tag[1:].split("}", 1)
        return uri, local
    return "", tag


def xml_to_events(xml: bytes, preserve_prefixes: bool = False) -> bytes:
    """XML document -> agra_exi event lines.

    Attributes are sorted as EXI requires (xsi:type first, then by local name and URI). Text inside
    elements that have child elements is dropped when it is only whitespace.
    """
    parser = etree.XMLParser(remove_comments=True, remove_pis=True)
    root = etree.fromstring(xml, parser)
    out = ["SD"]

    def walk(el, parent_ns: dict):
        uri, local = _split(el.tag)
        prefix = el.prefix or ""
        out.append(f"SE\t{_esc(uri)}\t{_esc(local)}\t{_esc(prefix)}")
        if preserve_prefixes:
            for p, u in el.nsmap.items():
                if parent_ns.get(p) != u:
                    is_local = int(u == uri and (p or "") == prefix)
                    out.append(f"NS\t{_esc(u)}\t{_esc(p or '')}\t{is_local}")
        attrs = []
        for name, value in el.attrib.items():
            a_uri, a_local = _split(name)
            if a_uri == XSI and a_local == "type":
                pfx, _, t_local = value.rpartition(":")
                t_uri = el.nsmap.get(pfx or None, "")
                out.append(f"XT\t{_esc(t_uri)}\t{_esc(t_local)}")
            else:
                attrs.append((a_local, a_uri, value))
        for a_local, a_uri, value in sorted(attrs):
            out.append(f"AT\t{_esc(a_uri)}\t{_esc(a_local)}\t{_esc(value)}")
        children = [c for c in el if isinstance(c.tag, str)]
        if not children:
            out.append(f"CH\t{_esc(el.text or '')}")
        else:
            if el.text and el.text.strip():
                out.append(f"CH\t{_esc(el.text)}")
            for c in children:
                walk(c, el.nsmap)
                if c.tail and c.tail.strip():
                    out.append(f"CH\t{_esc(c.tail)}")
        out.append("EE")

    walk(root, {})
    out.append("ED")
    return ("\n".join(out) + "\n").encode("utf-8")


def xsd_to_events(xsd: bytes) -> bytes:
    """XML Schema document -> events for the schema-less, Preserve.prefixes encoding exip expects."""
    return xml_to_events(xsd, preserve_prefixes=True)


def events_to_xml(events: bytes) -> bytes:
    """agra_exi event lines -> XML document. Without NS events, the root namespace becomes the default."""
    root = None
    stack: list = []
    pending = None  # (uri, local, prefix, nsmap) waiting for NS events
    last_child: dict = {}

    def flush():
        nonlocal pending, root
        if pending is None:
            return
        uri, local, prefix, nsmap = pending
        pending = None
        tag = f"{{{uri}}}{local}" if uri else local
        if not nsmap:
            nsmap = {None: uri} if (uri and root is None) else None
        el = etree.Element(tag, nsmap=nsmap) if not stack else etree.SubElement(stack[-1], tag, nsmap=nsmap)
        if stack:
            last_child[id(stack[-1])] = el
        else:
            root = el
        stack.append(el)

    for raw in events.decode("utf-8").split("\n"):
        if not raw:
            continue
        f = [_unesc(x) for x in raw.split("\t")]
        kind = f[0]
        if kind == "NS" and pending is not None:
            pending[3][f[2] or None] = f[1]
            continue
        flush()
        if kind == "SE":
            pending = (f[1], f[2], f[3] if len(f) > 3 else "", {})
        elif kind == "EE":
            el = stack.pop()
            last_child.pop(id(el), None)
        elif kind == "AT":
            stack[-1].set(f"{{{f[1]}}}{f[2]}" if f[1] else f[2], f[3] if len(f) > 3 else "")
        elif kind == "XT":
            el = stack[-1]
            pfx = next((p for p, u in el.nsmap.items() if u == f[1]), "x")
            if el.nsmap.get(pfx) != f[1]:
                raise ExiError(f"no prefix in scope for xsi:type namespace {f[1]}")
            el.set(f"{{{XSI}}}type", f"{pfx}:{f[2]}" if pfx else f[2])
        elif kind == "CH":
            el = stack[-1]
            text = f[1] if len(f) > 1 else ""
            child = last_child.get(id(el))
            if child is None:
                el.text = (el.text or "") + text
            else:
                child.tail = (child.tail or "") + text
        elif kind in ("SD", "ED"):
            pass
        else:
            raise ExiError(f"unknown event {kind!r}")
    flush()
    if root is None:
        raise ExiError("no root element in event stream")
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


# ---------------------------------------------------------------- native library

F_STRICT, F_PREFIXES, F_OPTIONS, F_COOKIE, F_OOB, F_REQUIRE_STRICT = 1, 2, 4, 8, 16, 32
_ERR_LEN = 1024
_libs: dict[Path, ctypes.CDLL] = {}
_libs_lock = threading.Lock()


def _load(path: Path) -> ctypes.CDLL:
    path = Path(path).resolve()
    with _libs_lock:
        if path not in _libs:
            if not path.exists():
                raise ExiError(f"missing {path}; run: uv run python tools/build_exi.py")
            lib = ctypes.CDLL(str(path))
            lib.agra_exi_open.restype = c_void_p
            lib.agra_exi_open.argtypes = [POINTER(c_char_p), POINTER(c_size_t), c_int, c_void_p, c_size_t]
            lib.agra_exi_close.restype = None
            lib.agra_exi_close.argtypes = [c_void_p]
            for fn in (lib.agra_exi_encode, lib.agra_exi_decode):
                fn.restype = c_int
                fn.argtypes = [c_void_p, c_int, c_char_p, c_size_t, POINTER(c_void_p), POINTER(c_size_t),
                               c_void_p, c_size_t]
            lib.agra_exi_free.restype = None
            lib.agra_exi_free.argtypes = [c_void_p]
            _libs[path] = lib
        return _libs[path]


def _transform(lib: ctypes.CDLL, fn, handle, flags: int, data: bytes) -> bytes:
    out, n = c_void_p(), c_size_t()
    err = (c_char * _ERR_LEN)()
    if fn(handle, flags, data, len(data), byref(out), byref(n), err, _ERR_LEN):
        raise ExiError(err.value.decode("utf-8", "replace") or "agra_exi call failed")
    try:
        return ctypes.string_at(out, n.value)
    finally:
        lib.agra_exi_free(out)


def encode_schemaless(events: bytes, lib: Path | None = None) -> bytes:
    """Schema-less EXI with Preserve.prefixes and options in the header (the form exip reads XSDs in)."""
    native = _load(lib or DEFAULT_LIB)
    return _transform(native, native.agra_exi_encode, None, F_PREFIXES | F_OPTIONS, events)


def decode_schemaless(data: bytes, lib: Path | None = None) -> bytes:
    """Inverse of encode_schemaless: EXI -> event lines."""
    native = _load(lib or DEFAULT_LIB)
    return _transform(native, native.agra_exi_decode, None, 0, data)


# ---------------------------------------------------------------- codec

class ExiCodec:
    """Schema-informed EXI encoder/decoder with the A-GRA Table 8-31 options (minus DTR).

    The grammars are built once here (about a second for the A-GRA XSDs); encode/decode are then
    cheap. Calls are serialized because exip changes the schema tables while a stream is open.
    """

    def __init__(self, lib: Path | None = None, schemas: list[Path] | None = None,
                 strict: bool = True, options: bool = True, cookie: bool = False):
        self._lib = _load(lib or DEFAULT_LIB)
        self._handle = None
        self._lock = threading.Lock()
        paths = [Path(s) for s in (schemas or DEFAULT_SCHEMAS)]
        missing = [p for p in paths if not p.exists()]
        if missing:
            raise ExiError(f"missing {missing[0]}; run: uv run python tools/build_exi.py")
        docs = [p.read_bytes() for p in paths]
        err = (c_char * _ERR_LEN)()
        handle = self._lib.agra_exi_open((c_char_p * len(docs))(*docs), (c_size_t * len(docs))(*map(len, docs)),
                                         len(docs), err, _ERR_LEN)
        if not handle:
            raise ExiError(err.value.decode("utf-8", "replace") or "grammar generation failed")
        self._handle = handle
        self._enc_flags = (F_STRICT if strict else 0) | (F_OPTIONS if options else 0) | (F_COOKIE if cookie else 0)
        self._dec_flags = (0 if options else F_OOB | (F_STRICT if strict else 0)) | (F_REQUIRE_STRICT if strict else 0)

    def _run(self, fn, flags: int, data: bytes) -> bytes:
        with self._lock:
            if self._handle is None:
                raise ExiError("codec is closed")
            return _transform(self._lib, fn, self._handle, flags, data)

    def encode(self, xml: bytes) -> bytes:
        return self._run(self._lib.agra_exi_encode, self._enc_flags, xml_to_events(xml))

    def decode(self, exi: bytes) -> bytes:
        """EXI -> XML. EXI has no integrity check: a corrupted stream may still decode, so validate the result."""
        events = self._run(self._lib.agra_exi_decode, self._dec_flags, exi)
        try:
            return events_to_xml(events)
        except (ValueError, IndexError, etree.LxmlError) as e:  # decoded text that cannot form an XML document
            raise ExiError(f"decoded data is not a valid XML document: {e}") from e

    def close(self) -> None:
        with self._lock:
            if self._handle is not None:
                self._lib.agra_exi_close(self._handle)
                self._handle = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
