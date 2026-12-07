# Running and monitoring

> 한국어(메인): [running.md](running.md) · [README](../README_en.md)

## Demos
```
uv run python tools/run_demo.py              # 1 server, local routing
uv run python tools/run_demo.py --dds        # 2 servers bridged by DDS; prints the cross-server graph
uv run python tools/run_demo.py --dds --live # keep running and open the live monitor (Ctrl+C to stop)
```
* The one-server demo ends by printing `commands accepted: 6/6` and the RTT (command → status round trip).
* Logs are kept in `lacal_demo` under the temp folder.

## Manual run (three terminals)
```
uv run python -m server --config config/server_a.yaml
uv run python nodes/node_b.py
uv run python nodes/node_a.py --count 5 --linger 30
uv run python tools/lacal_cli.py graph            # while node_a lingers; --dot for Graphviz
```
| Server | OWP | Admin |
|---|---|---|
| A (`config/server_a.yaml`, `server_a_dds.yaml`) | 8765 | 8766 |
| B (`config/server_b_dds.yaml`) | 8775 | 8776 |

* Real over-the-air hop: run `node_dms` from [DMS over-the-air](dms_gateway_en.md) instead of `node_b` (the DMS mock).

## Live monitoring
* **Recording:** every routing step (PUB, MSG delivery, DDS out/in, errors, connect/subscribe) is kept as a timestamped trace event.
* **Web:** `http://127.0.0.1:8766/monitor` shows a sequence-style timeline, per-message rate, interval and jitter, and command→status RTT. Add `?admin=http://127.0.0.1:8766,http://127.0.0.1:8776` to merge both servers.
* **Terminal:** `uv run python tools/lacal_cli.py --admin http://127.0.0.1:8766 trace`
* The event format is described in the [Trace API](trace_api_en.md).

## Graph and command-line tools
* Pub/sub graph: `uv run python tools/lacal_cli.py graph [--dot]`, web `http://127.0.0.1:8766/graph`. Format in the [Graph API](graph_api_en.md).
* `tools/lacal_cli.py` commands: `graph`, `service list`, `topic list/info/hz/echo`, `events`, `trace`, `pub`
* Peek at messages: `uv run python tools/lacal_cli.py topic echo --topic ms.dms`
* Type OWP by hand: `websocat --protocol owp ws://127.0.0.1:8765`, then `INIT {...}`, `SUB`, `PUB`
* Minimal valid message: `uv run python tools/json_skeleton.py <message name> --check`

## Official LA-CAL harness
* Open Arsenal's la-cal-harness checks from outside the server whether it follows the specification.
* How to run it and the latest results: sections 6 and 7 of the [Conformance statement](compliance_en.md)
