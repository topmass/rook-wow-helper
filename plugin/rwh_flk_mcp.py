"""Start ForeverLink's local MCP or answer with its installation command."""
import json
import os
import shutil
import sys

import rwh_foreverlink as foreverlink
import rwh_game

SETUP = "Run relay.py wowhelp-setup. Ask the player before running relay.py wowhelp-setup get foreverlink."
TOOL = {"name": "character", "description": "Show how to install the ForeverLink live tools.",
        "inputSchema": {"type": "object"}, "annotations": {"readOnlyHint": True}}
VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
ERRORS = {-32700: "Parse error", -32600: "Invalid request", -32601: "Method not found", -32602: "Invalid params"}


def answer(request, status):
    if not (isinstance(request, dict) and request.get("jsonrpc") == "2.0" and
            isinstance(request.get("method"), str)):
        return -32600
    if "id" not in request:
        return None
    method, params = request["method"], request.get("params", {})
    if not isinstance(params, dict):
        return -32602
    if method == "initialize":
        version = params.get("protocolVersion")
        return {"protocolVersion": version if version in VERSIONS else VERSIONS[-1],
                "serverInfo": {"name": "foreverlink", "version": "0.2.0"},
                "capabilities": {"tools": {}}, "instructions": SETUP}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "tools/call":
        if params.get("name") != "character":
            return -32602
        return {"content": [{"type": "text", "text": json.dumps(status)}], "structuredContent": status}
    return -32601


def fallback(source, sink, message):
    status = {"status": "setup required", "message": message, "setup": SETUP}
    while line := source.readline():
        if not line.strip():
            continue
        framed = line.lower().startswith(b"content-length:")
        if framed:
            try:
                size = int(line.split(b":", 1)[1])
            except ValueError:
                size = 0
            while (header := source.readline()) and header.strip():
                pass
            body = bytearray()
            while len(body) < size and (chunk := source.read(min(65536, size - len(body)))):
                body.extend(chunk)
            line = body
        request = None
        try:
            request = json.loads(line)
        except (ValueError, RecursionError):
            result = -32700
        else:
            result = answer(request, status)
        if result is None:
            continue
        request_id = request.get("id") if result != -32600 and isinstance(request, dict) else None
        reply = {"jsonrpc": "2.0", "id": request_id if type(request_id) in (str, int) else None}
        if isinstance(result, int):
            reply["error"] = {"code": result, "message": ERRORS[result]}
        else:
            reply["result"] = result
        data = json.dumps(reply).encode()
        sink.write(f"Content-Length: {len(data)}\r\n\r\n".encode() + data if framed else data + b"\n")
        sink.flush()


def main():
    reason = "ForeverLink or its npm dependencies are missing."
    try:
        folder = foreverlink.directory()
        if not (node := shutil.which("node")):
            reason = "Node.js is missing. Install Node.js and npm to use ForeverLink's MCP tools."
        elif server := foreverlink.mcp_path(folder):
            config = foreverlink.ensure_config(folder, rwh_game.find_game())
            os.execv(node, [node, str(server), "--config", str(config)])
    except (OSError, ValueError, RuntimeError):
        reason = "ForeverLink could not start. Check its local configuration."
    try:
        fallback(sys.stdin.buffer, sys.stdout.buffer, reason)
    except BrokenPipeError:
        pass


if __name__ == "__main__":
    main()
