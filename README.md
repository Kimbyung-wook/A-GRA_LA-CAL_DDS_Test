# agra_lacal: A-GRA 메시지를 OMS LA-CAL로 주고받는 Python 서버

> English: [README_en.md](README_en.md)

## 이 저장소는 무엇인가
* **A-GRA 6.0a**(항공 임무 소프트웨어끼리 주고받는 메시지 형식을 정한 공개 표준)의 메시지를 프로그램끼리 실제로 주고받는 Python 프로그램입니다.
* 연결 방식은 **OMS LA-CAL**(Language-Agnostic CAL, OMSC-SPC-013 RevB)입니다. 프로그래밍 언어와 상관없이 WebSocket과 OMS JSON으로 메시지 통로(CAL Server)에 붙는 규격입니다.
* CAL Server끼리는 **Cyclone DDS**로 연결합니다. DDS는 OMG 표준 미들웨어이고, Cyclone DDS는 이 표준을 따르는 오픈소스 구현(Eclipse 재단)입니다. 데모 노드 두 개가 MS 인터페이스의 DMS 최소 메시지 세트(MMS)를 주고받습니다.

```mermaid
flowchart LR
    A["node_a<br/>MA · ma_core"] <-->|"WebSocket owp<br/>OMS JSON"| SA["CAL Server A<br/>LA-CAL"]
    SA <-->|"Cyclone DDS<br/>CalEnvelope"| SB["CAL Server B<br/>LA-CAL"]
    SB <-->|"WebSocket owp<br/>OMS JSON"| B["node_b<br/>DMS 모사 · ms_dms"]
```

## CAL이란?
- **OMS**(Open Mission Systems): 정부 소유의 개방형 임무 시스템 아키텍처 표준
- **CAL**(Critical Abstraction Layer): OMS 프로그램끼리 메시지를 발행·구독하는 표준 API
- **A-GRA와의 관계:** 기체 안 소프트웨어 사이에 CAL 사용을 요구([A-GRA ICD](https://gitlab.com/open-arsenal/a-gra/standard/-/blob/main/Documentation/ASK_6.0a_ICD.pdf) §3.3, §11)

| 용어 | 뜻 |
|---|---|
| CAL Client | 메시지를 발행·구독하는 응용(OMS 서비스 등) |
| CAL Server | CAL 구현. Client Topic을 CAL Topic에 대응시켜 ASB로 전달 |
| ASB | Abstract Service Bus. 플랫폼의 메시지 통로(미들웨어는 표준이 정하지 않음) |
| CAL API | 응용과 플랫폼의 경계 |

![OMS CAL 구조](docs/images/oms_cal.svg)

*OMSC-SPC-013 RevB 그림 4.0-1, 4.7-1을 다시 그림. 왼쪽 열은 응용, 오른쪽 열은 플랫폼(CAL Server, ASB), 둘 사이 화살표가 CAL API.*

| CAL 계열 | 연결 방식 | 규격 |
|---|---|---|
| Language-Specific | C++·Java 라이브러리를 응용에 연결 | [OMSC-SPC-001](https://gitlab.com/open-arsenal/oms/standard/-/blob/main/docs_official/04_OMSC-SPC-001_RevL_CAL_Specification_DandD_v2_5.docx) |
| Language-Agnostic (LA-CAL) | WebSocket + OMS JSON으로 CAL Server에 연결. **이 프로젝트가 구현** | [OMSC-SPC-013](https://gitlab.com/open-arsenal/oms/standard/-/blob/main/docs_official/20_OMSC-SPC-013_RevB_LanguageAgnostic_CAL_Specification_DandD_v2_5.docx) |

- 계열 구분: [OMSC-STD-001](https://gitlab.com/open-arsenal/oms/standard/-/blob/main/docs_official/02_OMSC-STD-001_RevM_OMS_Standard_DandD_v2_5.docx) §6.5
- LA-CAL을 고른 이유: [규격과 전송 형태](docs/protocol.md#la-cal을-선택한-이유)

## 이 프로젝트에서 LA-CAL의 역할
`server/`가 CAL Server와 ASB를 맡고, 시연 노드와 시험 도구가 CAL Client로 붙습니다.

![agra_lacal 시험 구조](docs/images/lacal_test_structure.svg)

| 표준의 역할 | 이 프로젝트 |
|---|---|
| CAL Client | `nodes/node_a.py`(MA), `nodes/node_b.py`(DMS 모사), `nodes/node_dms.py`(실제 무선 구간), 시험 도구 |
| CAL Server | `server/`: OWP 처리, OMS JSON ⇄ XML 변환, A-GRA XSD 검증, 라우팅 |
| ASB | Cyclone DDS(`server/backend_dds.py`): 서버 사이를 `lacal::CalEnvelope`로 연결 |

| 시험 구성 | 내용 | 문서 |
|---|---|---|
| 서버 1대 | 로컬 라우팅. la-cal-harness가 밖에서 접속해 CERT 14개 확인 | [적합성 확인서](docs/compliance.md) |
| 서버 2대 | Cyclone DDS로 연결 | [실행과 모니터링](docs/running.md) |
| pytest | 서버를 시험 안에서 띄워 확인 | [적합성 확인서](docs/compliance.md) |
| 무선 구간 | `node_dms`가 메시지를 EXI로 줄여 DDS 무선 구간으로 전송 | [DMS 무선 구간](docs/dms_gateway.md) |

## 지금 상태
| 구분 | 상태 | 자세히 |
|---|---|---|
| LA-CAL CAL Server/Client | 완료. CERT LACAL-000001~014 모두 충족, Open Arsenal 공식 시험 도구 72개 통과 | [적합성 확인서](docs/compliance.md) |
| 서버 간 DDS 연결 | 동작. 서버 2대 시연과 자동 시험으로 확인 | [규격과 전송 형태](docs/protocol.md) |
| 실시간 모니터, pub/sub 그래프 | 동작 | [실행과 모니터링](docs/running.md) |
| DMS 무선 구간(게이트웨이, IDL, EXI) | 시험 단계 | [DMS 무선 구간](docs/dms_gateway.md) |
| HLA 연동, 서버 간 연동 설계 | **보류**(2026-11-08/09 결정) | [길잡이 7장](docs/guide.md#7-남은-과제) |
| EXI 상호운용 | exip(C), EXIficient(Java), rexi(Rust)가 860종 9방향 통과, 바이트까지 같음(`DTR` 끈 상태) | [EXI 구현 조사와 선정](docs/exi_survey.md) |
| 미확인 | 원본 IDL과의 상호운용, DDS-Security, 여러 PC 사이 시험 | [길잡이 7장](docs/guide.md#7-남은-과제) |

## 5분 만에 실행하기
- **준비:** [uv](https://docs.astral.sh/uv/)만 있으면 됩니다. Python 3.12.10은 uv가 자동으로 받습니다.
```
uv sync                                      # .venv 생성 (uv.lock 고정 버전)
uv run pytest                                # 자동 시험 155개
uv run python tools/run_demo.py              # 서버 1대 시연
uv run python tools/run_demo.py --dds        # DDS로 연결된 서버 2대 시연
uv run python tools/run_demo.py --dds --live # 계속 실행하며 실시간 모니터 열기 (Ctrl+C로 종료)
```
- **정상 확인:** 서버 1대 시연 끝에 `commands accepted: 6/6`
- **uv나 인터넷이 없는 PC:** [설치와 이관](docs/setup.md)

## 어디서부터 읽을까
| 하고 싶은 일 | 문서 |
|---|---|
| 구조, 결정 근거, 코드 읽는 순서를 알고 싶다<br>→ 구조·결정 근거·메시지 흐름·코드 읽는 순서·자주 하는 작업·겪은 문제 | [길잡이](docs/guide.md) |
| 설치하거나 다른 PC로 옮기고, 스키마를 갱신하고 싶다<br>→ uv 환경 구성, 스크립트로 다른 PC(오프라인 포함) 이관, XSD 재반입 | [설치와 이관](docs/setup.md) |
| 서버만 가져다 내 노드(서비스)를 붙이고 싶다<br>→ 서비스 등록, 메시지 틀 생성, Python·다른 언어 노드 예제, 오류별 대처 | [노드 만들기](docs/node_guide.md) |
| 서버와 노드를 직접 띄우고 메시지 흐름을 보고 싶다<br>→ 시연·수동 실행 명령, 서버 포트, 실시간 모니터·그래프·CLI 도구 | [실행과 모니터링](docs/running.md) |
| 구간별 전송 형식과 규격 해석을 알고 싶다<br>→ LA-CAL 선택 근거, 구간별 전송 형식, 규격 해석과 알려진 제약 | [규격과 전송 형태](docs/protocol.md) |
| 사양서를 지키는지 증빙이 필요하다<br>→ CERT 14개 충족 근거, 공식 시험 도구 72개 통과 기록, 재현 절차 | [적합성 확인서](docs/compliance.md) |
| 기체 사이 무선 구간(EXI, IDL)을 쓰고 싶다<br>→ 게이트웨이·IDL·EXI 코덱 구조, exip 결함·패치, 상호운용 결과와 점검법 | [DMS 무선 구간](docs/dms_gateway.md) |
| EXI 구현을 왜 이렇게 골랐는지 알고 싶다<br>→ EXI 구현 13종 조사, exip 선정 이유, 3개 구현 상호 검증·W3C 시험 결과 | [EXI 구현 조사와 선정](docs/exi_survey.md) |
| 관리 API를 쓰고 싶다<br>→ 그래프 API는 서비스·토픽 연결 그래프, 트레이스 API는 메시지별 타이밍 | [그래프 API](docs/graph_api.md), [트레이스 API](docs/trace_api.md) |

## 저장소 구성 (요약)
| 폴더 | 내용 |
|---|---|
| `server/` | CAL Server: OWP 처리, OMS JSON ⇄ XML 변환과 XSD 검증, 라우팅, DDS 백엔드, 관리 API |
| `client/` | asyncio CAL Client. 이 폴더만 복사해 다른 저장소에서 사용 가능(`websockets`만 필요) |
| `examples/` | 노드 예제(`hello_node.py`, [노드 만들기](docs/node_guide.md)) |
| `nodes/` | 시연 노드(`node_a`, `node_b`, `node_dms`) |
| `dms/`, `idl/`, `native/` | DMS 무선 구간 게이트웨이, IDL, EXI 코덱 |
| `config/` | 서버 설정(Network Configuration), 공식 시험 도구 설정 |
| `schema/` | A-GRA 6.0a XSD 사본 |
| `tools/`, `scripts/` | 명령줄 도구, 설치·시험 스크립트 |
| `tests/` | 자동 시험 |
| `docs/` | 세부 문서와 적합성 증빙 |

파일별 역할은 [길잡이의 저장소 구성](docs/guide.md#저장소-구성)에 있습니다.
