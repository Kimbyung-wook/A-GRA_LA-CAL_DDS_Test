"""EXI interoperability check: exip (C, dms/exi.py) and EXIficient (Java, tools/exificient/ExiBridge.java).

For every A-GRA message (minimal valid instance from tools/json_skeleton.py) four exchanges are checked:
  C -> C        ExiCodec encodes, ExiCodec decodes
  Java -> Java  EXIficient encodes, EXIficient decodes
  C -> Java     ExiCodec encodes, EXIficient decodes
  Java -> C     EXIficient encodes, ExiCodec decodes
Each decoded document must pass the XSD and carry the same content as the original (compared as OMS JSON).
It also counts the EXI streams that are byte-identical between the two encoders.

Needs a JDK and the EXIficient jars (not in git, see docs/dms_gateway.md):
    third_party/jdk/<jdk>/bin/java, third_party/exificient-1.0.7/*.jar
Usage:
    uv run python tools/exi_interop.py [--dtr] [--limit N] [--keep]
tests/test_exi_interop.py runs the same check when the JDK and jars are present.
"""
from __future__ import annotations

import argparse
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
XSDS = ["A-GRA_MessageDefinitions_v6_0_a.xsd", "A-GRA_SecurityMarkings_v6_0_a.xsd"]
DIRECTIONS = {"c2c": "C -> C", "j2j": "Java -> Java", "c2j": "C -> Java", "j2c": "Java -> C"}


def find_java() -> Path | None:
    found = sorted(THIRD.glob("jdk/*/bin/java.exe")) + sorted(THIRD.glob("jdk/*/bin/java"))
    if found:
        return found[-1]
    on_path = shutil.which("java")
    return Path(on_path) if on_path else None


def available() -> bool:
    """True when a JDK and the EXIficient jars are present."""
    return find_java() is not None and any(JARS.glob("exificient-*.jar"))


def run_java(java: Path, source: str, *args: str) -> str:
    r = subprocess.run([str(java), "-cp", str(JARS / "*"), str(TOOLS / source), *map(str, args)],
                       capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"{source} failed:\n{r.stdout}\n{r.stderr}")
    return r.stdout.strip()


def _content(codec: OmsJsonCodec, xml: bytes):
    """Validated OMS JSON of a document, so prefixes and number spelling do not count as differences."""
    root = etree.fromstring(xml)
    codec.validate_xml(root)
    return codec.xml_to_json(root)


def _first_line(path: Path) -> str:
    return path.read_text(encoding="utf-8").splitlines()[0] if path.exists() else "no output"


def run(limit: int | None = None, dtr: bool = False, keep: bool = False, log=print) -> dict:
    """Run the four exchanges. Returns {"total", "identical_bytes", "failures": {direction: {name: reason}},
    "work"}; "work" is the folder with all files when keep is set."""
    java = find_java()
    if java is None or not available():
        raise RuntimeError("no JDK or EXIficient jars under third_party/ (see docs/dms_gateway.md)")
    codec = OmsJsonCodec()
    builder = SkeletonBuilder(codec)
    names = codec.message_names()[:limit] if limit else codec.message_names()
    work = Path(tempfile.mkdtemp(prefix="exi_interop_"))
    d = {k: work / k for k in ("grammar", "xml", "c_exi", "j_exi", "c2j", "j2j")}
    for p in d.values():
        p.mkdir()
    for name in XSDS:
        (d["grammar"] / name).write_bytes(grammar_xsd((ROOT / "schema" / name).read_bytes()))
    grammar = d["grammar"] / XSDS[0]

    failures: dict[str, dict[str, str]] = {k: {} for k in DIRECTIONS}
    wanted: dict[str, object] = {}
    identical = 0
    with ExiCodec(dtr=dtr) as exi:
        for name in names:
            xml = codec.to_xml_bytes(builder.message(name))
            wanted[name] = _content(codec, xml)
            (d["xml"] / f"{name}.xml").write_bytes(xml)
            try:
                (d["c_exi"] / f"{name}.exi").write_bytes(exi.encode(xml))
            except ExiError as e:
                failures["c2c"][name] = failures["c2j"][name] = f"exip could not encode: {e}"

        log(run_java(java, "ExiBridge.java", "encode", grammar, d["xml"], d["j_exi"]) + " (Java encoder)")
        log(run_java(java, "ExiBridge.java", "decode", grammar, d["c_exi"], d["c2j"]) + " (Java decoder on C streams)")
        log(run_java(java, "ExiBridge.java", "decode", grammar, d["j_exi"], d["j2j"]) + " (Java decoder on Java streams)")

        def check(direction: str, name: str, decode) -> None:
            if name in failures[direction]:
                return
            try:
                got = _content(codec, decode())
            except (ExiError, InvalidMessage, etree.XMLSyntaxError, OSError) as e:
                failures[direction][name] = f"{type(e).__name__}: {e}"
                return
            if got != wanted[name]:
                failures[direction][name] = "content differs"

        for name in names:
            c_exi, j_exi = d["c_exi"] / f"{name}.exi", d["j_exi"] / f"{name}.exi"
            if not j_exi.exists():
                failures["j2j"][name] = failures["j2c"][name] = \
                    "EXIficient could not encode: " + _first_line(d["j_exi"] / f"{name}.err")
            if c_exi.exists() and j_exi.exists() and c_exi.read_bytes() == j_exi.read_bytes():
                identical += 1
            check("c2c", name, lambda: exi.decode(c_exi.read_bytes()))
            if not (d["c2j"] / f"{name}.xml").exists() and name not in failures["c2j"]:
                failures["c2j"][name] = "EXIficient could not decode: " + _first_line(d["c2j"] / f"{name}.err")
            check("c2j", name, lambda: (d["c2j"] / f"{name}.xml").read_bytes())
            if not (d["j2j"] / f"{name}.xml").exists() and name not in failures["j2j"]:
                failures["j2j"][name] = "EXIficient could not decode: " + _first_line(d["j2j"] / f"{name}.err")
            check("j2j", name, lambda: (d["j2j"] / f"{name}.xml").read_bytes())
            check("j2c", name, lambda: exi.decode(j_exi.read_bytes()))

    if not keep:
        shutil.rmtree(work, ignore_errors=True)
    return {"total": len(names), "identical_bytes": identical, "failures": failures,
            "work": str(work) if keep else None, "java": str(java), "dtr": dtr}


def report(result: dict, log=print) -> bool:
    total = result["total"]
    log(f"messages: {total}, DTR {'on' if result['dtr'] else 'off'}, java: {result['java']}")
    ok = True
    for key, label in DIRECTIONS.items():
        bad = result["failures"][key]
        ok &= not bad
        log(f"{label}: {total - len(bad)}/{total} identical content")
        kinds: dict[str, list[str]] = {}
        for n, r in bad.items():
            kinds.setdefault(r.split(":")[0], []).append(n)
        for kind, members in sorted(kinds.items(), key=lambda kv: -len(kv[1])):
            log(f"  {len(members):4d} {kind}: e.g. {members[0]}: {bad[members[0]][:200]}")
    log(f"byte-identical EXI streams (C vs Java encoder): {result['identical_bytes']}/{total}")
    if result["work"]:
        log(f"work folder: {result['work']}")
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dtr", action="store_true", help="enable the ICD Table 8-31 DTRs on the exip side")
    ap.add_argument("--limit", type=int, help="check only the first N messages")
    ap.add_argument("--keep", action="store_true", help="keep the work folder and print its path")
    args = ap.parse_args()
    if not available():
        raise SystemExit("no JDK or EXIficient jars under third_party/ (see docs/dms_gateway.md)")
    return 0 if report(run(args.limit, args.dtr, args.keep)) else 1


if __name__ == "__main__":
    sys.exit(main())
