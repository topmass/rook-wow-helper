from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin"))
import rwh_flk_mcp as mcp


def request(method, id=None, **params):
    body = {"jsonrpc": "2.0", "method": method, "params": params}
    if id is not None:
        body["id"] = id
    return json.dumps(body).encode()


class Mcp(unittest.TestCase):
    def test_fallback_methods_and_framing(self):
        call = request("tools/call", 3, name="character")
        reader = BytesIO(request("initialize", 1, protocolVersion="2025-06-18") + b"\n" +
                         request("notifications/initialized") + b"\n" + request("tools/list", 2) + b"\n" +
                         f"Content-Length: {len(call)}\r\nContent-Type: application/json\r\n\r\n".encode() + call)
        writer = BytesIO()
        mcp.fallback(reader, writer, "Missing Node.js.")
        init, listing, framed = writer.getvalue().split(b"\n", 2)
        self.assertEqual(json.loads(init)["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(json.loads(listing)["result"]["tools"][0]["name"], "character")
        header, body = framed.split(b"\r\n\r\n", 1)
        self.assertEqual(int(header.split(b": ")[1]), len(body))
        status = json.loads(body)["result"]["structuredContent"]
        self.assertEqual(status["message"], "Missing Node.js.")
        self.assertIn("Ask the player", status["setup"])

    def test_invalid_json_and_unknown_tool_keep_stdio_open(self):
        writer = BytesIO()
        mcp.fallback(BytesIO(b"{\n" + request("tools/call", 4, name="missing") + b"\n"), writer, "Missing checkout.")
        self.assertEqual([json.loads(line)["error"]["code"] for line in writer.getvalue().splitlines()], [-32700, -32602])

    def test_real_server_exec_receives_local_config(self):
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch)
            game = folder / "game"
            server = folder / "server/local-mcp.mjs"
            sdk = folder / "node_modules/@modelcontextprotocol/sdk/package.json"
            for path in (server, sdk):
                path.parent.mkdir(parents=True)
                path.touch()
            with patch.object(mcp.foreverlink, "directory", return_value=folder), \
                    patch.object(mcp.rwh_game, "find_game", return_value=game), \
                    patch.object(mcp.shutil, "which", return_value="/usr/bin/node"), \
                    patch.object(mcp.os, "execv", side_effect=SystemExit) as execv, self.assertRaises(SystemExit):
                mcp.main()
            config = folder / mcp.foreverlink.CONFIG
            execv.assert_called_once_with("/usr/bin/node", ["/usr/bin/node", str(server), "--config", str(config)])
            self.assertEqual(json.loads(config.read_text()), {"mode": "local", "wow_dir": str(game)})
