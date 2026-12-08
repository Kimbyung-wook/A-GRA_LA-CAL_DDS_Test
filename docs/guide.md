# agra_lacal 길잡이

> English: [guide_en.md](guide_en.md)

- **내용:** 구조와 결정 근거, 메시지 흐름, 코드 읽는 순서, 자주 하는 작업
- **다른 문서:** 설치 [setup.md](setup.md), 실행 [running.md](running.md), 전송 형식 [protocol.md](protocol.md)

## 1. 요약
- **목표:** A-GRA 6.0a XSD 정의 메시지를 Python 노드 두 개가 주고받는지 확인
- **방식:** **OMS LA-CAL**(WebSocket + OMS JSON) 직접 구현
  - A-GRA가 온보드 구간에 요구하는 OMS CAL 중 Python용 공식 경로
- **연결:** 노드 ⇄ CAL Server는 WebSocket, CAL Server ⇄ CAL Server는 **Cyclone DDS**
- **시나리오:** MS 인터페이스의 DMS **MMS(Minimum Message Set)**
- **도구:** rqt_graph 같은 pub/sub 그래프, 실시간 타이밍 모니터

## 2. 지금까지의 결정 (왜 이렇게 되어 있나)
| 결정 | 근거 |
|---|---|
| XSD→IDL→Python 생성 대신 **LA-CAL** | A-GRA ICD §3.3·§11(MA-L2-001~003)이 OMS CAL 요구. OMS(OMSC-STD-001 §6.5.2)상 언어 비종속 CAL은 공식 선택지 |
| DDS 구현체 **Cyclone DDS** | Python 바인딩(`cyclonedds`) pip 설치, Windows 휠 제공. 오픈소스(Eclipse) |
| 메시지별 IDL 대신 **범용 Envelope**(`lacal::CalEnvelope`) | CAL 규격상 ASB 포맷 자유. 메시지 추가 시 재생성 불필요(MA-L2-002). L1 `MA_DataPayloadWrapper`와 같은 구조 |
| 페이로드는 **OMS JSON 텍스트**, EXI는 나중에 | 사용자 선택("XML 먼저, EXI는 이후"). `encoding` 필드(1=JSON, 2=XML, 3=EXI)로 확장 여지 |
| QoS는 **UCI primitive** 기준 | MS L1 Volume §1.2.5: Command/ActionRequest/DataRequest/DataRecord → RELIABLE(`cal/r/…`), Data/Status → BEST_EFFORT(`cal/b/…`) |
| 그래프는 **CAL Server가 기준 정보** | OWP에 조회 명령 없음, DDS discovery는 서버 단위까지만 보임. ROS 2 `ros_discovery_info`와 같은 방식으로 `lacal/graph` 토픽에 실음 |
| 정밀 시계(`server/clock.py`) | Windows Python 3.12 `time.time()`은 0.5~1 ms 단위로만 증가 → 1 ms 이하 메시지 순서 뒤바뀜 |
| 패키지 관리 **uv**, Python **3.12.10** 고정 | 시스템·다른 프로젝트와 패키지 충돌 방지, 다른 PC 이관 재현성 |

## 3. 메시지 한 건이 지나가는 길
- 예: `node_a`가 `MA_TxDataPayloadCommand` 송신 → `node_b` 수신(서버 2개, DDS 연결)

```
node_a ─(1)─► CAL Server A ─(2)(3)─► DDS ─(4)─► CAL Server B ─(5)─► node_b
```

1. **클라이언트 → 서버**: `client/lacal_client.py`가 `PUB ms.dms {"MA_TxDataPayloadCommand": {...}}` 텍스트 프레임 송신
2. **파싱·검증** (트레이스 `pub`)
   - `server/owp_codec.py`: 명령 분리
   - `server/session.py`: 상태(`READY`)·토픽 허용 여부 확인
   - `server/omsjson.py`: OMS JSON → XML 변환 후 XSD 검증, 실패 시 `-ERR Invalid-Message`
3. **라우팅**: `server/router.py`가 같은 서버 구독자에 전달(`deliver`), DDS 백엔드로도 송출(`dds_out`)
4. **DDS**: `server/backend_dds.py`가 `CalEnvelope`(CDR 바이너리)를 `cal/r/ms.dms`에 기록
   - 상대 서버는 WaitSet 스레드로 수신(`dds_in`)
   - 자기 `server_id`가 찍힌 샘플 무시(루프 방지)
5. **서버 → 클라이언트**: 서버 B의 router가 구독 키 (메시지명, 토픽)로 찾아 `MSG <subId> {...}` 송신(`deliver`)

- 괄호 안 이름: 트레이스 이벤트 종류, `/monitor`에 이 순서로 표시

## 4. 읽는 순서
1. [README.md](../README.md): 전체 그림·현재 상태, [protocol.md](protocol.md): 전송 형태 표
2. `config/server_a_dds.yaml`: 서비스(UUID), 허용 토픽, 백엔드 설정 형태
3. `nodes/node_a.py`, `nodes/node_b.py`: 시나리오
   - 설정 명령 → Status → 페이로드 송신 → Status
   - 1 Hz 구독 상태, RxDataPayload 반사
4. `client/lacal_client.py` → `server/session.py` → `server/router.py`: 3장 흐름 그대로
5. `server/omsjson.py`: OMS JSON ⇄ XML 규칙(배열, `$type`, UUID, 특수 실수, 멤버 순서 재정렬)
6. [graph_api.md](graph_api.md), [trace_api.md](trace_api.md): 관리 API 계약
7. `tests/test_session_certs.py`: LA-CAL CERT LACAL-000001~014 확인 방식
   - 공식 시험 도구 결과·추적표: [compliance.md](compliance.md)

### 저장소 구성
| 경로 | 역할 |
|---|---|
| `server/omsjson.py` | OMS JSON ⇄ XML 코덱, XSD 검증. 스키마 전역 요소 860개 전체로 검증 완료 |
| `server/owp_codec.py`, `session.py` | OWP 파싱, 연결별 상태 머신(`AWAIT_INIT → READY → CLOSED`) |
| `server/router.py` | 메시지 분배(fan-out), Subscription Group(그룹+토픽당 한 멤버에게만 전달), 탭 |
| `server/graph.py`, `app.py` | pub/sub 그래프, 관리 API. JSON 형식은 [graph_api.md](graph_api.md) |
| `server/backend_dds.py` | Cyclone DDS 백엔드. `lacal/graph` 토픽(TRANSIENT_LOCAL, 서버별 key)으로 그래프 동기화 |
| `server/config.py`, `config/*.yaml` | Network Configuration: 서비스, UUID, 허용 토픽, 토픽별 메시지, 백엔드 |
| `config/la_cal_harness.yaml` | 공식 LA-CAL 시험 도구 설정([compliance.md](compliance.md)) |
| `client/lacal_client.py` | asyncio 기반 CAL Client |
| `client/owp.py`, `client/messages.py` | 서버 프레임 해석, A-GRA 메시지 공통 머리(`uci_message`). `client/`는 `websockets` 외 의존 없음 |
| `examples/hello_node.py` | 최소 노드 예제([노드 만들기](node_guide.md)) |
| `tools/json_skeleton.py` | 임의 메시지의 최소 유효 OMS JSON 생성기(`--check`로 검증) |
| `server/trace.py`, `server/monitor.html` | 트레이스 이벤트(`/trace`, `/trace/events`), 실시간 모니터 페이지(`/monitor`) |
| `tools/lacal_cli.py` | `graph`, `service list`, `topic list/info/hz/echo`, `events`, `trace`, `pub` |
| `tests/test_session_certs.py` | CERT LACAL-000001~014 동작마다 테스트 하나 |
| `docs/compliance.md`, `docs/compliance/` | LA-CAL 적합성 확인서(CERT 추적표), 공식 시험 도구 결과 증빙 |
| `idl/`, `dms/`, `tools/gen_idl.py` | DMS 무선 구간용 `MA_DataPayloadWrapper` IDL, Cyclone Python 바인딩 |
| `dms/exi.py`, `native/exi/`, `tools/build_exi.py` | exip 기반 Schema-informed EXI 코덱(시험 단계) |
| `dms/gateway.py`, `nodes/node_dms.py` | LA-CAL ⇄ DDS 무선 구간 DMS 게이트웨이(시험 단계) |
| `dms/exi_worker.py` | 무선 수신 EXI를 메모리 상한 있는 별도 프로세스에서 디코딩 |
| `dms/exi_rcs.py` | XSD 패턴에서 EXI 제한 문자 집합 계산(exip 패치가 사용) |
| `tools/exi_interop.py`, `tools/exificient/`, `tools/rexi_bridge/` | exip·EXIficient·rexi 상호운용 시험, 문자 집합 기준값 추출([exi_survey.md](exi_survey.md)) |
| `docs/images/*.svg` | README·문서의 구조 그림(archify로 작성, 원본 후보는 git 제외 `.archify/`). `lacal_test_structure.svg`는 내보낸 뒤 `tools/svg_legend_box.py`로 범례를 우상단 상자로 이동 |
| `scripts/*.ps1` | 설치, 시험, 오프라인 패키지 준비([setup.md](setup.md)) |

- 시퀀스 다이어그램: [sequence_dms.png](sequence_dms.png)
  - 원본 [sequence_dms.drawio](sequence_dms.drawio), `tools/gen_sequence_drawio.py`로 생성

## 5. 자주 하는 작업
### 다른 메시지를 시나리오에 넣기
1. 최소 유효 JSON 틀 생성: `uv run python tools/json_skeleton.py <메시지명> --check`
2. 노드에서 `client.subscribe("<메시지명>", "<토픽>", 콜백)` / `client.publish("<토픽>", {"<메시지명>": {...}})`
3. 토픽 확인
   - `allowed_topics`(예: `ms.*`, `ma.*`, `test.*`)에 맞는지
   - `topic_messages`에 묶인 토픽이면 메시지가 목록에 있는지
4. 그래프 "선언 vs 실제" 비교용: `config/*.yaml`의 `declared.pub/sub`에 `메시지명@토픽` 추가
5. QoS 설정 불필요: XSD 주석 `UCI_PRIMITIVE`로 자동 결정(`server/primitives.py`)

### 새 노드(서비스) 추가
1. `config/*.yaml`의 `services:`에 `service_id`와 UUID 추가
2. 노드에서 `LaCalClient(url, service_id=...)`로 접속
3. 설정에 없는 service_id는 INIT에서 `Unsupported-Service`로 거부(`accept_unknown_services: false`)
- 전체 절차·예제·오류별 대처: [노드 만들기](node_guide.md)

### 동작 확인
| 용도 | 방법 |
|---|---|
| 손으로 OWP 입력 | `websocat --protocol owp ws://127.0.0.1:8765` 후 `INIT {...}`, `SUB`, `PUB` |
| 그래프 | `uv run python tools/lacal_cli.py graph [--dot]`, 웹 `http://127.0.0.1:8766/graph` |
| 타이밍 | `http://127.0.0.1:8766/monitor?admin=http://127.0.0.1:8766,http://127.0.0.1:8776` |
| 메시지 내용 보기 | `uv run python tools/lacal_cli.py topic echo --topic ms.dms` |

### 스키마 갱신 / 다른 PC 이관
- 절차: [setup.md](setup.md)의 "스키마", "다른 PC로 이관" 절
- 이관: `scripts/setup.ps1` → `scripts/test.ps1`
- 인터넷 없는 PC: `scripts/download_wheels.ps1`로 받은 `wheels\`를 함께 옮김

## 6. 겪었던 문제와 교훈
| 증상 | 원인 → 해결 |
|---|---|
| DDS 송신 중 서버 멈춤 | Python listener 콜백과 `write()`가 GIL·Cyclone 락으로 교착 → listener 대신 **WaitSet 스레드** |
| Windows에서 서버가 갑자기 접속 거부(WinError 64) | Proactor 루프가 accept 실패 한 번에 수신 소켓을 닫음 → **Selector 루프** 사용(`server/__main__.py`) |
| 서버가 사라져도 그래프에 남음 | dispose 샘플(InvalidSample)에 key 없음 → instance handle ↔ server_id 매핑 별도 보관 |
| `key("server_id")` 오류, IdlStruct 정의 실패 | cyclonedds는 key를 필드 선언 뒤에 둬야 함, `from __future__ import annotations` 사용 불가 |
| 1 ms 이하 메시지 순서가 모니터에서 뒤바뀜 | 거친 `time.time()`(동일 타임스탬프 27%) + `dds_out`을 `write()` 뒤에 기록 → 정밀 시계, `write()` 전에 기록, 같은 시각은 인과 순서(pub < dds_out < dds_in < deliver)로 정렬 |
| 모니터가 백로그에서 멈춤 | 이벤트마다 전체 다시 그림(O(n²)) → 애니메이션 프레임 단위 일괄 렌더 |
| 내려받은 XSD가 기존과 diff | 줄바꿈(CRLF/LF) 차이 → 텍스트로 읽고 다시 써서 정규화 |
| 공식 시험 도구에서 형식 위반에 `Internal-Error` 응답 | 제어 문자가 든 값을 lxml이 거부(`ValueError`) → `InvalidMessage`로 바꿔 `Invalid-Message` 응답(LACAL-000006) |
| 자동 시험 4번 중 1번 `exip error 6` 실패, 시험 중 PC 느려짐 | exip가 깨진 입력의 길이를 그대로 할당하고 누수 → 남은 입력 크기로 길이 제한. exip 특성·증상별 점검은 [dms_gateway.md](dms_gateway.md#exip의-특성과-한계-문제가-생기면-먼저-볼-곳) |
| 관리 WebSocket이 종료를 막음 | 큐 대기와 `wait_closed`를 경쟁 → 연결 끊기면 즉시 빠져나옴 |

- **주의:** 서버가 서로 다른 호스트면 타임스탬프 비교에 시계 동기화(PTP 등) 필요
  - 같은 PC에서는 그대로 비교 가능

## 7. 남은 과제
- 서버 간 `CalEnvelope`의 EXI 페이로드(`encoding` 3)
- DTR(특히 ICD 고유 DateTimeTable)을 켠 상태로 다른 EXI 구현과 상호운용 확인
  - EXIficient와는 `DTR` 끈 상태로 860종 통과([dms_gateway.md](dms_gateway.md#다른-exi-구현과의-상호운용-시험-toolsexi_interoppy))
- 원본 IDL과 상호운용 확인(원본 미확보)
- DDS-Security(mTLS): 보안 플러그인 포함 Cyclone DDS 빌드 필요
- 서버 간 Subscription Group 조정(현재는 서버마다 한 번씩 전달)
- rqt_graph 스타일 그래프 웹 UI(데이터 계약은 [graph_api.md](graph_api.md)로 고정)
- MMS 전체 목록 확장(SysML 모델이 저장소에 없어 ICD 시퀀스 표에서 골라 추가)
- 성능이 필요하면 Rust/C++ 재구현 검토

**보류** (사용자 결정, 2026-11-08/09, 당장 할 일 아님)
- HLA/RTI 연동
- 서버 간 연동 설계
