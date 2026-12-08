# Trace API (live message timing)

> 한국어(메인): [trace_api.md](trace_api.md)

- **Recorded:** one **trace event** per routing step on every CAL Server (millisecond timestamp)
- **Used by:** the live monitor page, the `lacal trace` command, your own tools
- **Served on:** the admin port (default `8766`)

## Viewing
| How | What |
|---|---|
| `http://127.0.0.1:8766/monitor` | Live web monitor: sequence-style timeline, per-message timing, command→status RTT, event details |
| `.../monitor?admin=http://127.0.0.1:8766,http://127.0.0.1:8776` | Several CAL Servers merged into one timeline (DDS hops between servers visible) |
| `uv run python tools/lacal_cli.py --admin http://127.0.0.1:8766 trace` | One line per event in the terminal (`--kinds`, `--filter`, `--backlog`) |
| `uv run python tools/run_demo.py --dds --live` | Two servers + two nodes running continuously, monitor opened |

## Endpoints
| Method | Path | Returns |
|---|---|---|
| WS | `/trace/events?since=<seq>` | `{"kind":"hello","server_id":…}` → backlog with `seq > since` → live events |
| GET | `/trace` | Backlog: last 2000 events of this server (JSON array) |
| GET | `/monitor` | Monitor page |

## Event
- Common fields: `seq` (per server, increasing), `t` (epoch seconds, sub-millisecond resolution), `server_id`, `kind`
- Other fields: depend on the kind

| `kind` | When | Extra fields |
|---|---|---|
| `connect` | Client finished `INIT` | `node_id`, `service`, `remote_addr` |
| `disconnect` | Connection closed | `node_id`, `service` |
| `sub` / `unsub` | `SUB` / `UNSUB` accepted | `service`, `topic`, `message`, `sub_id`, `group` |
| `pub` | `PUB` accepted (after OMS JSON→XML→XSD validation) | `service`, `topic`, `message`, `bytes`, `summary`, `validate_ms` |
| `deliver` | `MSG` queued for a subscriber | `service`, `topic`, `message`, `sub_id`, `group`, `bytes`, `origin` (publishing service or remote server id) |
| `drop` | `MSG` dropped, client outbound queue full | same as `deliver` |
| `dds_out` | Envelope written to DDS | `service`, `topic`, `message`, `bytes`, `qos` (`RELIABLE`/`BEST_EFFORT`) |
| `dds_in` | Envelope arrived from another server | `topic`, `message`, `bytes`, `qos`, `from_server`, `from_service_uuid`, `summary` |
| `err` | `-ERR` returned | `service`, `op`, `code`, `detail` |

`summary`: message digest; only the fields present in the message
- `id_field`/`id`: first found of CommandID, RxDataPayloadID, SystemID, RequestID
- `CommandState`, `CommandProcessingState`, `MessageType`, `SystemState`, `DestinationRouting`
- `header_ts`: MessageHeader.Timestamp

## Timing figures in the monitor
| Figure | Meaning |
|---|---|
| **Δ ms** | Time since the previous visible row |
| **Hz** | Publications of that message by that publisher (last 5 s) |
| **Mean Δ / jitter** | Mean / standard deviation of the last 50 publication intervals |
| **Command → status RTT** | `pub` of a `…Command` → `pub` of the `…CommandStatus` with the same CommandID |
| **DDS hop** | ms on a `dds_in` row = arrival time − matching `pub` time on the other server |

- RTT: both measured where published → on two servers, includes the DDS hop in both directions
- DDS hop: shown only when both servers are monitored; comparable only on the same host or with synchronised clocks
- Monitors falling behind lose events (bounded queues) → re-read the server backlog with `GET /trace` or `?since=`
