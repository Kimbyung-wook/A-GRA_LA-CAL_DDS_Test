# 설치와 이관

> English: [setup_en.md](setup_en.md) · [README](../README.md)

## 실행 환경 (uv)
* [uv](https://docs.astral.sh/uv/)로 관리, 시스템 Python·다른 프로젝트 환경과 분리
* 고정 파일(세 파일 함께 커밋)
  * `pyproject.toml`: 의존성(`dev` 그룹: pytest)
  * `.python-version`: Python 3.12.10
  * `uv.lock`: 모든 패키지 버전
* `uv sync`: 프로젝트 안에 `.venv/` 생성, 필요 시 Python 3.12.10 다운로드
* `uv run <명령>`: 해당 환경에서 실행, lock 변경 시 먼저 동기화. 활성화 불필요
  * `python ...` 직접 사용 시에만 활성화: Windows `.venv\Scripts\activate`, 그 외 `source .venv/bin/activate`
* 패키지 추가/업그레이드: `uv add <pkg>` / `uv add --dev <pkg>` / `uv lock --upgrade-package <pkg>`
* `requirements.txt`: `uv.lock`에서 만든 pip 사용자용 파일(`pip install -r requirements.txt`)
  * 의존성 변경 시 재생성: `uv export --format requirements-txt --no-hashes -o requirements.txt`
* 패키지 설치 안 함(`[tool.uv] package = false`). 스크립트는 저장소 루트에서 실행

## 다른 PC로 이관 (빌드 + 시험)
* `scripts/`의 PowerShell 스크립트 2개: 환경 구성~검증
* Python **3.12.10** 고정
```
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1      # 빌드: .venv 생성 (uv가 있으면 uv.lock, 없으면 pip + requirements.txt) + EXI 코덱 빌드
powershell -ExecutionPolicy Bypass -File scripts\test.ps1       # 시험: pytest 155개 + 데모 2종(로컬, DDS)
```
* EXI 코덱: `third_party/exip-0.5.4`로 빌드, 폴더 없으면 SourceForge에서 다운로드
* `setup.ps1 -SkipExi`: EXI 코덱 생략(게이트웨이 불필요 시), EXI·게이트웨이 시험 skip
* `setup.ps1 -Pip`: uv 없이 pip만 사용. Python 3.12.10을 py 런처·PATH에서 탐색, 없으면 `-Python <python.exe 경로>`로 지정
* **인터넷이 없는 PC**
  * 인터넷 PC에서 `scripts\download_wheels.ps1` 실행: `wheels\`에 패키지, `third_party\`에 exip 다운로드
  * 저장소와 함께 대상 PC로 복사 후 `setup.ps1 -Pip -Wheelhouse wheels` 실행
  * Python 3.12.10 설치 파일은 별도 준비
  * 리눅스용: `download_wheels.ps1 -Platform manylinux2014_x86_64`

## 스키마
* clone 후 준비 단계 없음. `schema/`에 A-GRA 6.0a XSD 포함
* `A-GRA_MessageDefinitions_v6_0_a.xsd`는 **보정된 사본**
  * 원본 include: `A-GRA_SecurityMarkings_v6_0.xsd` / ASK 실제 파일명: `A-GRA_SecurityMarkings_v6_0_a.xsd`
  * 이 `schemaLocation` 한 곳만 수정, 나머지는 원본과 동일(2026-12-07 원격 최신본 `de2c141`과 대조)
* 스키마 표기: "Distribution Statement A. Approved for public release: distribution is unlimited."
* `schema/primitives.json`: `UCI_PRIMITIVE` 주석 추출 캐시. 없으면 자동 재생성
* XSD 재반입(예: ASK 새 릴리스): [Open Arsenal A-GRA 저장소](https://gitlab.com/open-arsenal/a-gra/standard)(GitLab)에서 다운로드 또는 로컬 checkout에서 복사. 두 방식 모두 같은 include 보정 적용
  ```
  uv run python tools/prepare_schema.py --download [--ref main]          # 브랜치, 태그 또는 커밋
  uv run python tools/prepare_schema.py --src <checkout>/Schema
  ```
  * 옵션 없이 실행: `../OpenArsenalGit/A-GRA_standard/Schema`가 있으면 그 경로 사용, 없으면 포함된 스키마 유지 + 위 명령 안내
