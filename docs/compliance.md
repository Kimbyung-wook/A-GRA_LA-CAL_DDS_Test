# LA-CAL 적합성 확인서 (OMSC-SPC-013 RevB)

> English: [compliance_en.md](compliance_en.md)

이 문서는 agra_lacal의 CAL Server가 OMS Language Agnostic CAL 사양서의 인증 항목(CERT)을 지키는지 확인한 결과와 증빙을 정리합니다.
**자체 확인 결과이며 공식 인증 기관의 인증이 아닙니다.**

## 1. 대상과 결론

| 항목 | 내용 |
|---|---|
| 대상 | agra_lacal CAL Server (`server/`), 커밋 `4f77382` |
| 기준 사양 | OMSC-SPC-013 RevB *Language Agnostic CAL Specification* (OMS 2.5) |
| 지원 프로토콜 | WebSocket (RFC 6455) + OWP(OMS WebSocket Protocol) 하위 프로토콜 `owp`, 버전 `1.0` |
| 메시지 스키마 | A-GRA 6.0a `A-GRA_MessageDefinitions_v6_0_a.xsd`, 스키마 버전 `006.0.ASK` |
| 결론 | CERT LACAL-000001~014 **14개 모두 충족**. Open Arsenal 공식 시험 도구에서 72개 시험이 `standard`·`exhaustive` 두 단계 모두 통과했고, 자체 시험 121개도 모두 통과함 |

## 2. 확인 방법과 환경

| 항목 | 내용 |
|---|---|
| 확인 일시 | 2026-12-07 |
| 공식 시험 도구 | Open Arsenal [la-cal-harness](https://gitlab.com/open-arsenal/ams-gra/hello-world-sk/test/la-cal-harness) 커밋 `c28a612` (2026-11-10, Apache-2.0). 서버 밖에서 OWP로 접속해 동작만 보는 시험 |
| 시험 도구 설정 | [`config/la_cal_harness.yaml`](../config/la_cal_harness.yaml) |
| 서버 설정 | [`config/server_a.yaml`](../config/server_a.yaml) (서버 1대, 로컬 라우팅) |
| 자체 시험 | `uv run pytest` 121개. CERT별 시험은 [`tests/test_session_certs.py`](../tests/test_session_certs.py), 메시지 형식 시험은 [`tests/test_omsjson.py`](../tests/test_omsjson.py) |
| 실행 환경 | Windows 11, Python 3.12.10, websockets 17.1, lxml 6.1.3. 시험 도구와 서버는 같은 PC에서 실행 |

시험 도구의 검증 단계별로 생성한 메시지 변형 수는 `standard` 48개, `exhaustive` 395개이며 모두 기대한 응답을 받았습니다.

## 3. CERT 추적표

사양서 위치는 사양서의 절 제목입니다. 공식 시험 수는 시험 도구 코드에서 해당 CERT 표시가 붙은 시험 함수 수입니다(한 함수가 여러 CERT를 확인하는 경우 포함).

| CERT | 요구 사항 (요약) | 사양서 위치 | 구현 위치 | 자체 시험 | 공식 시험 | 결과 |
|---|---|---|---|---|---|---|
| LACAL-000001 | Protocols 표의 프로토콜을 하나 이상 구현 | Protocols (Table 5.0-1) | `server/app.py` WebSocket 서버 | 모든 연결 시험(`tests/helpers.py` `Raw.open`) | 1 | 충족([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/helpers.py#L40)) |
| LACAL-000002 | WebSocket 서버 측 요구 사항(RFC 6455) 구현 | WebSocket Protocol | `server/app.py` (websockets 라이브러리) | 모든 연결 시험 | 3 | 충족([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/helpers.py#L40)) |
| LACAL-000003 | 서버 핸드셰이크에 `Sec-WebSocket-Protocol`을 Subprotocols 표의 값으로 설정 | WebSocket Protocol | `server/app.py` `OWP_SUBPROTOCOL = "owp"` | `test_lacal_000003_subprotocol_selected` | 1 | 충족([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L25)) |
| LACAL-000004 | 하위 프로토콜 헤더가 없거나 맞지 않으면 HTTP 400 | WebSocket Protocol | `server/app.py` (`subprotocols=[owp]`) | `test_lacal_000004_missing_or_unknown_subprotocol_is_400` (2건) | 2 | 충족([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L32)) |
| LACAL-000005 | Subprotocols 표의 하위 프로토콜을 하나 이상 구현 | WebSocket Protocol | OWP `1.0` | 모든 연결 시험 | 1 | 충족([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/helpers.py#L40)) |
| LACAL-000006 | OWP 명령의 CAL 메시지가 OWP CAL Message Formats 표의 형식을 따르도록 강제 | OMS WebSocket Protocol (Table 5.1-2) | `server/owp_codec.py`, `server/omsjson.py` (OMS JSON ⇄ XML, XSD 검증, XML에 쓸 수 없는 문자 거부) | `test_omsjson.py` 구조·스키마 오류 시험, `test_lacal_000008_009_010_014_errors`의 `Invalid-Message` 사례 | 7 | 충족([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_omsjson.py#L72)) |
| LACAL-000007 | INIT 명령 구현 | The INIT Operation | `server/session.py` `Session._init` | `test_lacal_000007_*` (9건) | 9 | 충족([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L39)) |
| LACAL-000008 | PUB 명령 구현 | The PUB Operation | `Session._pub`, 주제별 메시지 묶음 `ServerConfig.message_allowed` | `test_lacal_000008_*` (4종) | 5 | 충족([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L97)) |
| LACAL-000009 | SUB 명령 구현 | The SUB Operation | `Session._sub`, `server/router.py` | `test_lacal_000008_009_*`, `test_lacal_000009_duplicate_subscription_id`, `test_subscription_group_delivers_once` | 9 | 충족([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L169)) |
| LACAL-000010 | UNSUB 명령 구현 | The UNSUB Operation | `Session._unsub` | `test_lacal_000010_unsub_stops_delivery` | 5 | 충족([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L188)) |
| LACAL-000011 | INFO 명령 구현 | The INFO Operation | `Session._init` (`owp_codec.fmt_info`) | `test_lacal_000007_011_init_and_info` | 5 | 충족([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L39)) |
| LACAL-000012 | MSG 명령 구현 | The MSG Operation | `Session.deliver`, `owp_codec.fmt_msg` | `test_lacal_000008_009_012_pub_sub_msg` | 4 | 충족([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L97)) |
| LACAL-000013 | +OK 명령 구현 | The +OK Operation | `Session.handle` (verbose 연결에서만 전송) | `test_lacal_000007_non_verbose_has_no_ok` 외 다수 | 8 | 충족([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L49)) |
| LACAL-000014 | -ERR 명령 구현 | The -ERR Operation | `Session.handle`, `owp_codec` 오류 코드 | `test_lacal_000008_009_010_014_errors` (10건), `test_lacal_000014_err_on_non_verbose` | 9 | 충족([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L135)) |

공식 시험 72개 중 위 표에 세지 않은 5개는 CERT 표시가 없는 보조 시험이며 역시 모두 통과했습니다.

### 확인 현황 (자동 생성)

[확인 기록](VERIFY_LOG.md)에서 CERT × 확인 대상별 마지막 확인 날짜를 모은 표입니다. 손으로 고치지 않고 `verify_matrix.py --write`로 다시 만듭니다.

<!-- gen:verify_matrix -->
| CERT | la-cal-harness | pytest |
|---|---|---|
| LACAL-000001 | ✅ 2026-12-07 | ✅ 2026-12-07 |
| LACAL-000002 | ✅ 2026-12-07 | ✅ 2026-12-07 |
| LACAL-000003 | ✅ 2026-12-07 | ✅ 2026-12-07 |
| LACAL-000004 | ✅ 2026-12-07 | ✅ 2026-12-07 |
| LACAL-000005 | ✅ 2026-12-07 | ✅ 2026-12-07 |
| LACAL-000006 | ✅ 2026-12-07 | ✅ 2026-12-07 |
| LACAL-000007 | ✅ 2026-12-07 | ✅ 2026-12-07 |
| LACAL-000008 | ✅ 2026-12-07 | ✅ 2026-12-07 |
| LACAL-000009 | ✅ 2026-12-07 | ✅ 2026-12-07 |
| LACAL-000010 | ✅ 2026-12-07 | ✅ 2026-12-07 |
| LACAL-000011 | ✅ 2026-12-07 | ✅ 2026-12-07 |
| LACAL-000012 | ✅ 2026-12-07 | ✅ 2026-12-07 |
| LACAL-000013 | ✅ 2026-12-07 | ✅ 2026-12-07 |
| LACAL-000014 | ✅ 2026-12-07 | ✅ 2026-12-07 |
<!-- /gen:verify_matrix -->

## 4. 해석과 설정에 따른 동작

사양서에 세부 규정이 없거나 서버 설정에 맡겨진 부분은 아래처럼 구현했습니다.

* **마지막 필드:** OWP는 공백과 탭으로 필드를 나누지만 JSON 안에도 공백이 있으므로, `INIT`, `PUB`, `MSG`의 마지막 필드는 프레임의 나머지 전체로 읽습니다.
* **INIT 실패:** `-ERR`를 보낸 뒤 종료 코드 1008로 연결을 닫습니다(사양서의 "fail the connection").
* **주제별 메시지 (LACAL-000008/009):** 사양서는 Network Configuration이 유효한 CAL Topic을 정한다고 규정합니다. `topic_messages`에 묶인 주제는 목록에 없는 메시지의 PUB·SUB를 `-ERR Illegal-State`로 거부합니다. 묶지 않은 주제는 스키마의 모든 메시지를 받습니다. 공식 시험은 묶인 주제(`harness.setting`, `harness.status`)로 확인했습니다.
* **XML에 쓸 수 없는 문자 (LACAL-000006):** 제어 문자나 NUL이 든 값은 `-ERR Invalid-Message`로 거부합니다.
* **Subscription Group:** 서버 단위로 한 구독자에게만 전달합니다. 서버 여러 대에 걸친 조정은 하지 않습니다.

## 5. 확인 범위 밖과 제약

* 공식 인증 기관의 인증은 받지 않았습니다.
* 공식 시험은 PC 한 대에서 서버 1대 구성으로만 실행했습니다. DDS로 연결한 서버 2대 구성은 자체 시험으로만 확인했습니다.
* 공식 시험 도구는 `xs:hexBinary` 칸에 16진수가 아닌 글자를 넣어 메시지를 만듭니다. 그래서 공식 시험 설정에는 이진값 칸이 없는 메시지 2종만 썼습니다. 스키마의 메시지 860종 전체 변환은 자체 시험(`test_agra_all_messages_roundtrip`)으로 확인했습니다.
* 공식 시험 도구 자체의 단위 시험 중 일부(설정 파일 경로, 모의 서버)는 Windows에서 실패하거나 멈춥니다. 서버 적합성 시험(`tests/cert`) 결과에는 영향이 없습니다.
* DDS-Security, 서버 간 EXI 페이로드는 구현하지 않았습니다. 14개 CERT의 대상은 아닙니다.

## 6. 다시 확인하는 방법

```
git clone https://gitlab.com/open-arsenal/ams-gra/hello-world-sk/test/la-cal-harness.git
cd la-cal-harness; uv venv --python 3.12.10 .venv; uv pip install --python .venv\Scripts\python.exe -r requirements.txt -e .
# 다른 터미널(저장소 루트): uv run python -m server --config config/server_a.yaml
$env:LACAL_CONFIG="../config/la_cal_harness.yaml"; $env:LACAL_TARGET_URL="ws://127.0.0.1:8765"
.venv\Scripts\python.exe -m la_cal_harness.preflight --config ../config/la_cal_harness.yaml
.venv\Scripts\python.exe -m pytest tests/cert --validation-tier exhaustive -p no:cacheprovider --junitxml=reports/junit.xml
.venv\Scripts\python.exe -m la_cal_harness.report reports/junit.xml reports/compliance.md
```

저장소 루트에서 자체 시험은 `uv run pytest`로 실행합니다.

## 7. 증빙 파일 (`docs/compliance/`)

시험 도구가 만든 출력을 그대로 두었고, PC 경로와 컴퓨터 이름만 가렸습니다.

| 파일 | 내용 |
|---|---|
| [`harness_preflight.txt`](compliance/harness_preflight.txt) | 설정 확인과 INIT 접속 사전 점검 |
| [`harness_standard_report.md`](compliance/harness_standard_report.md), [`harness_exhaustive_report.md`](compliance/harness_exhaustive_report.md) | 시험 도구가 만든 CERT 추적 보고서(14개 통과) |
| [`harness_standard_tests.txt`](compliance/harness_standard_tests.txt), [`harness_exhaustive_tests.txt`](compliance/harness_exhaustive_tests.txt) | 시험 72개의 개별 통과 목록 |
| [`harness_standard_junit.xml`](compliance/harness_standard_junit.xml), [`harness_exhaustive_junit.xml`](compliance/harness_exhaustive_junit.xml) | JUnit 형식 원본 결과 |
