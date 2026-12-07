# LA-CAL Conformance Statement (OMSC-SPC-013 RevB)

> 한국어: [compliance.md](compliance.md)

This document records how the agra_lacal CAL Server was checked against the certification requirements (CERTs) of the OMS Language Agnostic CAL specification, with the evidence.
**It is a self-assessment, not a certification by an official body.**

## 1. Subject and conclusion

| Item | Value |
|---|---|
| Subject | agra_lacal CAL Server (`server/`), commit `4f77382` |
| Specification | OMSC-SPC-013 RevB *Language Agnostic CAL Specification* (OMS 2.5) |
| Protocols | WebSocket (RFC 6455) + OWP (OMS WebSocket Protocol) subprotocol `owp`, version `1.0` |
| Message schema | A-GRA 6.0a `A-GRA_MessageDefinitions_v6_0_a.xsd`, schema version `006.0.ASK` |
| Conclusion | **All 14 CERTs LACAL-000001..014 met.** All 72 tests of the Open Arsenal harness pass at both the `standard` and `exhaustive` tiers, and all 121 project tests pass |

## 2. Method and environment

| Item | Value |
|---|---|
| Date | 2026-12-07 |
| Official harness | Open Arsenal [la-cal-harness](https://gitlab.com/open-arsenal/ams-gra/hello-world-sk/test/la-cal-harness) commit `c28a612` (2026-11-10, Apache-2.0), a black-box test over OWP |
| Harness config | [`config/la_cal_harness.yaml`](../config/la_cal_harness.yaml) |
| Server config | [`config/server_a.yaml`](../config/server_a.yaml) (one server, local routing) |
| Project tests | `uv run pytest`, 121 tests. Per-CERT tests in [`tests/test_session_certs.py`](../tests/test_session_certs.py), message format tests in [`tests/test_omsjson.py`](../tests/test_omsjson.py) |
| Runtime | Windows 11, Python 3.12.10, websockets 17.1, lxml 6.1.3. Harness and server on the same PC |

The harness generated 48 message variants at the `standard` tier and 395 at the `exhaustive` tier, and every one got the expected reply.

## 3. CERT traceability

The specification location is the section title in the specification. The official test count is the number of harness test functions marked with that CERT (a function may cover several CERTs).

| CERT | Requirement (summary) | Spec location | Implementation | Project tests | Official tests | Result |
|---|---|---|---|---|---|---|
| LACAL-000001 | Implement at least one protocol in the Protocols table | Protocols (Table 5.0-1) | `server/app.py` WebSocket server | Every connection test (`tests/helpers.py` `Raw.open`) | 1 | Met([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/helpers.py#L40)) |
| LACAL-000002 | Implement the WebSocket server-side requirements (RFC 6455) | WebSocket Protocol | `server/app.py` (websockets library) | Every connection test | 3 | Met([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/helpers.py#L40)) |
| LACAL-000003 | Set `Sec-WebSocket-Protocol` to a value from the Subprotocols table in the server handshake | WebSocket Protocol | `server/app.py` `OWP_SUBPROTOCOL = "owp"` | `test_lacal_000003_subprotocol_selected` | 1 | Met([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L25)) |
| LACAL-000004 | HTTP 400 when the subprotocol header is missing or unsupported | WebSocket Protocol | `server/app.py` (`subprotocols=[owp]`) | `test_lacal_000004_missing_or_unknown_subprotocol_is_400` (2 cases) | 2 | Met([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L32)) |
| LACAL-000005 | Implement at least one subprotocol in the Subprotocols table | WebSocket Protocol | OWP `1.0` | Every connection test | 1 | Met([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/helpers.py#L40)) |
| LACAL-000006 | Enforce that CAL messages of OWP operations follow the OWP CAL Message Formats table | OMS WebSocket Protocol (Table 5.1-2) | `server/owp_codec.py`, `server/omsjson.py` (OMS JSON ⇄ XML, XSD validation, rejection of characters XML cannot hold) | Structural and schema error tests in `test_omsjson.py`, `Invalid-Message` cases of `test_lacal_000008_009_010_014_errors` | 7 | Met([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_omsjson.py#L72)) |
| LACAL-000007 | Implement INIT | The INIT Operation | `server/session.py` `Session._init` | `test_lacal_000007_*` (9 cases) | 9 | Met([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L39)) |
| LACAL-000008 | Implement PUB | The PUB Operation | `Session._pub`, topic bindings `ServerConfig.message_allowed` | `test_lacal_000008_*` (4 tests) | 5 | Met([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L97)) |
| LACAL-000009 | Implement SUB | The SUB Operation | `Session._sub`, `server/router.py` | `test_lacal_000008_009_*`, `test_lacal_000009_duplicate_subscription_id`, `test_subscription_group_delivers_once` | 9 | Met([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L169)) |
| LACAL-000010 | Implement UNSUB | The UNSUB Operation | `Session._unsub` | `test_lacal_000010_unsub_stops_delivery` | 5 | Met([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L188)) |
| LACAL-000011 | Implement INFO | The INFO Operation | `Session._init` (`owp_codec.fmt_info`) | `test_lacal_000007_011_init_and_info` | 5 | Met([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L39)) |
| LACAL-000012 | Implement MSG | The MSG Operation | `Session.deliver`, `owp_codec.fmt_msg` | `test_lacal_000008_009_012_pub_sub_msg` | 4 | Met([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L97)) |
| LACAL-000013 | Implement +OK | The +OK Operation | `Session.handle` (sent on verbose connections only) | `test_lacal_000007_non_verbose_has_no_ok` and others | 8 | Met([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L49)) |
| LACAL-000014 | Implement -ERR | The -ERR Operation | `Session.handle`, `owp_codec` error codes | `test_lacal_000008_009_010_014_errors` (10 cases), `test_lacal_000014_err_on_non_verbose` | 9 | Met([la-cal-harness](compliance/harness_exhaustive_report.md#cert-traceability-matrix), [pytest](../tests/test_session_certs.py#L135)) |

Five of the 72 harness tests carry no CERT marker and are not counted above; they also pass.

The generated CERT × target verification matrix (last check date per CERT and target, built from [VERIFY_LOG.md](VERIFY_LOG.md)) lives in the Korean file, [compliance.md section 3](compliance.md#확인-현황-자동-생성), because the doc-sync tool writes it there.

## 4. Interpretations and configuration-dependent behaviour

Where the specification leaves details open or to the server configuration:

* **Last field:** OWP splits fields on spaces and tabs, but JSON may contain spaces, so the last field of `INIT`, `PUB` and `MSG` is the rest of the frame.
* **INIT failures:** the server sends `-ERR` and closes with code 1008 ("fail the connection").
* **Per-topic messages (LACAL-000008/009):** the Network Configuration defines valid CAL Topics. Topics bound in `topic_messages` reject PUB and SUB of unlisted messages with `-ERR Illegal-State`. Unbound topics accept any schema message. The harness ran against bound topics (`harness.setting`, `harness.status`).
* **Characters XML cannot hold (LACAL-000006):** values with control characters or NUL are rejected with `-ERR Invalid-Message`.
* **Subscription groups:** one member receives each message per server. There is no coordination across servers.

## 5. Out of scope and limits

* No certification by an official body.
* The harness ran only against one server on one PC. The two-server DDS setup is covered by project tests only.
* The harness fills `xs:hexBinary` fields with non-hex text, so the harness config uses two messages without binary fields. Conversion of all 860 schema messages is covered by the project test `test_agra_all_messages_roundtrip`.
* Some of the harness's own unit tests (config file paths, mock server) fail or hang on Windows. They do not affect the server conformance tests (`tests/cert`).
* DDS-Security and EXI payloads between servers are not implemented. They are not subjects of the 14 CERTs.

## 6. How to repeat the check

```
git clone https://gitlab.com/open-arsenal/ams-gra/hello-world-sk/test/la-cal-harness.git
cd la-cal-harness; uv venv --python 3.12.10 .venv; uv pip install --python .venv\Scripts\python.exe -r requirements.txt -e .
# another terminal (repository root): uv run python -m server --config config/server_a.yaml
$env:LACAL_CONFIG="../config/la_cal_harness.yaml"; $env:LACAL_TARGET_URL="ws://127.0.0.1:8765"
.venv\Scripts\python.exe -m la_cal_harness.preflight --config ../config/la_cal_harness.yaml
.venv\Scripts\python.exe -m pytest tests/cert --validation-tier exhaustive -p no:cacheprovider --junitxml=reports/junit.xml
.venv\Scripts\python.exe -m la_cal_harness.report reports/junit.xml reports/compliance.md
```

Run the project tests from the repository root with `uv run pytest`.

## 7. Evidence (`docs/compliance/`)

Harness output kept as produced, with only local paths and the computer name masked.

| File | Content |
|---|---|
| [`harness_preflight.txt`](compliance/harness_preflight.txt) | Config check and INIT preflight |
| [`harness_standard_report.md`](compliance/harness_standard_report.md), [`harness_exhaustive_report.md`](compliance/harness_exhaustive_report.md) | Harness CERT traceability reports (14 passed) |
| [`harness_standard_tests.txt`](compliance/harness_standard_tests.txt), [`harness_exhaustive_tests.txt`](compliance/harness_exhaustive_tests.txt) | Per-test pass list of the 72 tests |
| [`harness_standard_junit.xml`](compliance/harness_standard_junit.xml), [`harness_exhaustive_junit.xml`](compliance/harness_exhaustive_junit.xml) | Raw JUnit results |
