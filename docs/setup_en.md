# Setup and migration

> 한국어(메인): [setup.md](setup.md) · New here? Start with the [README](../README_en.md)

## Environment (uv)
The project is managed with [uv](https://docs.astral.sh/uv/) so its packages never touch the system or other projects' Python environments.
* `pyproject.toml` declares the dependencies (`dev` group: pytest), `.python-version` pins Python 3.12.10, and `uv.lock` pins every package version. Commit changes to all three together.
* `uv sync` creates `.venv/` inside the project, downloading Python 3.12.10 if needed. `uv run <cmd>` runs a command in that environment and re-syncs it first if the lock changed, so no activation is needed.
  (To use `python ...` directly, activate it: `.venv\Scripts\activate` on Windows, `source .venv/bin/activate` elsewhere.)
* Add or upgrade a package: `uv add <pkg>` / `uv add --dev <pkg>` / `uv lock --upgrade-package <pkg>`.
* `requirements.txt` is generated from `uv.lock` for pip users (`pip install -r requirements.txt`). Regenerate it after changing dependencies: `uv export --format requirements-txt --no-hashes -o requirements.txt`.
* The project is not installed as a package (`[tool.uv] package = false`); scripts run from the repository root.

## Moving to another machine (build + test)
The PowerShell scripts in `scripts/` build and verify the environment in one go. Python is pinned to **3.12.10**.
```
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1      # build: create .venv (uv.lock if uv is installed, else pip + requirements.txt) and the EXI codec
powershell -ExecutionPolicy Bypass -File scripts\test.ps1       # test: 128 pytest tests + both demos (local, DDS)
```
* The EXI codec is built from `third_party/exip-0.5.4`, downloaded from SourceForge if the folder is missing. `setup.ps1 -SkipExi` skips it when the gateway is not needed; the EXI and gateway tests are then skipped.
* `setup.ps1 -Pip` uses pip only. It looks for Python 3.12.10 through the py launcher or PATH; pass `-Python <path to python.exe>` otherwise.
* **No internet on the target:** on a connected machine run `scripts\download_wheels.ps1` to fill `wheels\` and fetch exip into `third_party\`, copy both with the repository, then run `setup.ps1 -Pip -Wheelhouse wheels` on the target. Bring the Python 3.12.10 installer separately.
  For Linux targets use `download_wheels.ps1 -Platform manylinux2014_x86_64`.

## Schema
`schema/` already contains the A-GRA 6.0a XSDs, so no preparation step is needed after cloning.
* `A-GRA_MessageDefinitions_v6_0_a.xsd` is a **patched copy**. Upstream it includes `A-GRA_SecurityMarkings_v6_0.xsd`, but the ASK ships that file as `A-GRA_SecurityMarkings_v6_0_a.xsd`. Only this `schemaLocation` was changed; the content is otherwise identical (compared with the latest upstream `de2c141` on 2026-12-07).
* The schema carries "Distribution Statement A. Approved for public release: distribution is unlimited."
* `schema/primitives.json` is a cache of the `UCI_PRIMITIVE` annotations. It is rebuilt automatically when missing.
* To re-import the XSDs (for example a newer ASK release), download them from the [Open Arsenal A-GRA repository](https://gitlab.com/open-arsenal/a-gra/standard) (GitLab) or copy them from a local checkout. Both paths apply the same include fix:
  ```
  uv run python tools/prepare_schema.py --download [--ref main]          # branch, tag or commit
  uv run python tools/prepare_schema.py --src <checkout>/Schema
  ```
  Without options the script uses `../OpenArsenalGit/A-GRA_standard/Schema` if it exists. Otherwise it keeps the bundled schema and prints the commands above.
