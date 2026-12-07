# agra_lacal: OMS-LACAL 로 A-GRA 메시지 송/수신하기

> English: [README_en.md](README_en.md)

처음이라면 [docs/guide.md](docs/guide.md)(길잡이: 결정 근거, 메시지 흐름, 읽는 순서, 자주 하는 작업)부터 보세요.

이 프로젝트는 OMS Language-Agnostic CAL(OMSC-SPC-013 RevB, OWP 1.0)을 구현한 Python CAL Server와 CAL Client입니다.
A-GRA 6.0a 메시지 세트(`A-GRA_MessageDefinitions_v6_0_a.xsd`, 스키마 버전 `006.0.ASK`)를 전달하며,
데모 노드 두 개가 이를 통해 MS 인터페이스의 DMS Minimum Message Set(MMS)을 주고받습니다.

```
node_a (MA, "ma_core") ──WS "owp" + OMS JSON──► CAL Server A ══ Cyclone DDS (RTPS/CDR) ══ CAL Server B ◄──WS── node_b (DMS 모사, "ms_dms")
```

## LA-CAL을 선택한 이유
* A-GRA(ICD §3.3, §11)는 온보드 구간(MS, VI, MA L2)에 OMS CAL/ASB를 요구합니다. 다만 CAL 구현, 직렬화 방식, ASB는 정하지 않습니다.
* OMS(OMSC-STD-001 §6.5.2)는 CAL을 두 계열로 정의합니다. 그중 Language-Agnostic CAL이 Python 같은 언어를 쓰는 공식 경로입니다. 플랫폼 필수 요소는 아니며, C++/Java CAL을 대체하지도 않습니다.
* 버전 참고: A-GRA ICD는 OMS v2.3을 참조하지만, 여기서 사용한 LA-CAL 규격은 OMS v2.5 문서입니다.

## 빠른 시작
```
uv sync                                      # uv.lock에 고정된 버전으로 .venv(Python 3.12.10) 생성
uv run pytest                                # 테스트 121개 (서버 2개 DDS, EXI 왕복, DMS 게이트웨이 포함)
uv run python tools/run_demo.py              # 서버 1개, 로컬 라우팅
uv run python tools/run_demo.py --dds        # DDS로 연결된 서버 2개, 서버 간 병합 그래프 출력
uv run python tools/run_demo.py --dds --live # 계속 실행하면서 실시간 모니터 열기 (Ctrl+C로 종료)
```

### 실행 환경 (uv)
이 프로젝트는 [uv](https://docs.astral.sh/uv/)로 관리합니다. 패키지가 시스템 Python이나 다른 프로젝트의
환경에 섞이지 않습니다.
* `pyproject.toml`에 의존성(`dev` 그룹: pytest)을, `.python-version`에 Python 3.12.10을, `uv.lock`에 모든 패키지
  버전을 고정합니다. 세 파일은 함께 커밋합니다.
* `uv sync`는 프로젝트 안에 `.venv/`를 만들고, 필요하면 Python 3.12.10도 내려받습니다. `uv run <명령>`은 그 환경에서
  명령을 실행하며, lock이 바뀌었으면 먼저 동기화하므로 따로 활성화할 필요가 없습니다.
  (`python ...`을 직접 쓰려면 활성화합니다. Windows: `.venv\Scripts\activate`, 그 외: `source .venv/bin/activate`)
* 패키지 추가/업그레이드: `uv add <pkg>` / `uv add --dev <pkg>` / `uv lock --upgrade-package <pkg>`
* pip 사용자용 `requirements.txt`는 `uv.lock`에서 만든 파일입니다(`pip install -r requirements.txt`). 의존성을 바꾸면 다시 만듭니다: `uv export --format requirements-txt --no-hashes -o requirements.txt`
* 패키지로 설치하지 않습니다(`[tool.uv] package = false`). 스크립트는 저장소 루트에서 실행합니다.

### 다른 PC로 이관 (빌드 + 테스트)
`scripts/`의 PowerShell 스크립트로 환경 구성부터 검증까지 한 번에 합니다. Python은 **3.12.10**으로 고정되어 있습니다.
```
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1      # 빌드: .venv 생성 (uv가 있으면 uv.lock, 없으면 pip + requirements.txt) + EXI 코덱 빌드
powershell -ExecutionPolicy Bypass -File scripts\test.ps1       # 테스트: pytest 121개 + 데모 2종(로컬, DDS)
```
* EXI 코덱은 `third_party/exip-0.5.4`로 빌드하며, 폴더가 없으면 SourceForge에서 받습니다. 게이트웨이가 필요 없으면 `setup.ps1 -SkipExi`로 건너뜁니다. 이때 EXI·게이트웨이 시험은 skip됩니다.
* uv 없이 pip로만 구성하려면 `setup.ps1 -Pip`. Python 3.12.10을 py 런처나 PATH에서 찾고, 없으면 `-Python <python.exe 경로>`로 지정합니다.
* **인터넷이 없는 PC**: 인터넷이 되는 PC에서 `scripts\download_wheels.ps1`로 `wheels\`에 패키지와 `third_party\`에 exip를 받아 저장소와 함께 옮긴 뒤,
  대상 PC에서 `setup.ps1 -Pip -Wheelhouse wheels`를 실행합니다. Python 3.12.10 설치 파일은 따로 준비해야 합니다.
  리눅스용은 `download_wheels.ps1 -Platform manylinux2014_x86_64`로 받습니다.

### 실시간 모니터링
모든 라우팅 단계(PUB, MSG 전달, DDS 송/수신, 오류, 연결/구독)가 타임스탬프가 붙은 트레이스 이벤트로 기록됩니다.
* **웹:** `http://127.0.0.1:8766/monitor`에서 시퀀스 형태 타임라인, 메시지별 빈도·간격·지터, 명령→응답 RTT를
  볼 수 있습니다. `?admin=http://127.0.0.1:8766,http://127.0.0.1:8776`을 붙이면 두 서버를 합쳐 봅니다.
* **터미널:** `uv run python tools/lacal_cli.py --admin http://127.0.0.1:8766 trace`
* 이벤트 형식은 `docs/trace_api.md`에 정리했습니다.
### 공식 LA-CAL 시험 도구
Open Arsenal의 [la-cal-harness](https://gitlab.com/open-arsenal/ams-gra/hello-world-sk/test/la-cal-harness)로
CERT LACAL-000001~014를 외부에서 확인할 수 있습니다(현재 `exhaustive` 단계 72개 모두 통과).
```
git clone https://gitlab.com/open-arsenal/ams-gra/hello-world-sk/test/la-cal-harness.git   # git 제외 폴더
cd la-cal-harness; uv venv --python 3.12.10 .venv; uv pip install --python .venv\Scripts\python.exe -r requirements.txt -e .
# 다른 터미널에서: uv run python -m server --config config/server_a.yaml
$env:LACAL_CONFIG="../config/la_cal_harness.yaml"; $env:LACAL_TARGET_URL="ws://127.0.0.1:8765"
.venv\Scripts\python.exe -m pytest tests/cert --validation-tier exhaustive -p no:cacheprovider
```
시험 도구는 hexBinary 칸에 16진수가 아닌 글자를 넣으므로, `config/la_cal_harness.yaml`은 이진값 칸이 없는 메시지를 씁니다.
### 스키마
`schema/`에 A-GRA 6.0a XSD가 이미 들어 있으므로 clone 후 별도 준비 단계가 필요 없습니다.
* `A-GRA_MessageDefinitions_v6_0_a.xsd`는 **보정된 사본**입니다. 원본은 `A-GRA_SecurityMarkings_v6_0.xsd`를
  include하지만, ASK에 실제로 들어 있는 파일명은 `A-GRA_SecurityMarkings_v6_0_a.xsd`입니다.
  이 `schemaLocation` 한 곳만 고쳤고 나머지 내용은 원본과 같습니다.
* 스키마에는 "Distribution Statement A. Approved for public release: distribution is unlimited." 표기가 있습니다.
* `schema/primitives.json`은 `UCI_PRIMITIVE` 주석을 추출한 캐시입니다. 없으면 자동으로 다시 만듭니다.
* XSD를 다시 가져오려면(예: ASK 새 릴리스) [Open Arsenal A-GRA 저장소](https://gitlab.com/open-arsenal/a-gra/standard)(GitLab)에서
  내려받거나 로컬 checkout에서 복사합니다. 두 방식 모두 같은 include 보정을 적용합니다.
  ```
  uv run python tools/prepare_schema.py --download [--ref main]          # 브랜치, 태그 또는 커밋
  uv run python tools/prepare_schema.py --src <checkout>/Schema
  ```
  옵션 없이 실행하면 `../OpenArsenalGit/A-GRA_standard/Schema`가 있을 때 그 경로를 씁니다. 없으면 포함된
  스키마를 그대로 두고 위 명령을 안내합니다.

### DMS 무선 구간: 게이트웨이, IDL, EXI (시험 단계)
ICD §8.2.5(DMS ⇄ DMS)에 맞춘 구현입니다. `nodes/node_b.py`(모의 DMS) 대신 `nodes/node_dms.py`를 실행하면 MA의 명령이 실제 DDS 구간으로 나갑니다.
```
uv run python nodes/node_dms.py --domain 0 [--system-id <UUID>] [--peer <주소>]... [--transport udp|tcp]
```
* `dms/gateway.py`: CAL 쪽에서 `MA_TxDataPayloadCommand`, `MA_MessagingSubscriptionSettingCommand`를 처리하고 `MA_RxDataPayload`, 명령 상태, 1 Hz `MA_MessagingSubscriptionStatus`를 발행합니다.
  무선 쪽은 메시지 이름 토픽과 `id_<SystemID>` 토픽(RELIABLE)에 `MA_DataPayloadWrapper`(CDR, EXI 페이로드)를 쓰고, Participant·Writer·Reader의 UserData에 SystemID를 넣습니다.
  수신 시 토픽 경로와 SpecificDestination 경로의 중복을 제거하고, 만료·이름 불일치·XSD 위반 메시지는 버립니다.
* 게이트웨이 제약: DDS-Security(mTLS)는 사용 중인 cyclonedds 패키지에 보안 플러그인이 없어 미적용입니다. 구독 필터(UCI Query), `CommandState` UPDATE/CANCEL, `MA_DataDisseminationPlanMT`는 미구현이며 요청하면 REJECTED로 응답합니다. 메시지 이름 토픽 전송은 DDS 재전송까지만 확인하므로 `SUCCESS_NO_EXPECTED_ACK`로 보고합니다.
* `idl/MA_DataPayloadWrapper.idl`: OMG IDL 4.2 + XTypes 주석. ICD에는 이름과 `EncodedPayload`만 나오므로
  나머지 필드는 XSD의 `MA_TxDataPayloadCommandMT` → `MA_RxDataPayloadMT` 대응에서 정했습니다(파일 머리말 표).
  Python 바인딩 재생성: `uv run python tools/gen_idl.py` → `dms/generated/`
* `dms/exi.py` + `native/exi/agra_exi.c`: [exip](https://sourceforge.net/projects/exip/) 0.5.4(C) 기반
  Schema-informed EXI 코덱(64비트 DLL을 ctypes로 호출). ICD 표 8-31 설정 중 Schema-informed, Strict, 압축 없음, Cookie 생략,
  Options 포함, UUID·ScaledDecimal·DateTimeTable DTR을 적용했습니다. 문법은 `ExiCodec` 생성 시 한 번만 만듭니다(약 2초). 이후 왕복은 1건당 약 0.6 ms입니다.
  ```
  uv run python tools/build_exi.py --fetch      # exip를 third_party/에 받고(최초 1회) 빌드 + 스키마 EXI 생성
  ```
  컴파일러는 개발 의존성 `ziglang`의 `zig cc`를 씁니다(`--cc`로 변경 가능). `third_party/`, `native/exi/build/`는 git에 넣지 않습니다.
  exip 0.5.4의 버그 수정과 입력 범위 검사는 `tools/build_exi.py`의 `PATCHES`로 빌드 때 적용합니다.
* DTR은 ICD에 세부 정의가 없어 해석해 구현했습니다. UUID는 EXI String, ScaledDecimal은 지정 자릿수로 절삭한 EXI Float입니다.
  절삭은 값을 바꿉니다(XSD 860종 왕복 중 26종에서 위도·경도·방위각만 차이). `ExiCodec(dtr=False)`로 끌 수 있지만 표 8-31과 달라집니다.
  헤더에 datatypeRepresentationMap을 넣지 않으므로 양단이 같은 설정을 쓴다고 전제합니다. Dictionary pre-population은 ICD에 형식이 없어 미구현입니다.
* 제약: 다른 EXI 구현 및 원본 IDL과의 상호운용은 확인하지 못했습니다(대조할 구현과 원본을 구하지 못함). EXI에는 무결성 검사가 없어 손상된 스트림도 복호될 수 있으므로
  복호 결과는 XSD로 검증해야 합니다. Strict가 아닌 스트림과 스키마에 없는 QName은 거부합니다.

수동 실행(터미널 3개):
```
uv run python -m server --config config/server_a.yaml
uv run python nodes/node_b.py
uv run python nodes/node_a.py --count 5 --linger 30
uv run python tools/lacal_cli.py graph            # node_a가 연결을 유지하는 동안 실행, Graphviz 출력은 --dot
```

## 구간별 전송 형태
| 구간 | 형식 |
|---|---|
| 클라이언트 ⇄ CAL Server | WebSocket 텍스트 프레임입니다. OWP 명령은 `INIT/PUB/SUB/UNSUB`와 `INFO/MSG/+OK/-ERR`이고, 메시지는 **OMS JSON**(규격 §6.1)입니다 |
| 서버 내부 | OMS JSON을 XML로 변환(content model 순서 정렬, `$type`→`xsi:type`, UUID→hexBinary)한 뒤 **XSD 검증**(lxml)을 합니다. 유효하지 않으면 `-ERR Invalid-Message`를 반환합니다 |
| CAL Server ⇄ CAL Server | DDS/RTPS 위에 **CDR 바이너리** 구조체 `lacal::CalEnvelope {message_name, cal_topic, src_system, src_service, server_id, encoding, sequence<octet> payload}`를 싣습니다. payload에는 정규화된 OMS JSON(encoding 1)이 들어갑니다. DDS 토픽은 `cal/r/<topic>`(RELIABLE)과 `cal/b/<topic>`(BEST_EFFORT)이며, MS L1 Volume §1.2.5.5에 따라 UCI primitive로 고릅니다. UserData QoS에는 SystemID UUID를 넣습니다 |
| `MA_TxDataPayloadCommand`/`MA_RxDataPayload`의 `EncodedPayload` | 내부 UCI 메시지의 UTF-8 XML을 hexBinary로 표현합니다(MS L1 Volume, L1 경계 규정) |

메시지별 IDL 대신 범용 봉투(Envelope) 하나를 쓴 이유는 다음과 같습니다.
- CAL 규격이 ASB 내부 포맷을 자유롭게 두고 있습니다.
- 메시지를 추가하거나 확장해도 코드를 다시 생성할 필요가 없습니다(MA-L2-002).
- A-GRA L1의 `MA_DataPayloadWrapper`와 같은 구조입니다.

## 구성
| 경로 | 역할 |
|---|---|
| `server/omsjson.py` | OMS JSON ⇄ XML 코덱과 XSD 검증. 스키마의 전역 요소 860개 전체로 검증을 마쳤습니다 |
| `server/owp_codec.py`, `session.py` | OWP 파싱과 연결별 상태 머신(`AWAIT_INIT → READY → CLOSED`) |
| `server/router.py` | 메시지 분배(fan-out), Subscription Group(그룹+토픽당 한 멤버에게만 전달), 탭 |
| `server/graph.py`, `app.py` | pub/sub 그래프와 관리 API. JSON 형식은 `docs/graph_api.md`에 정의했습니다 |
| `server/backend_dds.py` | Cyclone DDS 백엔드. `lacal/graph` 토픽(TRANSIENT_LOCAL, 서버별 key)으로 그래프를 동기화합니다 |
| `server/config.py`, `config/*.yaml` | Network Configuration: 서비스, UUID, 허용 토픽, 백엔드 |
| `client/lacal_client.py` | asyncio 기반 CAL Client |
| `tools/json_skeleton.py` | 임의 메시지의 최소 유효 OMS JSON 생성기(`--check`로 검증) |
| `server/trace.py`, `server/monitor.html` | 트레이스 이벤트(`/trace`, `/trace/events`)와 실시간 모니터 페이지(`/monitor`) |
| `tools/lacal_cli.py` | `graph`, `service list`, `topic list/info/hz/echo`, `events`, `trace`, `pub` |
| `tests/test_session_certs.py` | CERT LACAL-000001~014의 동작마다 테스트 하나씩 |
| `docs/compliance.md`, `docs/compliance/` | LA-CAL 적합성 확인서(CERT 추적표)와 공식 시험 도구 결과 증빙 |
| `idl/`, `dms/`, `tools/gen_idl.py` | DMS 무선 구간용 `MA_DataPayloadWrapper` IDL과 Cyclone Python 바인딩 |
| `dms/exi.py`, `native/exi/`, `tools/build_exi.py` | exip 기반 Schema-informed EXI 코덱(시험 단계) |
| `dms/gateway.py`, `nodes/node_dms.py` | LA-CAL ⇄ DDS 무선 구간 DMS 게이트웨이(시험 단계) |

## 규격 해석과 알려진 제약
* **필드 분리:** OWP는 공백과 탭으로 필드를 나누지만, JSON 안에도 공백이 들어갈 수 있습니다. 그래서 `INIT`, `PUB`, `MSG`의 마지막 필드는 "프레임의 나머지 전체"로 읽습니다.
* **INIT 실패:** 서버는 `-ERR`를 보낸 뒤 종료 코드 1008로 연결을 닫습니다("fail the connection").
* **토픽별 메시지:** `topic_messages`에 묶인 토픽은 목록에 없는 메시지의 PUB/SUB를 `-ERR Illegal-State`로 거부합니다
  (Network Configuration이 유효한 CAL Topic을 정함, LACAL-000008/009). 묶이지 않은 토픽(`test.*` 등)은 스키마의 모든 메시지를 받습니다.
* **XML에 쓸 수 없는 문자:** 제어 문자나 NUL이 든 값은 `-ERR Invalid-Message`로 거부합니다(LACAL-000006).
* **Subscription Group:** 서버 단위로 분배합니다. 멤버가 여러 서버에 흩어져 있으면 서버마다 한 번씩 전달됩니다(서버 간 조정은 향후 과제).
* **payload 인코딩:** 서버 간 `CalEnvelope`는 OMS JSON만 사용합니다(`encoding` 3 미구현). EXI는 DMS 게이트웨이의 무선 구간에서만 씁니다. DDS-Security(mTLS)는 아직 구현하지 않았습니다.
* **Decimal:** `xs:decimal` 값은 Python float로 변환합니다. A-GRA 스키마는 실제로 `double`/`int` 계열만 씁니다.
* **Windows:** 서버는 Selector 이벤트 루프를 씁니다. 기본 Proactor 루프는 accept가 한 번만 중단돼도(WinError 64) 수신 대기를 멈춥니다.
* **DDS 스레딩:** DDS reader는 listener 대신 WaitSet 스레드로 처리합니다. Python listener는 GIL과 Cyclone 내부 락 때문에 `DataWriter.write()`와 교착을 일으킵니다.
