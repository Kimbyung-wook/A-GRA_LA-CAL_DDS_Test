"""EXI codec for DMS payloads (A-GRA ICD 8.2.5.7, Table 8-31) on top of exip via native/exi/agra_exi.

exip has no XML parser, so this module turns XML into the line-based event stream agra_exi reads
(and back). Build the shared library and the schema EXI files first:

    uv run python tools/build_exi.py

Table 8-31 settings applied by ExiCodec defaults: schema-informed, strict, no compression, no cookie,
options in the header, and these datatype representations:
  UUID            UUID values use the EXI String representation, so they go through the string tables
                  (the grammar XSD declares the type as xs:string, see grammar_xsd)
  ScaledDecimal   the listed fields are rounded to their decimal precision before encoding
  DateTimeTable   implemented in native/exi/agra_exi.c
The header does not list these DTRs (exip cannot write a datatypeRepresentationMap and the ICD names no
representation QNames), so both ends must agree out of band. The EXI state file for dictionary
pre-population is not implemented; the ICD gives no file format.
"""
import ctypes
import os
import threading
from decimal import ROUND_DOWN, Decimal, InvalidOperation
from ctypes import POINTER, byref, c_char, c_char_p, c_int, c_size_t, c_void_p
from pathlib import Path

from lxml import etree

from dms.exi_rcs import rcs_table

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "native" / "exi" / "build"
DEFAULT_LIB = BUILD / ("agra_exi.dll" if os.name == "nt" else "libagra_exi.so")
def source_schemas(paths: list[Path]) -> list[Path]:
    """The XSDs in schema/ behind grammar files named <xsd>.exi (as tools/build_exi.py writes them)."""
    out = []
    for p in paths:
        name = p.name[:-4] if p.name.endswith(".exi") else p.name
        src = ROOT / "schema" / name
        if not src.exists():
            raise ExiError(f"no source XSD {src} for {p} (needed for restricted character sets)")
        out.append(src)
    return out


DEFAULT_SCHEMAS = [
    BUILD / "schema" / "A-GRA_MessageDefinitions_v6_0_a.xsd.exi",
    BUILD / "schema" / "A-GRA_SecurityMarkings_v6_0_a.xsd.exi",
]
XSI = "http://www.w3.org/2001/XMLSchema-instance"
XSD = "http://www.w3.org/2001/XMLSchema"

# ICD Table 8-31 ScaledDecimal DTR: decimal places by element name ("Parent/Element" narrows the match).
_PRECISION_GROUPS = {
    7: "Latitude Longitude",
    6: "VnVn VnVe VeVe",
    4: "NorthAcceleration EastAcceleration DownAcceleration YawRate PitchRate RollRate PnPn PnPe PePe PnVn PnVe PeVe",
    2: "Yaw Pitch Roll Bearing BearingError MagneticHeading Azimuth AzimuthError Heading/Value Kollsman",
    1: "Altitude NorthSpeed EastSpeed DownSpeed Confidence TrueAirspeed Fuel ProbabilityOfCorrectAssociation "
       "IndicatedBaroAltitude PowerLevel Percent EstimatedPercentComplete TargetRange",
}
SCALED_DECIMAL = {name: places for places, names in _PRECISION_GROUPS.items() for name in names.split()}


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


def _rounded(text: str, places: int) -> str:
    """Cut a decimal or xs:double value to places decimals; integers and non-numeric values stay as they are.

    Truncates toward zero so a value at a range limit (for example -pi) cannot leave its XSD range.
    """
    if not any(c in text for c in ".eE") or text.strip() in ("INF", "-INF", "NaN"):
        return text
    try:
        return format(Decimal(text).quantize(Decimal(1).scaleb(-places), rounding=ROUND_DOWN), "f")
    except InvalidOperation:  # not a number, or too many digits to quantize
        return text


def xml_to_events(xml: bytes, preserve_prefixes: bool = False, precision: dict[str, int] | None = None) -> bytes:
    """XML document -> agra_exi event lines.

    Attributes are sorted as EXI requires (xsi:type first, then by local name and URI). Text inside
    elements that have child elements is dropped when it is only whitespace. precision maps element
    names to decimal places (see SCALED_DECIMAL).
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
            text = el.text or ""
            if precision and text:
                parent = el.getparent()
                places = precision.get(local)
                if parent is not None and places is None:
                    places = precision.get(f"{_split(parent.tag)[1]}/{local}")
                if places is not None:
                    text = _rounded(text, places)
            out.append(f"CH\t{_esc(text)}")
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


def grammar_xsd(xsd: bytes) -> bytes:
    """XSD as given to the EXI grammar generator: the UUID type becomes xs:string (ICD UUID DTR).

    Grammars do not depend on the value type, so this only selects the EXI String representation.
    """
    root = etree.fromstring(xsd)
    for st in root.iterfind(f"{{{XSD}}}simpleType[@name='UniversallyUniqueIdentifierType']"):
        restriction = st.find(f"{{{XSD}}}restriction")
        restriction.set("base", "xs:string")
        for facet in restriction.findall(f"{{{XSD}}}length"):
            restriction.remove(facet)
    return etree.tostring(root)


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

F_STRICT, F_PREFIXES, F_OPTIONS, F_COOKIE, F_OOB, F_REQUIRE_STRICT, F_DTR = 1, 2, 4, 8, 16, 32, 64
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
            lib.agra_exi_open.argtypes = [POINTER(c_char_p), POINTER(c_size_t), c_int, c_char_p, c_size_t,
                                          c_void_p, c_size_t]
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
    """Schema-informed EXI encoder/decoder with the A-GRA Table 8-31 options.

    The grammars are built once here (about a second for the A-GRA XSDs); encode/decode are then
    cheap. Calls are serialized because exip changes the schema tables while a stream is open.
    """

    def __init__(self, lib: Path | None = None, schemas: list[Path] | None = None,
                 strict: bool = True, options: bool = True, cookie: bool = False, dtr: bool = True,
                 rcs: bool = True, sources: list[Path] | None = None):
        self._lib = _load(lib or DEFAULT_LIB)
        self._handle = None
        self._lock = threading.Lock()
        paths = [Path(s) for s in (schemas or DEFAULT_SCHEMAS)]
        missing = [p for p in paths if not p.exists()]
        if missing:
            raise ExiError(f"missing {missing[0]}; run: uv run python tools/build_exi.py")
        docs = [p.read_bytes() for p in paths]
        # Restricted character sets (EXI 1.0 7.1.10.1) from the pattern facets of the source XSDs.
        # rcs=False reproduces exip's original, non-conforming encoding of such strings. sources gives
        # the XSDs directly when the grammar files are not named after schema/<xsd>.
        table = rcs_table([Path(s) for s in sources] if sources is not None else source_schemas(paths)) if rcs else b""
        err = (c_char * _ERR_LEN)()
        handle = self._lib.agra_exi_open((c_char_p * len(docs))(*docs), (c_size_t * len(docs))(*map(len, docs)),
                                         len(docs), table, len(table), err, _ERR_LEN)
        if not handle:
            raise ExiError(err.value.decode("utf-8", "replace") or "grammar generation failed")
        self._handle = handle
        self._enc_flags = (F_STRICT if strict else 0) | (F_OPTIONS if options else 0) | (F_COOKIE if cookie else 0)
        self._dec_flags = (0 if options else F_OOB | (F_STRICT if strict else 0)) | (F_REQUIRE_STRICT if strict else 0)
        self._precision = SCALED_DECIMAL if dtr else None
        if dtr:
            self._enc_flags |= F_DTR
            self._dec_flags |= F_DTR

    def _run(self, fn, flags: int, data: bytes) -> bytes:
        with self._lock:
            if self._handle is None:
                raise ExiError("codec is closed")
            return _transform(self._lib, fn, self._handle, flags, data)

    def encode(self, xml: bytes) -> bytes:
        return self._run(self._lib.agra_exi_encode, self._enc_flags, xml_to_events(xml, precision=self._precision))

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
