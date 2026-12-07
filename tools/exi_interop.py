"""EXI interoperability check between exip (C), EXIficient (Java) and rexi (Rust).

Implementations:
  C     exip through dms/exi.py ExiCodec (always present after tools/build_exi.py)
  Java  EXIficient 1.0.7 through tools/exificient/ExiBridge.java (needs a JDK and the jars)
  Rust  rexi 0.3.1 through tools/rexi_bridge (needs the built bridge)
For every A-GRA message (minimal valid instance from tools/json_skeleton.py), each available implementation
encodes it, and each available implementation decodes every encoder's stream. A decoded document must pass
the XSD and carry the same content as the original (compared as OMS JSON). The check also reports which
encoders produce byte-identical streams.

Setup (not in git, see docs/exi_survey.md):
    third_party/jdk/<jdk>/bin/java, third_party/exificient-1.0.7/*.jar
    third_party/rexi (v0.3.1) and the bridge built into third_party/rexi_bridge_target/release/
Usage:
    uv run python tools/exi_interop.py [--dtr] [--limit N] [--keep]
tests/test_exi_interop.py runs the same check when the implementations are present.
"""
from __future__ import annotations

import argparse
import itertools
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lxml import etree  # noqa: E402

from dms.exi import ExiCodec, ExiError, grammar_xsd  # noqa: E402
from server.omsjson import InvalidMessage, OmsJsonCodec  # noqa: E402
from tools.json_skeleton import SkeletonBuilder  # noqa: E402

THIRD = ROOT / "third_party"
JARS = THIRD / "exificient-1.0.7"
TOOLS = ROOT / "tools" / "exificient"
REXI_BRIDGE = THIRD / "rexi_bridge_target" / "release" / ("rexi_bridge.exe" if sys.platform == "win32" else "rexi_bridge")
XSDS = ["A-GRA_MessageDefinitions_v6_0_a.xsd", "A-GRA_SecurityMarkings_v6_0_a.xsd"]
NAMES = {"c": "C (exip)", "j": "Java (EXIficient)", "r": "Rust (rexi)"}


def find_java() -> Path | None:
    found = sorted(THIRD.glob("jdk/*/bin/java.exe")) + sorted(THIRD.glob("jdk/*/bin/java"))
    if found:
        return found[-1]
    on_path = shutil.which("java")
    return Path(on_path) if on_path else None


def java_available() -> bool:
    return find_java() is not None and any(JARS.glob("exificient-*.jar"))


def rexi_available() -> bool:
    return REXI_BRIDGE.exists()


def available() -> bool:
    """True when at least one other implementation than exip is present."""
    return java_available() or rexi_available()


def run_java(java: Path, source: str, *args) -> str:
    r = subprocess.run([str(java), "-cp", str(JARS / "*"), str(TOOLS / source), *map(str, args)],
                       capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"{source} failed:\n{r.stdout}\n{r.stderr}")
    return r.stdout.strip()


def run_rexi(*args) -> str:
    r = subprocess.run([str(REXI_BRIDGE), *map(str, args)], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"rexi_bridge failed:\n{r.stdout}\n{r.stderr}")
    return r.stdout.strip()


def _content(codec: OmsJsonCodec, xml: bytes):
    """Validated OMS JSON of a document, so prefixes and number spelling do not count as differences."""
    root = etree.fromstring(xml)
    codec.validate_xml(root)
    return codec.xml_to_json(root)


def _first_line(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace").splitlines()[0] if path.exists() else "no output"


def run(limit: int | None = None, dtr: bool = False, keep: bool = False, log=print,
        impls: str | None = None) -> dict:
    """Encode with every implementation and decode every stream with every implementation.

    Returns {"total", "impls", "failures": {"<enc>2<dec>": {name: reason}}, "identical": {"<a><b>": n},
    "work", "dtr"}. "work" is the folder with all files when keep is set."""
    chosen = [i for i in (impls or "cjr") if i == "c" or (i == "j" and java_available()) or (i == "r" and rexi_available())]
    codec = OmsJsonCodec()
    builder = SkeletonBuilder(codec)
    names = codec.message_names()[:limit] if limit else codec.message_names()
    work = Path(tempfile.mkdtemp(prefix="exi_interop_"))
    (work / "grammar").mkdir()
    (work / "xml").mkdir()
    for name in XSDS:
        (work / "grammar" / name).write_bytes(grammar_xsd((ROOT / "schema" / name).read_bytes()))
    grammar = work / "grammar" / XSDS[0]
    java = find_java() if "j" in chosen else None

    wanted = {}
    for name in names:
        xml = codec.to_xml_bytes(builder.message(name))
        wanted[name] = _content(codec, xml)
        (work / "xml" / f"{name}.xml").write_bytes(xml)

    failures = {f"{a}2{b}": {} for a in chosen for b in chosen}
    with ExiCodec(dtr=dtr) as exi:
        # encode
        for enc in chosen:
            out = work / f"{enc}_exi"
            if enc == "c":
                out.mkdir()
                for name in names:
                    try:
                        (out / f"{name}.exi").write_bytes(exi.encode((work / "xml" / f"{name}.xml").read_bytes()))
                    except ExiError as e:
                        (out / f"{name}.err").write_text(str(e), encoding="utf-8")
            elif enc == "j":
                log(run_java(java, "ExiBridge.java", "encode", grammar, work / "xml", out) + f" ({NAMES['j']} encoder)")
            else:
                log(run_rexi("encode", grammar, work / "xml", out) + f" ({NAMES['r']} encoder)")
        # decode the streams of every encoder with the external decoders
        for enc, dec in itertools.product(chosen, chosen):
            if dec == "j":
                log(run_java(java, "ExiBridge.java", "decode", grammar, work / f"{enc}_exi", work / f"{enc}2j")
                    + f" ({NAMES['j']} decoder on {NAMES[enc]} streams)")
            elif dec == "r":
                log(run_rexi("decode", grammar, work / f"{enc}_exi", work / f"{enc}2r")
                    + f" ({NAMES['r']} decoder on {NAMES[enc]} streams)")
        # compare
        for name in names:
            for enc, dec in itertools.product(chosen, chosen):
                key, stream = f"{enc}2{dec}", work / f"{enc}_exi" / f"{name}.exi"
                if not stream.exists():
                    failures[key][name] = f"{NAMES[enc]} could not encode: " + _first_line(work / f"{enc}_exi" / f"{name}.err")
                    continue
                try:
                    if dec == "c":
                        got_xml = exi.decode(stream.read_bytes())
                    else:
                        out = work / key / f"{name}.xml"
                        if not out.exists():
                            failures[key][name] = f"{NAMES[dec]} could not decode: " + _first_line(work / key / f"{name}.err")
                            continue
                        got_xml = out.read_bytes()
                    got = _content(codec, got_xml)
                except (ExiError, InvalidMessage, etree.XMLSyntaxError) as e:
                    failures[key][name] = f"{type(e).__name__}: {e}"
                    continue
                if got != wanted[name]:
                    failures[key][name] = "content differs"

    identical = {}
    for a, b in itertools.combinations(chosen, 2):
        identical[a + b] = sum(
            1 for name in names
            if (work / f"{a}_exi" / f"{name}.exi").exists() and (work / f"{b}_exi" / f"{name}.exi").exists()
            and (work / f"{a}_exi" / f"{name}.exi").read_bytes() == (work / f"{b}_exi" / f"{name}.exi").read_bytes())

    if not keep:
        shutil.rmtree(work, ignore_errors=True)
    return {"total": len(names), "impls": chosen, "failures": failures, "identical": identical,
            "work": str(work) if keep else None, "dtr": dtr}


def report(result: dict, log=print) -> bool:
    total = result["total"]
    log(f"messages: {total}, DTR {'on' if result['dtr'] else 'off'}, implementations: "
        + ", ".join(NAMES[i] for i in result["impls"]))
    ok = True
    for key, bad in result["failures"].items():
        ok &= not bad
        log(f"{NAMES[key[0]]} -> {NAMES[key[2]]}: {total - len(bad)}/{total} identical content")
        kinds: dict[str, list[str]] = {}
        for n, r in bad.items():
            kinds.setdefault(r.split(":")[0], []).append(n)
        for kind, members in sorted(kinds.items(), key=lambda kv: -len(kv[1])):
            log(f"  {len(members):4d} {kind}: e.g. {members[0]}: {bad[members[0]][:200]}")
    for pair, n in result["identical"].items():
        log(f"byte-identical streams {NAMES[pair[0]]} vs {NAMES[pair[1]]}: {n}/{total}")
    if result["work"]:
        log(f"work folder: {result['work']}")
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dtr", action="store_true", help="enable the ICD Table 8-31 DTRs on the exip side")
    ap.add_argument("--limit", type=int, help="check only the first N messages")
    ap.add_argument("--keep", action="store_true", help="keep the work folder and print its path")
    ap.add_argument("--impls", default="cjr", help="implementations to include: c, j, r (default cjr)")
    args = ap.parse_args()
    if not available():
        raise SystemExit("neither EXIficient nor rexi is set up under third_party/ (see docs/exi_survey.md)")
    return 0 if report(run(args.limit, args.dtr, args.keep, impls=args.impls)) else 1


if __name__ == "__main__":
    sys.exit(main())
