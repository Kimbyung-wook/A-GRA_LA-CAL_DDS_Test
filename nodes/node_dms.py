"""DMS gateway service (CAL Client, service "ms_dms") bridging LA-CAL to DDS over the air (ICD 8.2.5).

Needs the EXI codec: uv run python tools/build_exi.py
Run one per system, with a distinct --system-id when several run against servers sharing a SystemID.
"""
import argparse
import asyncio
import contextlib
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from client.lacal_client import LaCalClient  # noqa: E402
from dms.exi import ExiCodec  # noqa: E402
from dms.exi_worker import IsolatedExiDecoder  # noqa: E402
from dms.gateway import DmsGateway, discovery_config  # noqa: E402
from server.omsjson import OmsJsonCodec  # noqa: E402


async def run(args) -> None:
    codec = OmsJsonCodec()
    with contextlib.ExitStack() as stack:
        exi = stack.enter_context(ExiCodec())
        rx_decoder = None
        if not args.in_process_decode:
            rx_decoder = stack.enter_context(IsolatedExiDecoder(memory_limit=args.decoder_memory_mib << 20))
            logging.getLogger("node_dms").info("over-the-air decoding in worker pid %s, memory limit %s bytes",
                                               rx_decoder.info.get("pid"), rx_decoder.info.get("memory_limit"))
        async with LaCalClient(args.url, args.service) as client:
            gateway = DmsGateway(client, codec, exi, args.topic, domain=args.domain, system_uuid=args.system_id,
                                 dds_config=discovery_config(args.peer, args.transport), rx_decoder=rx_decoder)
            await gateway.start()
            try:
                await asyncio.Event().wait()
            finally:
                await gateway.stop()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="ws://127.0.0.1:8765")
    ap.add_argument("--service", default="ms_dms")
    ap.add_argument("--topic", default="ms.dms", help="CAL topic shared with MA")
    ap.add_argument("--domain", type=int, default=0, help="DDS domain of the over-the-air network")
    ap.add_argument("--system-id", help="SystemID UUID (default: the CAL Server's)")
    ap.add_argument("--peer", action="append", help="static discovery peer address, repeatable; disables multicast")
    ap.add_argument("--transport", default="udp", choices=["udp", "tcp"])
    ap.add_argument("--in-process-decode", action="store_true",
                    help="decode over-the-air EXI in this process instead of the memory-capped worker")
    ap.add_argument("--decoder-memory-mib", type=int, default=1024, help="memory limit of the decoder worker")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
