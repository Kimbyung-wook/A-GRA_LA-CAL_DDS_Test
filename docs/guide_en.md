# agra_lacal guide

> 한국어(메인): [guide.md](guide.md)

- **Contents:** structure and decisions, message flow, code reading order, common tasks
- **Other documents:** setup [setup_en.md](setup_en.md), running [running_en.md](running_en.md), wire formats [protocol_en.md](protocol_en.md)

## 1. Summary
- **Goal:** check that two Python nodes exchange messages defined by the A-GRA 6.0a XSD
- **Approach:** direct implementation of **OMS LA-CAL** (WebSocket + OMS JSON)
  - The official Python path to the OMS CAL that A-GRA requires onboard
- **Links:** node ⇄ CAL Server over WebSocket, CAL Server ⇄ CAL Server over **Cyclone DDS**
- **Scenario:** the MS-interface DMS **MMS (Minimum Message Set)**
- **Tools:** rqt_graph-like pub/sub graph, live timing monitor

## 2. Decisions so far (why it is built this way)
| Decision | Reason |
|---|---|
| **LA-CAL** instead of generating code via XSD→IDL→Python | A-GRA ICD 3.3 and 11 (MA-L2-001..003) require the OMS CAL. OMS (OMSC-STD-001 6.5.2) lists the language-agnostic CAL as an official option |
| **Cyclone DDS** | Python binding (`cyclonedds`) installs with pip, Windows wheels available. Open source (Eclipse) |
| One **generic envelope** (`lacal::CalEnvelope`) instead of per-message IDL | ASB format left open by the CAL spec. No regeneration for new messages (MA-L2-002). Same structure as the L1 `MA_DataPayloadWrapper` |
| Payload is **OMS JSON text**, EXI later | User choice ("XML first, EXI later"). `encoding` field (1=JSON, 2=XML, 3=EXI) leaves room to extend |
| QoS chosen by **UCI primitive** | MS L1 Volume 1.2.5: Command/ActionRequest/DataRequest/DataRecord → RELIABLE (`cal/r/…`), Data/Status → BEST_EFFORT (`cal/b/…`) |
| The **CAL Server owns the graph** | No introspection command in OWP; DDS discovery sees only servers. Carried on the `lacal/graph` topic, like ROS 2's `ros_discovery_info` |
| Precise clock (`server/clock.py`) | Windows Python 3.12 `time.time()` advances only every 0.5–1 ms → sub-millisecond messages out of order |
| **uv**, Python pinned to **3.12.10** | No package clashes with the system or other projects; reproducible moves to other machines |

## 3. The path of one message
- Example: `node_a` sends `MA_TxDataPayloadCommand` → `node_b` receives (two servers bridged by DDS)

```
node_a ─(1)─► CAL Server A ─(2)(3)─► DDS ─(4)─► CAL Server B ─(5)─► node_b
```

1. **Client → server:** `client/lacal_client.py` sends the text frame `PUB ms.dms {"MA_TxDataPayloadCommand": {...}}`
2. **Parse and validate** (trace `pub`)
   - `server/owp_codec.py`: splits the command
   - `server/session.py`: checks state (`READY`) and topic allow-list
   - `server/omsjson.py`: OMS JSON → XML, then XSD validation; on failure `-ERR Invalid-Message`
3. **Routing:** `server/router.py` delivers to local subscribers (`deliver`) and hands off to the DDS backend (`dds_out`)
4. **DDS:** `server/backend_dds.py` writes a `CalEnvelope` (CDR binary) to `cal/r/ms.dms`
   - Peer reads it on a WaitSet thread (`dds_in`)
   - Samples stamped with the server's own `server_id` ignored (loop prevention)
5. **Server → client:** server B's router looks up the (message name, topic) key and sends `MSG <subId> {...}` (`deliver`)

- Names in parentheses: trace event kinds, shown in this order in `/monitor`

## 4. Reading order
1. [README_en.md](../README_en.md): overview and current status; [protocol_en.md](protocol_en.md): wire-format table
2. `config/server_a_dds.yaml`: services (UUIDs), allowed topics, backend
3. `nodes/node_a.py`, `nodes/node_b.py`: the scenario
   - setting command → status → payload command → status
   - 1 Hz subscription status, RxDataPayload loopback
4. `client/lacal_client.py` → `server/session.py` → `server/router.py`: the flow of section 3
5. `server/omsjson.py`: OMS JSON ⇄ XML rules (arrays, `$type`, UUID, special floats, member reordering)
6. [graph_api_en.md](graph_api_en.md), [trace_api_en.md](trace_api_en.md): admin API contracts
7. `tests/test_session_certs.py`: how LA-CAL CERTs LACAL-000001..014 are checked
   - Official harness results and traceability table: [compliance_en.md](compliance_en.md)

### Repository layout
| Path | Role |
|---|---|
| `server/omsjson.py` | OMS JSON ⇄ XML codec, XSD validation. Checked on all 860 global elements of the schema |
| `server/owp_codec.py`, `session.py` | OWP parsing, per-connection state machine (`AWAIT_INIT → READY → CLOSED`) |
| `server/router.py` | Fan-out, subscription groups (one member per group+topic), taps |
| `server/graph.py`, `app.py` | Pub/sub graph, admin API. Contract in [graph_api_en.md](graph_api_en.md) |
| `server/backend_dds.py` | Cyclone DDS backend, graph sync on `lacal/graph` (TRANSIENT_LOCAL, keyed by server) |
| `server/config.py`, `config/*.yaml` | Network Configuration: services, UUIDs, allowed topics, per-topic messages, backend |
| `config/la_cal_harness.yaml` | Official LA-CAL harness config ([compliance_en.md](compliance_en.md)) |
| `client/lacal_client.py` | asyncio CAL Client |
| `client/owp.py`, `client/messages.py` | Server frame parsing, common A-GRA message header (`uci_message`). `client/` depends on nothing but `websockets` |
| `examples/hello_node.py` | Minimal node example ([Writing a node](node_guide_en.md)) |
| `tools/json_skeleton.py` | Minimal valid OMS JSON for any message (`--check` validates it) |
| `server/trace.py`, `server/monitor.html` | Trace events (`/trace`, `/trace/events`), live monitor page (`/monitor`) |
| `tools/lacal_cli.py` | `graph`, `service list`, `topic list/info/hz/echo`, `events`, `trace`, `pub` |
| `tests/test_session_certs.py` | One test per LACAL-000001..014 CERT behaviour |
| `docs/compliance_en.md`, `docs/compliance/` | LA-CAL conformance statement (CERT traceability), official harness evidence |
| `idl/`, `dms/`, `tools/gen_idl.py` | `MA_DataPayloadWrapper` IDL for the DMS over-the-air hop, Cyclone Python bindings |
| `dms/exi.py`, `native/exi/`, `tools/build_exi.py` | Schema-informed EXI codec on exip (trial stage) |
| `dms/gateway.py`, `nodes/node_dms.py` | LA-CAL <-> DDS over-the-air DMS gateway (trial stage) |
| `dms/exi_worker.py` | Decodes over-the-air EXI in a separate, memory-capped process |
| `dms/exi_rcs.py` | EXI Restricted Character Sets from XSD patterns (used by the exip patches) |
| `tools/exi_interop.py`, `tools/exificient/`, `tools/rexi_bridge/` | Interoperability check between exip, EXIficient and rexi, reference character sets ([exi_survey_en.md](exi_survey_en.md)) |
| `docs/images/*.svg` | Structure diagrams for the README and docs (made with archify; candidates in git-ignored `.archify/`). After export, `tools/svg_legend_box.py` moves the legend of `lacal_test_structure.svg` into a top-right box |
| `scripts/*.ps1` | Setup, test, offline package preparation ([setup_en.md](setup_en.md)) |

- Sequence diagram: [sequence_dms.png](sequence_dms.png)
  - Source [sequence_dms.drawio](sequence_dms.drawio), generated by `tools/gen_sequence_drawio.py`

## 5. Common tasks
### Add another message to the scenario
1. Minimal valid JSON skeleton: `uv run python tools/json_skeleton.py <MessageName> --check`
2. In a node: `client.subscribe("<MessageName>", "<topic>", callback)` / `client.publish("<topic>", {"<MessageName>": {...}})`
3. Topic check
   - matches `allowed_topics` (e.g. `ms.*`, `ma.*`, `test.*`)
   - if bound in `topic_messages`, message is listed
4. For the graph's declared-vs-observed view: `MessageName@topic` in `declared.pub/sub` of `config/*.yaml`
5. No QoS setting needed: set automatically by the XSD `UCI_PRIMITIVE` annotation (`server/primitives.py`)

### Add a node (service)
1. `service_id` and its UUIDs under `services:` in `config/*.yaml`
2. Connect from the node with `LaCalClient(url, service_id=...)`
3. Unlisted service_id rejected at INIT with `Unsupported-Service` (`accept_unknown_services: false`)
- Full procedure, example and error fixes: [Writing a node](node_guide_en.md)

### Checking behaviour
| Purpose | How |
|---|---|
| Type OWP by hand | `websocat --protocol owp ws://127.0.0.1:8765`, then `INIT {...}`, `SUB`, `PUB` |
| Graph | `uv run python tools/lacal_cli.py graph [--dot]`, web `http://127.0.0.1:8766/graph` |
| Timing | `http://127.0.0.1:8766/monitor?admin=http://127.0.0.1:8766,http://127.0.0.1:8776` |
| Peek at messages | `uv run python tools/lacal_cli.py topic echo --topic ms.dms` |

### Schema update / moving to another machine
- Steps: the "Schema" and "Moving to another machine" sections of [setup_en.md](setup_en.md)
- Moving: `scripts/setup.ps1` → `scripts/test.ps1`
- No internet: bring the `wheels\` folder made by `scripts/download_wheels.ps1`

## 6. Problems met and lessons
| Symptom | Cause → fix |
|---|---|
| Server froze while sending on DDS | Python listener callbacks and `write()` deadlocked on the GIL and Cyclone locks → **WaitSet thread** instead of listeners |
| Server suddenly refused connections on Windows (WinError 64) | Proactor loop closes the listening socket after one failed accept → **Selector loop** (`server/__main__.py`) |
| A vanished server stayed in the graph | Dispose samples (InvalidSample) carry no key → separate instance handle ↔ server_id map |
| `key("server_id")` error, IdlStruct would not define | cyclonedds needs `key()` after the field declarations, no `from __future__ import annotations` |
| Sub-millisecond messages out of order in the monitor | Coarse `time.time()` (27% identical timestamps) + `dds_out` stamped after `write()` → precise clock, stamp before `write()`, same-time causal ordering (pub < dds_out < dds_in < deliver) |
| Monitor froze on a backlog | Full re-render per event (O(n²)) → batched rendering per animation frame |
| Downloaded XSD differed from the bundled one | CRLF/LF line endings → normalized by a text round-trip |
| Official harness got `Internal-Error` for format violations | lxml rejects values with control characters (`ValueError`) → mapped to `InvalidMessage`, reply `Invalid-Message` (LACAL-000006) |
| One test run in four failed with `exip error 6`, PC slowed down during tests | exip allocated lengths from corrupted input and leaked them → lengths bounded by the remaining input. exip characteristics and troubleshooting in [dms_gateway_en.md](dms_gateway_en.md#exip-characteristics-and-limits-look-here-first-when-something-goes-wrong) |
| Admin WebSockets blocked shutdown | Queue wait raced against `wait_closed` → immediate exit on a closed connection |

- **Note:** timestamps across hosts need clock synchronization (PTP or similar)
  - On one machine, directly comparable

## 7. Open items
- EXI payloads (`encoding` 3) in the server-to-server `CalEnvelope`
- Interoperability with other EXI implementations with DTRs on, in particular the ICD-specific DateTimeTable
  - With EXIficient, all 860 messages pass with DTRs off ([dms_gateway_en.md](dms_gateway_en.md#interoperability-check-with-another-exi-implementation-toolsexi_interoppy))
- Interoperability with the original IDL (original not available)
- DDS-Security (mTLS): needs a Cyclone DDS build with the security plugins
- Subscription Group coordination across servers (today each server delivers once)
- rqt_graph-style web UI for the graph (data contract fixed in [graph_api_en.md](graph_api_en.md))
- Extend to the full MMS (SysML model not in the repository; picked from the ICD sequence tables)
- Rust/C++ rewrite if performance requires it

**On hold** (user decision, 2026-11-08/09, not needed now)
- HLA/RTI integration
- Server-to-server design
