# agra_lacal: a Python server that carries A-GRA messages over OMS LA-CAL

> 한국어(메인): [README.md](README.md)

## What this repository is
* A Python program that actually exchanges **A-GRA 6.0a** messages (an open standard for the messages exchanged by aircraft mission software) between programs.
* Programs connect through **OMS LA-CAL** (Language-Agnostic CAL, OMSC-SPC-013 RevB): any language reaches the message bus (CAL Server) over WebSocket and OMS JSON.
* CAL Servers are linked with **Cyclone DDS**. Two demo nodes exchange the MS-interface DMS Minimum Message Set (MMS).

```
node_a (MA, "ma_core") ──WS "owp" + OMS JSON──► CAL Server A ══ Cyclone DDS ══ CAL Server B ◄──WS── node_b (DMS mock, "ms_dms")
```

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
