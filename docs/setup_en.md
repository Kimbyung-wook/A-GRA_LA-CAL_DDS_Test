# Setup and migration

> 한국어(메인): [setup.md](setup.md) · [README](../README_en.md)

## Environment (uv)
* Managed with [uv](https://docs.astral.sh/uv/); isolated from system and other projects' Python
* Pinning files (commit all three together)
  * `pyproject.toml`: dependencies (`dev` group: pytest)
  * `.python-version`: Python 3.12.10
  * `uv.lock`: every package version
* `uv sync`: creates `.venv/` in the project, downloads Python 3.12.10 if needed
* `uv run <cmd>`: runs in that environment, re-syncs first if the lock changed; no activation needed
  * Activate only to use `python ...` directly: `.venv\Scripts\activate` on Windows, `source .venv/bin/activate` elsewhere
* Add/upgrade a package: `uv add <pkg>` / `uv add --dev <pkg>` / `uv lock --upgrade-package <pkg>`
* `requirements.txt`: generated from `uv.lock` for pip users (`pip install -r requirements.txt`)
  * Regenerate after dependency changes: `uv export --format requirements-txt --no-hashes -o requirements.txt`
* Not installed as a package (`[tool.uv] package = false`); scripts run from the repository root

## Moving to another machine (build + test)
* Two PowerShell scripts in `scripts/`: build through verification
* Python pinned to **3.12.10**
```
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1      # build: create .venv (uv.lock if uv is installed, else pip + requirements.txt) and the EXI codec
powershell -ExecutionPolicy Bypass -File scripts\test.ps1       # test: 155 pytest tests + both demos (local, DDS)
```
* EXI codec: built from `third_party/exip-0.5.4`, downloaded from SourceForge if the folder is missing
* `setup.ps1 -SkipExi`: skips the EXI codec (gateway not needed); EXI and gateway tests skipped
* `setup.ps1 -Pip`: pip only. Finds Python 3.12.10 via the py launcher or PATH, else `-Python <path to python.exe>`
* **No internet on the target**
  * On a connected machine run `scripts\download_wheels.ps1`: packages into `wheels\`, exip into `third_party\`
  * Copy both with the repository, then run `setup.ps1 -Pip -Wheelhouse wheels` on the target
  * Python 3.12.10 installer brought separately
  * Linux targets: `download_wheels.ps1 -Platform manylinux2014_x86_64`

## Schema
* No preparation step after cloning; `schema/` contains the A-GRA 6.0a XSDs
* `A-GRA_MessageDefinitions_v6_0_a.xsd` is a **patched copy**
  * Upstream include: `A-GRA_SecurityMarkings_v6_0.xsd` / actual ASK file name: `A-GRA_SecurityMarkings_v6_0_a.xsd`
  * Only this `schemaLocation` changed; rest identical to upstream (compared with the latest upstream `de2c141` on 2026-12-07)
* Schema marking: "Distribution Statement A. Approved for public release: distribution is unlimited."
* `schema/primitives.json`: cache of the `UCI_PRIMITIVE` annotations; rebuilt automatically when missing
* Re-importing the XSDs (e.g. a newer ASK release): download from the [Open Arsenal A-GRA repository](https://gitlab.com/open-arsenal/a-gra/standard) (GitLab) or copy from a local checkout; both apply the same include fix
  ```
  uv run python tools/prepare_schema.py --download [--ref main]          # branch, tag or commit
  uv run python tools/prepare_schema.py --src <checkout>/Schema
  ```
  * Without options: uses `../OpenArsenalGit/A-GRA_standard/Schema` if present, otherwise keeps the bundled schema and prints the commands above
