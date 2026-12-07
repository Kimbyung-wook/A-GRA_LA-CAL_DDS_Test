# 설치와 이관

> English: [setup_en.md](setup_en.md) · 처음이라면 [README](../README.md)부터

## 실행 환경 (uv)
이 프로젝트는 [uv](https://docs.astral.sh/uv/)로 관리합니다. 패키지가 시스템 Python이나 다른 프로젝트의 환경에 섞이지 않습니다.
* `pyproject.toml`에 의존성(`dev` 그룹: pytest)을, `.python-version`에 Python 3.12.10을, `uv.lock`에 모든 패키지 버전을 고정합니다. 세 파일은 함께 커밋합니다.
* `uv sync`는 프로젝트 안에 `.venv/`를 만들고, 필요하면 Python 3.12.10도 내려받습니다. `uv run <명령>`은 그 환경에서 명령을 실행하며, lock이 바뀌었으면 먼저 동기화하므로 따로 활성화할 필요가 없습니다.
  (`python ...`을 직접 쓰려면 활성화합니다. Windows: `.venv\Scripts\activate`, 그 외: `source .venv/bin/activate`)
* 패키지 추가/업그레이드: `uv add <pkg>` / `uv add --dev <pkg>` / `uv lock --upgrade-package <pkg>`
* pip 사용자용 `requirements.txt`는 `uv.lock`에서 만든 파일입니다(`pip install -r requirements.txt`). 의존성을 바꾸면 다시 만듭니다: `uv export --format requirements-txt --no-hashes -o requirements.txt`
* 패키지로 설치하지 않습니다(`[tool.uv] package = false`). 스크립트는 저장소 루트에서 실행합니다.

## 다른 PC로 이관 (빌드 + 시험)
`scripts/`의 PowerShell 스크립트로 환경 구성부터 검증까지 한 번에 합니다. Python은 **3.12.10**으로 고정되어 있습니다.
```
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1      # 빌드: .venv 생성 (uv가 있으면 uv.lock, 없으면 pip + requirements.txt) + EXI 코덱 빌드
powershell -ExecutionPolicy Bypass -File scripts\test.ps1       # 시험: pytest 121개 + 데모 2종(로컬, DDS)
```
* EXI 코덱은 `third_party/exip-0.5.4`로 빌드하며, 폴더가 없으면 SourceForge에서 받습니다. 게이트웨이가 필요 없으면 `setup.ps1 -SkipExi`로 건너뜁니다. 이때 EXI·게이트웨이 시험은 skip됩니다.
* uv 없이 pip로만 구성하려면 `setup.ps1 -Pip`. Python 3.12.10을 py 런처나 PATH에서 찾고, 없으면 `-Python <python.exe 경로>`로 지정합니다.
* **인터넷이 없는 PC**: 인터넷이 되는 PC에서 `scripts\download_wheels.ps1`로 `wheels\`에 패키지와 `third_party\`에 exip를 받아 저장소와 함께 옮긴 뒤, 대상 PC에서 `setup.ps1 -Pip -Wheelhouse wheels`를 실행합니다. Python 3.12.10 설치 파일은 따로 준비해야 합니다.
  리눅스용은 `download_wheels.ps1 -Platform manylinux2014_x86_64`로 받습니다.

## 스키마
`schema/`에 A-GRA 6.0a XSD가 이미 들어 있으므로 clone 후 별도 준비 단계가 필요 없습니다.
* `A-GRA_MessageDefinitions_v6_0_a.xsd`는 **보정된 사본**입니다. 원본은 `A-GRA_SecurityMarkings_v6_0.xsd`를 include하지만, ASK에 실제로 들어 있는 파일명은 `A-GRA_SecurityMarkings_v6_0_a.xsd`입니다. 이 `schemaLocation` 한 곳만 고쳤고 나머지 내용은 원본과 같습니다(2026-12-07 원격 최신본 `de2c141`과 대조).
* 스키마에는 "Distribution Statement A. Approved for public release: distribution is unlimited." 표기가 있습니다.
* `schema/primitives.json`은 `UCI_PRIMITIVE` 주석을 추출한 캐시입니다. 없으면 자동으로 다시 만듭니다.
* XSD를 다시 가져오려면(예: ASK 새 릴리스) [Open Arsenal A-GRA 저장소](https://gitlab.com/open-arsenal/a-gra/standard)(GitLab)에서 내려받거나 로컬 checkout에서 복사합니다. 두 방식 모두 같은 include 보정을 적용합니다.
  ```
  uv run python tools/prepare_schema.py --download [--ref main]          # 브랜치, 태그 또는 커밋
  uv run python tools/prepare_schema.py --src <checkout>/Schema
  ```
  옵션 없이 실행하면 `../OpenArsenalGit/A-GRA_standard/Schema`가 있을 때 그 경로를 씁니다. 없으면 포함된 스키마를 그대로 두고 위 명령을 안내합니다.
