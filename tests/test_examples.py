"""examples/hello_node.py against a test server, the copy of it in docs/node_guide*.md,
and the client/ package working without the rest of the repository."""
import importlib.util
import re
import shutil
import subprocess
import sys
from pathlib import Path

from helpers import start_server

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "hello_node.py"


def load_example():
    spec = importlib.util.spec_from_file_location("hello_node", EXAMPLE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_hello_node_round_trip(agra_codec, capsys):
    srv = await start_server(agra_codec)
    try:
        received = await load_example().run(f"ws://127.0.0.1:{srv.port}", "svc_a", topic="t.hello")
    finally:
        await srv.stop()
    assert received == ["MA_MessagingSubscriptionStatus"]
    assert "connected, system" in capsys.readouterr().out


def test_node_guides_show_the_example_file():
    code = EXAMPLE.read_text(encoding="utf-8").replace("\r\n", "\n").strip()
    for doc in ("node_guide.md", "node_guide_en.md"):
        text = (ROOT / "docs" / doc).read_text(encoding="utf-8").replace("\r\n", "\n")
        blocks = [b.strip() for b in re.findall(r"```python\n(.*?)```", text, re.S)]
        assert code in blocks, f"{doc}: python block differs from examples/hello_node.py"


def test_client_folder_works_on_its_own(tmp_path):
    shutil.copytree(ROOT / "client", tmp_path / "client", ignore=shutil.ignore_patterns("__pycache__"))
    probe = (
        "import sys; sys.path.insert(0, '.')\n"
        "import client, client.lacal_client, client.owp, client.messages\n"
        "assert not any(m == 'server' or m.startswith(('server.', 'nodes', 'common')) for m in sys.modules), "
        "sorted(m for m in sys.modules if m.startswith(('server', 'nodes', 'common')))\n"
        "m = client.uci_message('X', 'u', {})\n"
        "assert m['X']['MessageHeader']['SystemID'] == {'UUID': 'u'}\n"
        "print('ok')\n")
    # -I: ignore PYTHONPATH and the script directory, so only the copied folder is importable
    out = subprocess.run([sys.executable, "-I", "-c", probe], cwd=tmp_path,
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "ok"
