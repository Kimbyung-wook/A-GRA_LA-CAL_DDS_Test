# agra_lacal: a Python server that carries A-GRA messages over OMS LA-CAL

> 한국어(메인): [README.md](README.md)

## What this repository is
* A Python program that actually exchanges **A-GRA 6.0a** messages (an open standard for the messages exchanged by aircraft mission software) between programs.
* Programs connect through **OMS LA-CAL** (Language-Agnostic CAL, OMSC-SPC-013 RevB): any language reaches the message bus (CAL Server) over WebSocket and OMS JSON.
* CAL Servers are linked with **Cyclone DDS**. DDS is an OMG standard middleware, and Cyclone DDS is an open-source implementation of it (Eclipse Foundation). Two demo nodes exchange the MS-interface DMS Minimum Message Set (MMS).

```mermaid
flowchart LR
    A["node_a<br/>MA · ma_core"] <-->|"WebSocket owp<br/>OMS JSON"| SA["CAL Server A<br/>LA-CAL"]
    SA <-->|"Cyclone DDS<br/>CalEnvelope"| SB["CAL Server B<br/>LA-CAL"]
    SB <-->|"WebSocket owp<br/>OMS JSON"| B["node_b<br/>DMS mock · ms_dms"]
```

## What is the CAL?
- **OMS** (Open Mission Systems): a government-owned open architecture standard for mission systems
- **CAL** (Critical Abstraction Layer): the standard API through which OMS programs publish and subscribe
- **Relation to A-GRA:** requires the CAL between onboard software ([A-GRA ICD](https://gitlab.com/open-arsenal/a-gra/standard/-/blob/main/Documentation/ASK_6.0a_ICD.pdf) 3.3, 11)

| Term | Meaning |
|---|---|
| CAL Client | An application that publishes and subscribes (an OMS service, for example) |
| CAL Server | The CAL implementation; maps Client Topics to CAL Topics and forwards over the ASB |
| ASB | Abstract Service Bus: the platform's message transport (middleware not fixed by the standard) |
| CAL API | The boundary between application and platform |

![OMS CAL structure](docs/images/oms_cal.svg)

*Redrawn from OMSC-SPC-013 RevB Figures 4.0-1 and 4.7-1. Left column: application; right column: platform (CAL Server, ASB); the arrows between them are the CAL API. Labels are in Korean.*

| CAL family | Connection | Specification |
|---|---|---|
| Language-Specific | C++ or Java library linked into the application | [OMSC-SPC-001](https://gitlab.com/open-arsenal/oms/standard/-/blob/main/docs_official/04_OMSC-SPC-001_RevL_CAL_Specification_DandD_v2_5.docx) |
| Language-Agnostic (LA-CAL) | WebSocket + OMS JSON to a CAL Server. **Implemented here** | [OMSC-SPC-013](https://gitlab.com/open-arsenal/oms/standard/-/blob/main/docs_official/20_OMSC-SPC-013_RevB_LanguageAgnostic_CAL_Specification_DandD_v2_5.docx) |

- Families defined in: [OMSC-STD-001](https://gitlab.com/open-arsenal/oms/standard/-/blob/main/docs_official/02_OMSC-STD-001_RevM_OMS_Standard_DandD_v2_5.docx) 6.5
- Why LA-CAL: [Protocol and wire formats](docs/protocol_en.md#why-la-cal)

## The role of LA-CAL in this project
`server/` plays the CAL Server and ASB; the demo nodes and test tools connect as CAL Clients.

![agra_lacal test structure](docs/images/lacal_test_structure.svg)

| Role in the standard | This project |
|---|---|
| CAL Client | `nodes/node_a.py` (MA), `nodes/node_b.py` (DMS mock), `nodes/node_dms.py` (real over-the-air hop), test tools |
| CAL Server | `server/`: OWP handling, OMS JSON ⇄ XML, A-GRA XSD validation, routing |
| ASB | Cyclone DDS (`server/backend_dds.py`) linking servers with `lacal::CalEnvelope` |

| Test setup | What it does | Document |
|---|---|---|
| One server | Local routing; la-cal-harness connects from outside and checks the 14 CERTs | [Conformance statement](docs/compliance_en.md) |
| Two servers | Linked by Cyclone DDS | [Running and monitoring](docs/running_en.md) |
| pytest | Starts the server inside the tests | [Conformance statement](docs/compliance_en.md) |
| Over-the-air | `node_dms` shrinks messages to EXI and sends them over a DDS over-the-air hop | [DMS over-the-air](docs/dms_gateway_en.md) |

## Current status
| Area | Status | Details |
|---|---|---|
| LA-CAL CAL Server/Client | Done. CERTs LACAL-000001..014 met; all 72 tests of the official Open Arsenal harness pass | [Conformance statement](docs/compliance_en.md) |
| DDS link between servers | Working. Checked by the two-server demo and tests | [Protocol and wire formats](docs/protocol_en.md) |
| Live monitor, pub/sub graph | Working | [Running and monitoring](docs/running_en.md) |
| DMS over-the-air hop (gateway, IDL, EXI) | Trial stage | [DMS over-the-air](docs/dms_gateway_en.md) |
| HLA integration, server-to-server design | **On hold** (decided 2026-11-08/09) | [Guide section 7](docs/guide_en.md#7-open-items) |
| EXI interoperability | exip (C), EXIficient (Java) and rexi (Rust) pass all 860 messages in nine directions, byte-identical (DTRs off) | [EXI implementation survey](docs/exi_survey_en.md) |
| Not verified | Interoperability with the original IDL, DDS-Security, tests across several PCs | [Guide section 7](docs/guide_en.md#7-open-items) |

## Run it in five minutes
- **Needs:** only [uv](https://docs.astral.sh/uv/); uv fetches Python 3.12.10 itself.
```
uv sync                                      # create .venv (versions pinned in uv.lock)
uv run pytest                                # 155 automated tests
uv run python tools/run_demo.py              # one-server demo
uv run python tools/run_demo.py --dds        # two servers linked by DDS
uv run python tools/run_demo.py --dds --live # keep running and open the live monitor (Ctrl+C to stop)
```
- **Success:** the one-server demo ends with `commands accepted: 6/6`
- **No uv or no internet:** [Setup and migration](docs/setup_en.md)

## Where to read next
| I want to | Document |
|---|---|
| understand the structure, decisions and code reading order<br>→ Structure, design decisions, message flow, code reading order, common tasks, lessons | [Guide](docs/guide_en.md) |
| install, move to another PC, or update the schema<br>→ uv environment, scripted move to another PC (offline too), re-importing the XSDs | [Setup and migration](docs/setup_en.md) |
| use only the server and attach my own node (service)<br>→ Service registration, message skeletons, Python and other-language node examples, error fixes | [Writing a node](docs/node_guide_en.md) |
| start servers and nodes myself and watch the message flow<br>→ Demo and manual run commands, server ports, live monitor, graph and CLI tools | [Running and monitoring](docs/running_en.md) |
| know the wire format per hop and the spec interpretations<br>→ Why LA-CAL, wire format per hop, spec interpretations and known limits | [Protocol and wire formats](docs/protocol_en.md) |
| show evidence that the server follows the specification<br>→ Evidence for all 14 CERTs, 72 official harness tests passed, steps to reproduce | [Conformance statement](docs/compliance_en.md) |
| use the over-the-air hop between aircraft (EXI, IDL)<br>→ Gateway, IDL and EXI codec design, exip defects and patches, interop results, troubleshooting | [DMS over-the-air](docs/dms_gateway_en.md) |
| know why these EXI implementations were chosen<br>→ 13 EXI implementations surveyed, why exip, cross-checks of 3 implementations and the W3C suite | [EXI implementation survey](docs/exi_survey_en.md) |
| use the admin API<br>→ Graph API: service/topic graph; Trace API: per-message timing | [Graph API](docs/graph_api_en.md), [Trace API](docs/trace_api_en.md) |

## Repository layout (summary)
| Folder | Content |
|---|---|
| `server/` | CAL Server: OWP handling, OMS JSON ⇄ XML with XSD validation, routing, DDS backend, admin API |
| `client/` | asyncio CAL Client. Copy this folder alone to use it in another repository (needs only `websockets`) |
| `examples/` | Node example (`hello_node.py`, [Writing a node](docs/node_guide_en.md)) |
| `nodes/` | Demo nodes (`node_a`, `node_b`, `node_dms`) |
| `dms/`, `idl/`, `native/` | DMS over-the-air gateway, IDL, EXI codec |
| `config/` | Server configuration (Network Configuration) and the official harness config |
| `schema/` | Copy of the A-GRA 6.0a XSDs |
| `tools/`, `scripts/` | Command-line tools, setup and test scripts |
| `tests/` | Automated tests |
| `docs/` | Detailed documents and conformance evidence |

The role of each file is in [the guide's repository layout](docs/guide_en.md#repository-layout).
