# agra_lacal: a Python server that carries A-GRA messages over OMS LA-CAL

> 한국어(메인): [README.md](README.md)

## What this repository is
* A Python program that actually exchanges **A-GRA 6.0a** messages (an open standard for the messages exchanged by aircraft mission software) between programs.
* Programs connect through **OMS LA-CAL** (Language-Agnostic CAL, OMSC-SPC-013 RevB): any language reaches the message bus (CAL Server) over WebSocket and OMS JSON.
* CAL Servers are linked with **Cyclone DDS**. Two demo nodes exchange the MS-interface DMS Minimum Message Set (MMS).

```mermaid
flowchart LR
    A["node_a<br/>MA · ma_core"] <-->|"WebSocket owp<br/>OMS JSON"| SA["CAL Server A<br/>LA-CAL"]
    SA <-->|"Cyclone DDS<br/>CalEnvelope"| SB["CAL Server B<br/>LA-CAL"]
    SB <-->|"WebSocket owp<br/>OMS JSON"| B["node_b<br/>DMS mock · ms_dms"]
```

## What is the CAL? (for newcomers)
**OMS** (Open Mission Systems) is a government-owned open architecture standard for mission systems, and the **CAL** (Critical Abstraction Layer) is its standard API through which programs exchange messages. A-GRA requires the CAL between onboard software ([A-GRA ICD](https://gitlab.com/open-arsenal/a-gra/standard/-/blob/main/Documentation/ASK_6.0a_ICD.pdf) 3.3, 11).

| Term | Meaning |
|---|---|
| CAL Client | An application that publishes and subscribes (an OMS service, for example), identified by its Service Identifier |
| CAL Server | The CAL implementation. Maps the application's Client Topics to internal CAL Topics and sends over the ASB |
| ASB | Abstract Service Bus: the platform's actual message transport (the standard does not fix the middleware) |
| CAL API | The boundary between application and platform. Applications publish and subscribe the same way whatever the ASB is |

![OMS CAL structure](docs/images/oms_cal.svg)

*Redrawn from OMSC-SPC-013 RevB Figure 4.0-1 (CAL Client Stack) and Figure 4.7-1 (CAL and Client Topics). The left column is the application (CAL Client), the right column the platform's CAL implementation (CAL Server) and ASB; the arrows between them are the CAL API. Diagram labels are in Korean.*

There are two CAL families ([OMSC-STD-001](https://gitlab.com/open-arsenal/oms/standard/-/blob/main/docs_official/02_OMSC-STD-001_RevM_OMS_Standard_DandD_v2_5.docx) 6.5):
- **Language-Specific CAL:** C++ and Java libraries linked into the application ([OMSC-SPC-001](https://gitlab.com/open-arsenal/oms/standard/-/blob/main/docs_official/04_OMSC-SPC-001_RevL_CAL_Specification_DandD_v2_5.docx)).
- **Language-Agnostic CAL (LA-CAL):** any language reaches a CAL Server over WebSocket and OMS JSON ([OMSC-SPC-013](https://gitlab.com/open-arsenal/oms/standard/-/blob/main/docs_official/20_OMSC-SPC-013_RevB_LanguageAgnostic_CAL_Specification_DandD_v2_5.docx)). This project implements it; see [Protocol and wire formats](docs/protocol_en.md#why-la-cal) for why.

## The role of LA-CAL in this project
This repository's `server/` plays the **CAL Server and ASB**, and the demo nodes and test tools connect as **CAL Clients**.

![agra_lacal test structure](docs/images/lacal_test_structure.svg)

| Role in the standard | This project |
|---|---|
| CAL Client | `nodes/node_a.py` (MA), `nodes/node_b.py` (DMS mock), `nodes/node_dms.py` (real over-the-air hop), test tools |
| CAL Server | `server/`: OWP handling, OMS JSON ⇄ XML with A-GRA XSD validation, routing |
| ASB | Cyclone DDS (`server/backend_dds.py`) linking servers with `lacal::CalEnvelope` |

- **Test setups:** one server (local routing) and two servers (DDS link). The official la-cal-harness connects from outside to the one-server setup and checks the 14 CERTs; pytest starts the server inside the tests ([Conformance statement](docs/compliance_en.md), [Running and monitoring](docs/running_en.md)).
- **Over-the-air hop between aircraft:** with `node_dms` instead of `node_b`, messages are shrunk to EXI and cross a DDS over-the-air hop ([DMS over-the-air](docs/dms_gateway_en.md)).

## Current status
| Area | Status | Details |
|---|---|---|
| LA-CAL CAL Server/Client | Done. CERTs LACAL-000001..014 met; all 72 tests of the official Open Arsenal harness pass | [Conformance statement](docs/compliance_en.md) |
| DDS link between servers | Working. Checked by the two-server demo and tests | [Protocol and wire formats](docs/protocol_en.md) |
| Live monitor, pub/sub graph | Working | [Running and monitoring](docs/running_en.md) |
| DMS over-the-air hop (gateway, IDL, EXI) | Trial stage | [DMS over-the-air](docs/dms_gateway_en.md) |
| HLA integration, server-to-server design | **On hold** (decided 2026-11-08/09) | [Guide section 7](docs/guide_en.md#7-open-items) |
| EXI interoperability | All 860 messages pass with Java EXIficient in four directions (C <-> C, Java <-> Java, C <-> Java), byte-identical (DTRs off) | [DMS over-the-air](docs/dms_gateway_en.md#interoperability-check-with-another-exi-implementation-toolsexi_interoppy) |
| Not verified | Interoperability with the original IDL, DDS-Security, tests across several PCs | [Guide section 7](docs/guide_en.md#7-open-items) |

## Run it in five minutes
With [uv](https://docs.astral.sh/uv/) these commands go from setup to demo; uv fetches Python 3.12.10 itself.
```
uv sync                                      # create .venv (versions pinned in uv.lock)
uv run pytest                                # 148 automated tests
uv run python tools/run_demo.py              # one-server demo
uv run python tools/run_demo.py --dds        # two servers linked by DDS
uv run python tools/run_demo.py --dds --live # keep running and open the live monitor (Ctrl+C to stop)
```
The one-server demo ends with `commands accepted: 6/6` when all is well. Without uv or internet, see [Setup and migration](docs/setup_en.md).

## Where to read next
| I want to | Document |
|---|---|
| understand the structure, decisions and code reading order | [Guide](docs/guide_en.md) |
| install, move to another PC, or update the schema | [Setup and migration](docs/setup_en.md) |
| start servers and nodes myself and watch the message flow | [Running and monitoring](docs/running_en.md) |
| know the wire format per hop and the spec interpretations | [Protocol and wire formats](docs/protocol_en.md) |
| show evidence that the server follows the specification | [Conformance statement](docs/compliance_en.md) |
| use the over-the-air hop between aircraft (EXI, IDL) | [DMS over-the-air](docs/dms_gateway_en.md) |
| use the admin API | [Graph API](docs/graph_api_en.md), [Trace API](docs/trace_api_en.md) |

## Repository layout (summary)
| Folder | Content |
|---|---|
| `server/` | CAL Server: OWP handling, OMS JSON ⇄ XML with XSD validation, routing, DDS backend, admin API |
| `client/` | asyncio CAL Client |
| `nodes/` | Demo nodes (`node_a`, `node_b`, `node_dms`) |
| `dms/`, `idl/`, `native/` | DMS over-the-air gateway, IDL, EXI codec |
| `config/` | Server configuration (Network Configuration) and the official harness config |
| `schema/` | Copy of the A-GRA 6.0a XSDs |
| `tools/`, `scripts/` | Command-line tools, setup and test scripts |
| `tests/` | Automated tests |
| `docs/` | Detailed documents and conformance evidence |

The role of each file is in [the guide's repository layout](docs/guide_en.md#repository-layout).
