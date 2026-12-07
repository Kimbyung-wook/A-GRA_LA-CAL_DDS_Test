# agra_lacal guide

> 한국어(메인): [guide.md](guide.md)

This guide is for someone opening the repository for the first time: what is here and why, where to start reading,
and what to change for common tasks. Setup is in [setup_en.md](setup_en.md), running in [running_en.md](running_en.md) and wire formats in [protocol_en.md](protocol_en.md); they are not repeated here.

## 1. In one paragraph
The project checks that two Python nodes can exchange messages defined by the A-GRA 6.0a XSD.
A-GRA requires the OMS CAL/ASB onboard, so it implements the official path for Python, the **OMS LA-CAL** (WebSocket + OMS JSON).
Nodes connect to a CAL Server over WebSocket, and CAL Servers are bridged by **Cyclone DDS**.
The scenario is the MS-interface DMS **MMS (Minimum Message Set)**, with an rqt_graph-like pub/sub graph and a live timing monitor.

## 2. Decisions so far (why it is built this way)
| Decision | Reason |
|---|---|
| **LA-CAL** instead of generating code via XSD→IDL→Python | A-GRA ICD 3.3 and 11 (MA-L2-001..003) require the OMS CAL. OMS (OMSC-STD-001 6.5.2) lists the language-agnostic CAL as an official option |
| **Cyclone DDS** | The Python binding (`cyclonedds`) installs with pip and ships Windows wheels. Open source (Eclipse) |
| One **generic envelope** (`lacal::CalEnvelope`) instead of per-message IDL | The CAL spec leaves the ASB format open. New messages need no regeneration (MA-L2-002). Mirrors the L1 `MA_DataPayloadWrapper` |
| Payload is **OMS JSON text**, EXI later | User choice: "XML first, EXI later". The `encoding` field (1=JSON, 2=XML, 3=EXI) leaves room to extend |
| QoS chosen by **UCI primitive** | MS L1 Volume 1.2.5: Command/ActionRequest/DataRequest/DataRecord → RELIABLE (`cal/r/…`), Data/Status → BEST_EFFORT (`cal/b/…`) |
| The **CAL Server owns the graph** | OWP has no introspection command and DDS discovery only sees servers. Like ROS 2's `ros_discovery_info`, it is carried on the `lacal/graph` topic |
| Precise clock (`server/clock.py`) | On Windows, Python 3.12's `time.time()` only advances every 0.5–1 ms, so sub-millisecond messages appeared out of order |
| **uv**, Python pinned to **3.12.10** | No package clashes with the system or other projects; reproducible moves to other machines |

## 3. The path of one message
`node_a` sends `MA_TxDataPayloadCommand` and `node_b` receives it (two servers bridged by DDS):

```
node_a ─(1)─► CAL Server A ─(2)(3)─► DDS ─(4)─► CAL Server B ─(5)─► node_b
```
1. **Client → server:** `client/lacal_client.py` sends the text frame `PUB ms.dms {"MA_TxDataPayloadCommand": {...}}`.
2. **Parse and validate:** `server/owp_codec.py` splits the command; `server/session.py` checks the state (`READY`) and the topic allow-list.
   `server/omsjson.py` converts OMS JSON to XML and validates it against the XSD. On failure: `-ERR Invalid-Message`. (trace `pub`)
3. **Routing:** `server/router.py` delivers to local subscribers (`deliver`) and hands the message to the DDS backend (`dds_out`).
4. **DDS:** `server/backend_dds.py` writes a `CalEnvelope` (CDR binary) to `cal/r/ms.dms`. The peer reads it on a WaitSet thread (`dds_in`).
   Samples stamped with the server's own `server_id` are ignored to prevent loops.
5. **Server → client:** server B's router looks up the (message name, topic) key and sends `MSG <subId> {...}` (`deliver`).

The names in parentheses are trace event kinds; `/monitor` shows them in this order.

## 4. Reading order
1. [README_en.md](../README_en.md): overview and current status; [protocol_en.md](protocol_en.md): wire-format table
2. `config/server_a_dds.yaml`: services (UUIDs), allowed topics, backend
3. `nodes/node_a.py`, `nodes/node_b.py`: the scenario (setting command → status → payload command → status, 1 Hz subscription status, RxDataPayload loopback)
4. `client/lacal_client.py` → `server/session.py` → `server/router.py`: the flow of section 3
5. `server/omsjson.py`: OMS JSON ⇄ XML rules (arrays, `$type`, UUID, special floats, member reordering)
6. [graph_api_en.md](graph_api_en.md), [trace_api_en.md](trace_api_en.md): admin API contracts
7. `tests/test_session_certs.py`: how LA-CAL CERTs LACAL-000001..014 are checked. Official harness results and the traceability table are in [compliance_en.md](compliance_en.md)

### Repository layout
| Path | Role |
|---|---|
| `server/omsjson.py` | OMS JSON ⇄ XML codec plus XSD validation. It is checked on all 860 global elements of the schema |
| `server/owp_codec.py`, `session.py` | OWP parsing and the per-connection state machine (`AWAIT_INIT → READY → CLOSED`) |
| `server/router.py` | Fan-out, subscription groups (one member per group+topic) and taps |
| `server/graph.py`, `app.py` | Pub/sub graph and the admin API. The contract is in [graph_api_en.md](graph_api_en.md) |
| `server/backend_dds.py` | Cyclone DDS backend and graph sync on `lacal/graph` (TRANSIENT_LOCAL, keyed by server) |
| `server/config.py`, `config/*.yaml` | Network Configuration: services, UUIDs, allowed topics, per-topic messages, backend |
| `config/la_cal_harness.yaml` | Official LA-CAL harness config ([compliance_en.md](compliance_en.md)) |
| `client/lacal_client.py` | asyncio CAL Client |
| `tools/json_skeleton.py` | Minimal valid OMS JSON for any message (`--check` validates it) |
| `server/trace.py`, `server/monitor.html` | Trace events (`/trace`, `/trace/events`) and the live monitor page (`/monitor`) |
| `tools/lacal_cli.py` | `graph`, `service list`, `topic list/info/hz/echo`, `events`, `trace`, `pub` |
| `tests/test_session_certs.py` | One test per LACAL-000001..014 CERT behaviour |
| `docs/compliance_en.md`, `docs/compliance/` | LA-CAL conformance statement (CERT traceability) and official harness evidence |
| `idl/`, `dms/`, `tools/gen_idl.py` | `MA_DataPayloadWrapper` IDL for the DMS over-the-air hop and its Cyclone Python bindings |
| `dms/exi.py`, `native/exi/`, `tools/build_exi.py` | Schema-informed EXI codec on exip (trial stage) |
| `dms/gateway.py`, `nodes/node_dms.py` | LA-CAL <-> DDS over-the-air DMS gateway (trial stage) |
| `dms/exi_worker.py` | Decodes over-the-air EXI in a separate, memory-capped process |
| `dms/exi_rcs.py` | EXI Restricted Character Sets from XSD patterns (used by the exip patches) |
| `tools/exi_interop.py`, `tools/exificient/` | Four-direction interoperability check with Java EXIficient, reference character sets |
| `docs/images/*.svg` | Structure diagrams for the README and docs (made with archify; candidates in git-ignored `.archify/`). After export, `tools/svg_legend_box.py` moves the legend of `lacal_test_structure.svg` into a top-right box |
| `scripts/*.ps1` | Setup, test and offline package preparation ([setup_en.md](setup_en.md)) |

Sequence diagram: [sequence_dms.png](sequence_dms.png) (source [sequence_dms.drawio](sequence_dms.drawio), generated by `tools/gen_sequence_drawio.py`)

## 5. Common tasks
### Add another message to the scenario
1. Generate a minimal valid JSON skeleton: `uv run python tools/json_skeleton.py <MessageName> --check`
2. In a node: `client.subscribe("<MessageName>", "<topic>", callback)` / `client.publish("<topic>", {"<MessageName>": {...}})`
3. Make sure the topic matches `allowed_topics` (e.g. `ms.*`, `ma.*`, `test.*`) and, if the topic is bound in `topic_messages`, that the message is listed
4. For the graph's declared-vs-observed view, add `MessageName@topic` to `declared.pub/sub` in `config/*.yaml`
5. QoS follows the XSD `UCI_PRIMITIVE` annotation automatically (`server/primitives.py`); nothing to configure

### Add a node (service)
Add the `service_id` and its UUIDs under `services:` in `config/*.yaml`, then connect with `LaCalClient(url, service_id=...)`.
With `accept_unknown_services: false`, an unlisted service_id is rejected at INIT with `Unsupported-Service`.

### Checking behaviour
- Type OWP by hand: `websocat --protocol owp ws://127.0.0.1:8765`, then `INIT {...}`, `SUB`, `PUB`
- Graph: `uv run python tools/lacal_cli.py graph [--dot]`, web `http://127.0.0.1:8766/graph`
- Timing: `http://127.0.0.1:8766/monitor?admin=http://127.0.0.1:8766,http://127.0.0.1:8776`
- Peek at messages: `uv run python tools/lacal_cli.py topic echo --topic ms.dms`

### Schema update / moving to another machine
Follow the "Schema" and "Moving to another machine" sections of [setup_en.md](setup_en.md). Moving is `scripts/setup.ps1` then `scripts/test.ps1`;
without internet, bring the `wheels\` folder made by `scripts/download_wheels.ps1`.

## 6. Problems met and lessons
| Symptom | Cause → fix |
|---|---|
| Server froze while sending on DDS | Python listener callbacks and `write()` deadlocked on the GIL and Cyclone locks → a **WaitSet thread** instead of listeners |
| Server stopped accepting connections on Windows (WinError 64) | The Proactor loop closes the listening socket after one failed accept → **Selector loop** (`server/__main__.py`) |
| A vanished server stayed in the graph | Dispose samples (InvalidSample) carry no key → keep an instance handle ↔ server_id map |
| `key("server_id")` error, IdlStruct would not define | cyclonedds needs `key()` after the field declarations and no `from __future__ import annotations` |
| Sub-millisecond messages out of order in the monitor | Coarse `time.time()` (27% identical timestamps) and `dds_out` stamped after `write()` → precise clock, stamp before `write()`, causal tie-break (pub < dds_out < dds_in < deliver) |
| Monitor froze on a backlog | Full re-render per event (O(n²)) → batched rendering per animation frame |
| Downloaded XSD differed from the bundled one | CRLF/LF line endings → normalize by a text round-trip |
| Official harness got `Internal-Error` for format violations | lxml rejects values with control characters (`ValueError`) → map to `InvalidMessage` so the reply is `Invalid-Message` (LACAL-000006) |
| One test run in four failed with `exip error 6` and the PC slowed down during tests | exip allocated lengths from corrupted input and leaked them → lengths bounded by the remaining input. exip characteristics and troubleshooting are in [dms_gateway_en.md](dms_gateway_en.md#exip-characteristics-and-limits-look-here-first-when-something-goes-wrong) |
| Admin WebSockets blocked shutdown | Race the queue wait against `wait_closed` so a closed connection exits at once |

Note: comparing timestamps across hosts needs clock synchronization (PTP or similar). On one machine they compare directly.

## 7. Open items
- EXI payloads (`encoding` 3) in the server-to-server `CalEnvelope`
- Interoperability with other EXI implementations with the DTRs on, in particular the ICD-specific DateTimeTable (with EXIficient all 860 messages pass with DTRs off, [dms_gateway_en.md](dms_gateway_en.md#interoperability-check-with-another-exi-implementation-toolsexi_interoppy))
- Interoperability with the original IDL (no original available)
- DDS-Security (mTLS): needs a Cyclone DDS build that includes the security plugins
- Subscription Group coordination across servers (today each server delivers once)
- rqt_graph-style web UI for the graph (the data contract is fixed in [graph_api_en.md](graph_api_en.md))
- Extend to the full MMS (the SysML model is not in the repository; pick from the ICD sequence tables)
- Consider a Rust/C++ rewrite if performance requires it

On hold (user decision, 2026-11-08/09): HLA/RTI integration and the server-to-server design. Postponed as not needed now.
