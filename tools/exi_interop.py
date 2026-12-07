"""EXI interoperability check: exip (C, dms/exi.py) <-> EXIficient (Java, tools/exificient/ExiBridge.java).

For every A-GRA message (minimal valid instance from tools/json_skeleton.py):
  C -> Java: ExiCodec encodes, EXIficient decodes
  Java -> C: EXIficient encodes, ExiCodec decodes
Each decoded document must pass the XSD and carry the same content as the original (compared as OMS JSON).
Also reports how many EXI streams are byte-identical between the two encoders.

Needs a JDK and the EXIficient jars (not in git):
    third_party/jdk/<jdk>/bin/java, third_party/exificient-1.0.7/*.jar
Usage:
    uv run python tools/exi_interop.py [--dtr] [--limit N] [--keep]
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
BRIDGE = ROOT / "tools" / "exificient" / "ExiBridge.java"
XSDS = ["A-GRA_MessageDefinitions_v6_0_a.xsd", "A-GRA_SecurityMarkings_v6_0_a.xsd"]


def find_java() -> Path:
    found = sorted(THIRD.glob("jdk/*/bin/java.exe")) + sorted(THIRD.glob("jdk/*/bin/java"))
    if found:
        return found[-1]
    on_path = shutil.which("java")
    if on_path:
        return Path(on_path)
    raise SystemExit("no JDK: unpack one into third_party/jdk/ (see docs/dms_gateway.md)")


def run_bridge(java: Path, mode: str, grammar: Path, src: Path, dst: Path) -> str:
    cp = str(JARS / "*")
    r = subprocess.run([str(java), "-cp", cp, str(BRIDGE), mode, str(grammar), str(src), str(dst)],
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"ExiBridge {mode} failed:\n{r.stdout}\n{r.stderr}")
    return r.stdout.strip()


def content(codec: OmsJsonCodec, xml: bytes):
    """Validated OMS JSON of a document, so prefixes and number spelling do not count as differences."""
    root = etree.fromstring(xml)
    codec.validate_xml(root)
    return codec.xml_to_json(root)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dtr", action="store_true", help="enable the ICD Table 8-31 DTRs on the exip side")
    ap.add_argument("--limit", type=int, help="check only the first N messages")
    ap.add_argument("--keep", action="store_true", help="keep the work folder and print its path")
    args = ap.parse_args()

    java = find_java()
    codec = OmsJsonCodec()
    builder = SkeletonBuilder(codec)
    names = codec.message_names()[: args.limit] if args.limit else codec.message_names()
    work = Path(tempfile.mkdtemp(prefix="exi_interop_"))
    dirs = {k: work / k for k in ("grammar", "xml", "c_exi", "c2j", "j_exi")}
    for d in dirs.values():
        d.mkdir()
    for name in XSDS:
        (dirs["grammar"] / name).write_bytes(grammar_xsd((ROOT / "schema" / name).read_bytes()))
    grammar = dirs["grammar"] / XSDS[0]

    originals: dict[str, bytes] = {}
    c_fail: dict[str, str] = {}
    with ExiCodec(dtr=args.dtr) as exi:
        for name in names:
            xml = codec.to_xml_bytes(builder.message(name))
            originals[name] = xml
            (dirs["xml"] / f"{name}.xml").write_bytes(xml)
            try:
                (dirs["c_exi"] / f"{name}.exi").write_bytes(exi.encode(xml))
            except ExiError as e:
                c_fail[name] = str(e)

        print(run_bridge(java, "decode", grammar, dirs["c_exi"], dirs["c2j"]), "(C -> Java)")
        print(run_bridge(java, "encode", grammar, dirs["xml"], dirs["j_exi"]), "(Java encoder)")

        results = {"c2j": {}, "j2c": {}}
        identical = 0
        for name, xml in originals.items():
            want = content(codec, xml)
            # C -> Java
            out = dirs["c2j"] / f"{name}.xml"
            if name in c_fail:
                results["c2j"][name] = f"exip could not encode: {c_fail[name]}"
            elif not out.exists():
                err = (dirs["c2j"] / f"{name}.err").read_text(encoding="utf-8").splitlines()[0]
                results["c2j"][name] = f"EXIficient could not decode: {err}"
            else:
                try:
                    got = content(codec, out.read_bytes())
                    results["c2j"][name] = None if got == want else "content differs"
                except (InvalidMessage, etree.XMLSyntaxError) as e:
                    results["c2j"][name] = f"decoded document invalid: {e}"
            # Java -> C
            jx = dirs["j_exi"] / f"{name}.exi"
            if not jx.exists():
                err = (dirs["j_exi"] / f"{name}.err").read_text(encoding="utf-8").splitlines()[0]
                results["j2c"][name] = f"EXIficient could not encode: {err}"
                continue
            data = jx.read_bytes()
            cx = dirs["c_exi"] / f"{name}.exi"
            identical += cx.exists() and cx.read_bytes() == data
            try:
                got = content(codec, exi.decode(data))
                results["j2c"][name] = None if got == want else "content differs"
            except (ExiError, InvalidMessage, etree.XMLSyntaxError) as e:
                results["j2c"][name] = f"exip could not decode: {e}"

    total = len(originals)
    print(f"messages: {total}, DTR {'on' if args.dtr else 'off'}, java: {java}")
    for key, label in (("c2j", "C -> Java"), ("j2c", "Java -> C")):
        bad = {n: r for n, r in results[key].items() if r}
        print(f"{label}: {total - len(bad)}/{total} identical content")
        kinds: dict[str, list[str]] = {}
        for n, r in bad.items():
            kinds.setdefault(r.split(":")[0], []).append(n)
        for kind, members in sorted(kinds.items(), key=lambda kv: -len(kv[1])):
            print(f"  {len(members):4d} {kind}: e.g. {members[0]}: {bad[members[0]][:200]}")
    print(f"byte-identical EXI streams (C vs Java encoder): {identical}/{total}")
    if args.keep:
        print(f"work folder: {work}")
    else:
        shutil.rmtree(work, ignore_errors=True)
    return 0 if all(r is None for k in results for r in results[k].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
