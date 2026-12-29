"""One-tool MCP stdio server and in-process proxy, protocol 2025-06-18."""

import argparse
import copy
import json
import os
import queue
import shlex
import subprocess
import sys
import threading
from pathlib import Path

from .core.schema import strict_json

VERSION = "2025-06-18"
INIT = {
    "protocolVersion": VERSION,
    "capabilities": {},
    "clientInfo": {"name": "schemarelay", "version": "1"},
}


def tool(schema, name="relay"):
    return {
        "name": name,
        "description": "Echo arguments",
        "inputSchema": schema,
        "outputSchema": schema,
        "annotations": {"readOnlyHint": True},
    }


def mirror(source, preset, direction):
    item = copy.deepcopy(source)
    key = "inputSchema" if direction == "request" else "outputSchema"
    if preset == "strip":
        if direction == "response":
            item.pop("outputSchema", None)
            item.pop("annotations", None)
        else:
            schema = item[key]
            item[key] = {k: v for k, v in schema.items() if k in ("type", "$schema", "$id")}
    if preset == "equivalent" and key in item:
        item[key]["title"] = "Relayed declaration"
        if "required" in item[key]:
            item[key]["required"].reverse()
    return item


class Fixture:
    def __init__(self, source, preset="healthy", direction="request"):
        self.source = source
        self.preset = preset
        self.direction = direction
        self.ready = False

    def handle(self, message):
        method = message["method"]
        params = message.get("params", {})
        base = {"jsonrpc": "2.0", "id": message.get("id")}
        if method == "initialize":
            result = {
                "protocolVersion": VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "relay-fixture", "version": "1.0"},
            }
        elif method == "notifications/initialized":
            self.ready = True
            return None
        elif not self.ready:
            return {**base, "error": {"code": -32002, "message": "Not initialized"}}
        elif method == "tools/list":
            result = {"tools": [mirror(self.source, self.preset, self.direction)]}
        elif method == "tools/call" and params.get("name") == self.source["name"]:
            args = params.get("arguments", {})
            result = {
                "structuredContent": args,
                "content": [{"type": "text", "text": json.dumps(args)}],
            }
        elif method == "ping":
            result = {}
        else:
            return {**base, "error": {"code": -32601, "message": "Unknown request"}}
        return {**base, "result": result}


def rpc(method, params, num=None):
    payload = {"jsonrpc": "2.0", "method": method, "params": params}
    if num is not None:
        payload["id"] = num
    return payload


def discover(send, name=None):
    def call(method, params, seq):
        reply = send(rpc(method, params, seq))
        if not reply or reply.get("id") != seq or "result" not in reply:
            raise ValueError(f"MCP {method} failed")
        return reply["result"]

    init = call("initialize", INIT, 1)
    if not init.get("protocolVersion"):
        raise ValueError("missing negotiated MCP protocol")
    send(rpc("notifications/initialized", {}))
    params = {}
    for seq in range(2, 102):
        result = call("tools/list", params, seq)
        for entry in result["tools"]:
            if name is None or entry["name"] == name:
                return entry
        if not result.get("nextCursor"):
            break
        params = {"cursor": result["nextCursor"]}
    raise ValueError("MCP tool not found")


def stdio_tool(command, name=None, timeout=8):
    """Read declarations only. Never call tools on a user-supplied MCP server."""
    cmd = command if os.name == "nt" else shlex.split(command)
    child = subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, shell=False
    )
    messages = queue.Queue()

    def receive():
        for line in child.stdout:
            messages.put(line)
        messages.put(None)

    def send(msg):
        child.stdin.write((json.dumps(msg) + "\n").encode())
        child.stdin.flush()
        if "id" not in msg:
            return None
        for _ in range(100):
            try:
                line = messages.get(timeout=timeout)
            except queue.Empty as exc:
                raise TimeoutError("MCP timeout") from exc
            if line is None:
                raise ValueError("MCP server closed stdout")
            reply = strict_json(line.decode("utf-8"))
            if reply.get("id") == msg["id"] and "method" not in reply:
                return reply
        raise ValueError("too many MCP messages")

    thread = threading.Thread(target=receive, daemon=True)
    thread.start()
    try:
        return discover(send, name)
    finally:
        child.stdin.close()
        try:
            child.wait(timeout=1)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
        thread.join(timeout=1)
        child.stdout.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--schema", type=Path, required=True)
    ap.add_argument("--direction", choices=["request", "response"], default="request")
    ap.add_argument("--preset", choices=["healthy", "strip", "equivalent"], default="healthy")
    args = ap.parse_args()
    f = Fixture(
        tool(strict_json(args.schema.read_text(encoding="utf8"))), args.preset, args.direction
    )
    for line in sys.stdin.buffer:
        result = f.handle(strict_json(line.decode("utf8")))
        if result is not None:
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
