"""Check exip against reference streams of the W3C EXI test suite (https://github.com/w3c/exi-testsuite).

Only the streams matching the A-GRA configuration are used: schema-informed, strict, bit-packed, no
Preserve options, no datatype representation map. For each stream:

- decode: exip decodes the reference stream; the result is re-encoded by exip and must give the
  reference bytes again (this avoids comparing lexical forms such as "1" and "1.0E0").
- encode: exip encodes the source XML document; the bytes must equal the reference stream.

The suite is an interoperability framework, not a conformance test: agreement with AgileDelta
EfficientXML, Canon and the canonical-EXI streams is evidence, not certification.

    uv run python tools/exi_w3c.py [--suite DIR] [--impl EfficientXML5.0,Canon,canonical]

Each schema runs in a child process, so a crash in exip is reported as such for that schema only.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from lxml import etree

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
SUITE = ROOT / "third_party" / "exi-testsuite-dl" / "exi-testsuite-master"
XSD = "http://www.w3.org/2001/XMLSchema"
# implementation -> accepted flag strings (out-of-band options) and flags with options in the header
FLAGS = {"EfficientXML5.0": ("v", "vo"), "Canon": ("v", "vo"), "canonical": ("vi",)}


def streams(suite: Path, impls: list[str]) -> list[dict]:
    """Reference streams for our configuration: name.exi%<preserve>%<flags>%...%<schema>[%dtr...]."""
    out = []
    for impl in impls:
        for f in sorted((suite / "encodings" / impl).rglob("*.exi%*")):
            parts = f.name.split("%")
            # 2010 streams have no profile field (7 parts); later ones 8; more parts mean DTR maps
            if len(parts) not in (7, 8) or parts[1] or parts[2] not in FLAGS[impl] or any(parts[3:-1]) or not parts[-1]:
                continue
            rel = f.parent.relative_to(suite / "encodings" / impl)
            # canonical: encodings/canonical/<producer>/data/... ; others: encodings/<impl>/data/...
            producer = rel.parts[0] if impl == "canonical" else impl
            if impl == "canonical":
                rel = Path(*rel.parts[1:])
            out.append({"impl": impl, "producer": producer, "stream": str(f),
                        "xml": str(suite / rel / (parts[0][:-4] + ".xml")),
                        "xsd": str(suite / parts[-1].replace("@", "/")),
                        "options": parts[2].endswith("o")})
    return out


def closure(xsd: Path) -> list[Path]:
    """The schema and every schema it imports or includes (by schemaLocation), main schema first."""
    seen: list[Path] = []
    todo = [xsd.resolve()]
    while todo:
        p = todo.pop(0)
        if p in seen or not p.exists():
            continue
        seen.append(p)
        for el in etree.parse(str(p)).getroot():
            if el.tag in (f"{{{XSD}}}import", f"{{{XSD}}}include", f"{{{XSD}}}redefine") and el.get("schemaLocation"):
                todo.append((p.parent / el.get("schemaLocation")).resolve())
    return seen


def run_group(xsd: str, items: list[dict]) -> list[dict]:
    """Child process: build the grammars for one schema and check its streams."""
    from dms.exi import ExiCodec, encode_schemaless, xsd_to_events

    results = []
    srcs = closure(Path(xsd))
    with tempfile.TemporaryDirectory() as tmp:
        grammars = []
        for i, s in enumerate(srcs):
            g = Path(tmp) / f"{i}.xsd.exi"
            g.write_bytes(encode_schemaless(xsd_to_events(s.read_bytes())))
            grammars.append(g)
        codecs = {}
        for opt in sorted({it["options"] for it in items}):
            try:
                codecs[opt] = ExiCodec(schemas=grammars, sources=srcs, dtr=False, options=opt)
            except Exception as e:  # noqa: BLE001 - reported per stream
                codecs[opt] = e
        for it in items:
            r = dict(it)
            codec = codecs[it["options"]]
            if isinstance(codec, Exception):
                r["decode"] = r["encode"] = f"grammar: {codec}"
                results.append(r)
                continue
            ref = Path(it["stream"]).read_bytes()
            # 2010 streams carry a preview version header (10 p 1 vvvv: draft vvvv+1); the rest of
            # the first byte is the same, so compare against the final version 1 header (10 p 0 0000).
            if ref and ref[0] & 0xD0 == 0x90:
                r["preview"] = ref[0] & 0x0F
                ref = bytes([ref[0] & 0xE0]) + ref[1:]
            try:
                xml = codec.decode(ref)
                again = codec.encode(xml)
                r["decode"] = "ok" if again == ref else f"reencode differs: {again.hex()} vs {ref.hex()}"
            except Exception as e:  # noqa: BLE001
                r["decode"] = f"error: {e}"
            try:
                if not Path(it["xml"]).exists():
                    r["encode"] = "no source xml"
                else:
                    mine = codec.encode(Path(it["xml"]).read_bytes())
                    r["encode"] = "ok" if mine == ref else f"differs: {mine.hex()} vs {ref.hex()}"
            except Exception as e:  # noqa: BLE001
                r["encode"] = f"error: {e}"
            results.append(r)
    return results


def run(suite: Path = SUITE, impls: list[str] | None = None, log=print) -> list[dict]:
    items = streams(suite, impls or list(FLAGS))
    groups: dict[str, list[dict]] = defaultdict(list)
    for it in items:
        groups[it["xsd"]].append(it)
    results = []
    for xsd, group in sorted(groups.items()):
        proc = subprocess.run([sys.executable, __file__, "--child"], input=json.dumps([xsd, group]),
                              capture_output=True, text=True, encoding="utf-8", timeout=600)
        if proc.returncode != 0:
            msg = f"child exit {proc.returncode}: {proc.stderr.strip().splitlines()[-1:] }"
            results += [dict(it, decode=msg, encode=msg) for it in group]
        else:
            results += json.loads(proc.stdout)
        log(f"{Path(xsd).relative_to(suite)}: {len(group)} streams")
    return results


def _kind(v: str) -> str:
    return "ok" if v == "ok" else v.split(":")[0]


def main() -> None:
    sys.stdout.reconfigure(errors="backslashreplace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--suite", type=Path, default=SUITE)
    ap.add_argument("--impl", default=",".join(FLAGS))
    ap.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--json", type=Path, help="write every result to this file")
    a = ap.parse_args()
    if a.child:
        xsd, items = json.loads(sys.stdin.read())
        print(json.dumps(run_group(xsd, items)))
        return
    res = run(a.suite, a.impl.split(","), log=lambda *_: None)
    if a.json:
        a.json.write_text(json.dumps(res, indent=1), encoding="utf-8")
    table = Counter((r["producer"], r["options"], "decode", _kind(r["decode"])) for r in res)
    table += Counter((r["producer"], r["options"], "encode", _kind(r["encode"])) for r in res)
    for key in sorted(table):
        print(*key, table[key], sep="\t")


if __name__ == "__main__":
    main()
