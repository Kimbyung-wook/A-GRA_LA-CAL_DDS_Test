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
