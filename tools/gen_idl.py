"""Regenerate Python bindings for idl/*.idl with the idlc bundled in the cyclonedds wheel.

    uv run python tools/gen_idl.py

Output goes to dms/generated/ (one package per top-level IDL module, e.g. AGRA/DMS).
idlc's Python backend writes into the current directory, so it runs with cwd set there.
"""
import os
import subprocess
import sys
from pathlib import Path

import cyclonedds
from cyclonedds.__library__ import library_path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dms" / "generated"


def main() -> int:
    pkg = Path(cyclonedds.__file__).resolve().parent
    idlc = pkg / ".libs" / ("idlc.exe" if os.name == "nt" else "idlc")
    idlpy = next(pkg.glob("_idlpy*"))
    env = os.environ.copy()
    # idlc needs cycloneddsidl / ddsc from the wheel's library folder.
    env["PATH"] = os.pathsep.join([str(library_path.parent), env.get("PATH", "")])
    OUT.mkdir(parents=True, exist_ok=True)
    rc = 0
    for idl in sorted((ROOT / "idl").glob("*.idl")):
        print(f"idlc -l py {idl.relative_to(ROOT)} -> {OUT.relative_to(ROOT)}")
        rc |= subprocess.call([str(idlc), "-l", str(idlpy), str(idl)], cwd=OUT, env=env)
    return rc


if __name__ == "__main__":
    sys.exit(main())
