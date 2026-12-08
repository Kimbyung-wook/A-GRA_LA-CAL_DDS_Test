# Writing a node: attaching your own service to the LA-CAL server

> 한국어(메인): [node_guide.md](node_guide.md) · [README](../README_en.md)

**Register the service in the server config, then `INIT` → `SUB`/`PUB` over WebSocket (`owp`) to exchange A-GRA messages as OMS JSON. Any language works**

```mermaid
flowchart LR
    S1["1 Get and run the server<br/>uv sync"] --> S2["2 Register the service<br/>config/*.yaml services"]
    S2 --> S3["3 Build messages<br/>json_skeleton.py"]
    S3 --> S4["4 Write the node<br/>Python LaCalClient<br/>or WebSocket owp"]
    S4 --> S5["5 Check<br/>graph · topic echo"]
```

| Step | Action | Result |
|---|---|---|
| 1 | Clone, `uv sync`, start the server | Listening on `ws://<host>:8765` |
| 2 | Add a service name and UUID under `services:` in the server config, restart the server | `INIT` accepted |
| 3 | Generate a minimal JSON for each message to send | Skeleton that passes XSD validation |
| 4 | Write the node: connect → subscribe → publish | Messages flow |
| 5 | Check with the graph and topic contents | Service and topic links confirmed |

## 1. Getting and running the server
- Prerequisite: only [uv](https://docs.astral.sh/uv/) (uv fetches Python 3.12.10)
```
git clone https://github.com/Kimbyung-wook/agra_lacal.git
cd agra_lacal
uv sync
uv run python -m server --config config/server_a.yaml
```
- Folders needed for the server alone: `server/`, `schema/`, `config/`. A Python node adds only `client/`
- No EXI codec build needed (DMS over-the-air link only). With `scripts/setup.ps1`, pass `-SkipExi`
- For nodes on another PC
  - Set `listen.host` in the config to `0.0.0.0` (or the server PC's address)
  - Allow the OWP port (default 8765) through the firewall
- Two or more servers (DDS link): [Running and monitoring](running_en.md)

## 2. Registering the service
- Server accepts only `service_id`s in its config (`accept_unknown_services: false`). Otherwise `-ERR Unsupported-Service`
- Add under `services:` in the server config (e.g. `config/server_a.yaml`), then restart the server
```yaml
services:
  my_node:                                   # INIT service_id
    service: 2f6c1a8e-0000-4000-8000-000000000001   # new UUID: uv run python -c "import uuid; print(uuid.uuid4())"
    declared:                                # optional: for the graph's "declared vs observed" view
      pub: [MA_MessagingSubscriptionStatus@test.hello]
      sub: [MA_MessagingSubscriptionStatus@test.hello]
```
- Topic rules (same config file)

| Setting | Meaning | When violated |
|---|---|---|
| `allowed_topics` | Usable topic patterns (e.g. `ms.*`, `ma.*`, `test.*`) | `-ERR Illegal-State topic ... is not allowed` |
| `topic_messages` | Allowed messages per topic. Topics not listed accept any message | `-ERR Illegal-State ... is not allowed on topic ...` |

- For a quick test, the registered `test_client` service and `test.*` topics work as is

## 3. Building messages
- Minimal valid JSON: `uv run python tools/json_skeleton.py <message name> --check`
- Format: top-level key is the message name (XSD global element), value is OMS JSON
- Header common to every A-GRA message

| Field | Value |
|---|---|
| `SecurityInformation` | e.g. `{"Classification": "U", "OwnerProducer": [{"GovernmentIdentifier": "USA"}]}` |
| `MessageHeader.SystemID.UUID` | `uuids.system` from `INFO` (Python: `client.system_uuid`) |
| `MessageHeader.Timestamp` | UTC ISO 8601 (e.g. `2026-12-08T00:00:00.000000Z`) |
| `MessageHeader.SchemaVersion` | `006.0.ASK` |
| `MessageHeader.Mode` | e.g. `LIVE` |
| `MessageData` | Message body |

- Python: `uci_message(name, system_uuid, MessageData)` from `client` fills in the header
- Server validates every `PUB` against the XSD. Violations: `-ERR Invalid-Message` (with the location)
- No QoS to set: the server derives it from XSD annotations (`UCI_PRIMITIVE`)

## 4. Writing the node

### Python (`client/`)
- Example: [`examples/hello_node.py`](../examples/hello_node.py). With a server running, from the repository root: `uv run python examples/hello_node.py`
  - Options: `--url` (default `ws://127.0.0.1:8765`), `--service` (default `test_client`)
  - Automated test (`tests/test_examples.py`) runs it against a test server and checks that the code below matches the file
```python
"""hello_node: minimal LA-CAL node. Publishes one message on a topic and receives it back.

Run from the repository root while a CAL Server is running:
    uv run python examples/hello_node.py [--url ws://127.0.0.1:8765] [--service test_client]
"""
import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # folder that contains client/

from client import LaCalClient, uci_message  # noqa: E402

TOPIC = "test.hello"                        # must match allowed_topics in the server config
MESSAGE = "MA_MessagingSubscriptionStatus"  # any A-GRA message allowed on the topic


async def run(url: str, service: str, topic: str = TOPIC) -> list[str]:
    received: list[str] = []
    got = asyncio.Event()

    def on_message(name: str, msg: dict) -> None:
        print("received", name)
        received.append(name)
        got.set()

    async with LaCalClient(url, service) as client:  # service must be listed under services:
        print("connected, system", client.system_uuid)
        await client.subscribe(MESSAGE, topic, on_message)
        await client.publish(topic, uci_message(MESSAGE, client.system_uuid, {}))
        await asyncio.wait_for(got.wait(), timeout=5)
    return received


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="ws://127.0.0.1:8765")
    ap.add_argument("--service", default="test_client")
    args = ap.parse_args()
    asyncio.run(run(args.url, args.service))


if __name__ == "__main__":
    main()
```
- Expected output: `connected, system 8159a223-...` then `received MA_MessagingSubscriptionStatus`
- Using it in another repository: copy only the `client/` folder (4 files) and install `websockets`. No server code needed (checked by an automated test)

| API | Behaviour |
|---|---|
| `LaCalClient(url, service_id, verbose=True)` | Connection settings. `async with` calls `connect()` and `close()` |
| `await subscribe(message name, topic, callback, group=None)` | Subscribes, returns the subscription ID. Callback `(message name, OMS JSON dict)`, plain or `async` |
| `await publish(topic, message dict)` | Publishes |
| `await unsubscribe(subscription ID)` | Unsubscribes |
| `system_uuid`, `service_uuid`, `info` | Values the server sent in `INFO` |
| `uci_message(name, system_uuid, MessageData)` | Message with the common header filled in (`client/messages.py`) |
| `CalError(code, detail)` | Raised by the failing call with `verbose=True`; collected in `client.errors` with `False` |

- Larger examples: `nodes/node_a.py` (publishes commands, subscribes to status), `nodes/node_b.py` (handles commands, publishes periodically)

### Other languages (plain WebSocket)
- WebSocket connection, subprotocol `owp`, one operation per text frame
- First operation must be `INIT`. The last field (JSON) is the rest of the frame

| Direction | Frame | Meaning |
|---|---|---|
| node → server | `INIT {"versions":["1.0"],"schema":"006.0.ASK","service_id":"<name>","verbose":true}` | Connect |
| node → server | `SUB <sub ID> <message name> <topic> [group]` | Subscribe |
| node → server | `UNSUB <sub ID>` | Unsubscribe |
| node → server | `PUB <topic> <OMS JSON>` | Publish |
| server → node | `+OK` / `-ERR <code> <detail>` | Operation result (one per operation, in order, with `verbose:true`) |
| server → node | `INFO {...}` | Server ID, `uuids.system`, `uuids.service`, ... |
| server → node | `MSG <sub ID> <OMS JSON>` | Subscribed message delivered |

- Captured exchange (`>>` node, `<<` server, JSON shortened)
```
>> INIT {"versions":["1.0"],"schema":"006.0.ASK","service_id":"test_client","verbose":true}
<< +OK
<< INFO {"version":"1.0","server_id":"calsrv-a","uuids":{"system":"8159a223-...","service":"8692549c-..."},...}
>> SUB s1 MA_MessagingSubscriptionStatus test.hello
<< +OK
>> PUB test.hello {"MA_MessagingSubscriptionStatus":{"SecurityInformation":{...},"MessageHeader":{...},"MessageData":{}}}
<< MSG s1 {"MA_MessagingSubscriptionStatus":{...}}
<< +OK
```
- By hand: `websocat --protocol owp ws://127.0.0.1:8765`, then type the frames above
- Spec interpretation and per-hop formats: [Protocol and wire formats](protocol_en.md)

## 5. Checking
| What | How |
|---|---|
| Service and topic links | `uv run python tools/lacal_cli.py graph`, web `http://127.0.0.1:8766/graph` |
| Message contents on a topic | `uv run python tools/lacal_cli.py topic echo --topic test.hello` |
| Per-message latency | `http://127.0.0.1:8766/monitor` |
| Management APIs directly | [Graph API](graph_api_en.md), [Trace API](trace_api_en.md) |

## Errors and fixes
| Response | Cause | Fix |
|---|---|---|
| `-ERR Unsupported-Service <name>` | `service_id` not under `services:` | Register (step 2), restart the server |
| `-ERR Unsupported-Schema` / `Unsupported-Version` | `schema` or `versions` in `INIT` differ from the server | `"006.0.ASK"`, `["1.0"]` |
| `-ERR Illegal-State topic ... is not allowed` | Topic outside `allowed_topics` | Rename the topic or extend the config |
| `-ERR Illegal-State ... is not allowed on topic ...` | Message not in the `topic_messages` list of that topic | Use another topic or extend the list |
| `-ERR Illegal-State` (INIT) | First operation not `INIT`, or `INIT` twice | Exactly one `INIT` right after connecting |
| `-ERR Invalid-Message ...` | XSD violation (missing required member, ...) | Regenerate with `json_skeleton.py --check` |
| `-ERR Illegal-Argument` | Malformed frame (field count, JSON, disallowed characters in names) | Check against the frame table |
| `-ERR Illegal-Operation` | Unknown operation | Only `INIT`, `SUB`, `UNSUB`, `PUB` |
| Connection fails | Server not running, `listen.host` is `127.0.0.1` but connecting from another PC, firewall | Recheck step 1 |
