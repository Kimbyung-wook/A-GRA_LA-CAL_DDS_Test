"""EXI Restricted Character Sets (EXI 1.0 section 7.1.10.1) derived from XML Schema pattern facets.

exip 0.5.4 never implemented them, so tools/build_exi.py patches exip to take a table computed here:
a string datatype whose (most derived) pattern can only produce a bounded set of characters encodes each
character as an n-bit index into that set instead of a full code point.

The derivation follows EXIficient (com.siemens.ct.exi.grammars.regex.EXIRegularExpression), the reference
used by tools/exi_interop.py: every character any part of the pattern can match is collected; the pattern
has no restricted set when it can match an open-ended class ('.', a negated class, \\d, \\w, \\p{..}, ...),
when nothing is collected, or when more than 255 characters are collected. The set is ordered by code point.
tests/test_exi_rcs.py checks this module against EXIficient for every A-GRA pattern when a JDK is available.
"""
from __future__ import annotations

from pathlib import Path

from lxml import etree

MAX_CHARACTERS = 255
XSD = "http://www.w3.org/2001/XMLSchema"

_SINGLE_ESCAPES = {"n": "\n", "r": "\r", "t": "\t"}
_LITERAL_ESCAPES = set("\\|.-^?*+{}()[]")
_OPEN_ESCAPES = set("iIcCdDwWSpP")    # multi-character escapes too large for a restricted set
_SPACE_ESCAPE = {0x20, 0x09, 0x0A, 0x0D}  # \s


class _Unbounded(Exception):
    pass


def _escape(p: str, i: int) -> tuple[set[int], int]:
    """Characters of the escape starting at p[i] == '\\'. Returns (code points, index after the escape)."""
    if i + 1 >= len(p):
        raise _Unbounded
    c = p[i + 1]
    if c in _SINGLE_ESCAPES:
        return {ord(_SINGLE_ESCAPES[c])}, i + 2
    if c in _LITERAL_ESCAPES:
        return {ord(c)}, i + 2
    if c == "s":
        return set(_SPACE_ESCAPE), i + 2
    if c in _OPEN_ESCAPES:
        raise _Unbounded
    raise _Unbounded  # unknown escape: do not guess


def _class(p: str, i: int) -> tuple[set[int], int]:
    """Characters of the class expression starting at p[i] == '['. Returns (code points, index after ']')."""
    i += 1
    if i < len(p) and p[i] == "^":
        raise _Unbounded
    out: set[int] = set()
    first = True
    while i < len(p):
        c = p[i]
        if c == "]" and not first:
            return out, i + 1
        if c == "-" and i + 1 < len(p) and p[i + 1] == "[":
            raise _Unbounded  # class subtraction: not used by A-GRA; refuse rather than guess
        if c == "\\":
            chars, i = _escape(p, i)
            lo = next(iter(chars)) if len(chars) == 1 else None
        elif c == "[":
            raise _Unbounded
        else:
            chars, lo, i = {ord(c)}, ord(c), i + 1
        # range a-b (a '-' before ']' or at the start is a literal)
        if lo is not None and i + 1 < len(p) and p[i] == "-" and p[i + 1] not in "][":
            j = i + 1
            if p[j] == "\\":
                hi_set, j = _escape(p, j)
                if len(hi_set) != 1:
                    raise _Unbounded
                hi = next(iter(hi_set))
            else:
                hi, j = ord(p[j]), j + 1
            if hi < lo:
                raise _Unbounded
            out.update(range(lo, hi + 1))
            i = j
        else:
            out.update(chars)
        first = False
    raise _Unbounded  # unterminated class


def restricted_set(pattern: str) -> list[int] | None:
    """Sorted code points of the restricted character set, or None when the pattern has none."""
    out: set[int] = set()
    i = 0
    try:
        while i < len(pattern):
            c = pattern[i]
            if c == "\\":
                chars, i = _escape(pattern, i)
                out.update(chars)
            elif c == "[":
                chars, i = _class(pattern, i)
                out.update(chars)
            elif c == ".":
                raise _Unbounded
            elif c == "{":
                j = pattern.find("}", i)
                if j < 0:
                    raise _Unbounded
                i = j + 1
            elif c in "()|?*+":
                i += 1
            else:
                out.add(ord(c))
                i += 1
    except _Unbounded:
        return None
    if not out or len(out) > MAX_CHARACTERS:
        return None
    return sorted(out)


def schema_patterns(paths: list[Path]) -> list[str]:
    """Distinct pattern facet values of the given schemas, in document order."""
    seen: dict[str, None] = {}
    for path in paths:
        for el in etree.parse(str(path)).iter(f"{{{XSD}}}pattern"):
            seen.setdefault(el.get("value"), None)
    return list(seen)


def rcs_table(paths: list[Path]) -> bytes:
    """Table passed to agra_exi_open: per pattern with a restricted set, a line
    "<pattern as UTF-8 hex> <code point> <code point> ...". Patterns without one are left out."""
    lines = []
    for pattern in schema_patterns(paths):
        rcs = restricted_set(pattern)
        if rcs is not None:
            lines.append(pattern.encode("utf-8").hex() + " " + " ".join(map(str, rcs)))
    return ("\n".join(lines) + "\n").encode("ascii")
