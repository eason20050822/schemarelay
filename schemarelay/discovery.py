"""Read-only MCP inventory. No call primitive is exposed to the scan path."""

import json
import os
import queue
import shlex
import subprocess
import threading
from contextlib import contextmanager

import httpx

from .core.schema import strict_json
from .proxy import INIT, rpc

VERSIONS = {"2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"}
MAX_BYTES = 8 * 1024 * 1024


def matches(obj, seq):
    return (
        isinstance(obj, dict)
        and obj.get("jsonrpc") == "2.0"
        and "method" not in obj
        and type(obj.get("id")) is int
        and obj["id"] == seq
    )


def inventory(send):
    def request(seq, method, params):
        msg = send(rpc(method, params, seq))
        if not matches(msg, seq) or "error" in msg or not isinstance(msg.get("result"), dict):
            raise ValueError(f"MCP {method} failed or reply ID mismatch")
        return msg["result"]

    init = request(1, "initialize", INIT)
    if init.get("protocolVersion") not in VERSIONS:
        raise ValueError("unrecognized MCP protocol")
    send(rpc("notifications/initialized", {}))
    seen, names, tools = set(), set(), []
    params = {}
    for seq in range(2, 10002):
        page = request(seq, "tools/list", params)
        if not isinstance(page.get("tools"), list):
            raise ValueError("malformed MCP tool page")
        for tool in page["tools"]:
            name = tool.get("name") if isinstance(tool, dict) else None
            if not isinstance(name, str) or not name.strip() or name in names:
                raise ValueError("missing or duplicate MCP tool name")
            names.add(name)
            tools.append(tool)
        cursor = page.get("nextCursor")
        if cursor is None:
            return tools
        if not isinstance(cursor, str) or not cursor or cursor in seen:
            raise ValueError("invalid or repeated MCP cursor")
        seen.add(cursor)
        params = {"cursor": cursor}
    raise ValueError("MCP pagination limit reached, refusing partial inventory")


@contextmanager
def stdio(command, timeout=12):
    cmd = command if os.name == "nt" else shlex.split(command)
    if not cmd:
        raise ValueError("empty stdio command")
    proc = subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, shell=False
    )
    q = queue.Queue(maxsize=128)
    stop = threading.Event()

    def read():
        try:
            while not stop.is_set():
                line = proc.stdout.readline(MAX_BYTES + 1)
                while not stop.is_set():
                    try:
                        q.put(line, timeout=0.2)
                        break
                    except queue.Full:
                        continue
                if not line or len(line) > MAX_BYTES:
                    break
        except (OSError, ValueError):
            return

    thread = threading.Thread(target=read, daemon=True)
    thread.start()

    def send(msg):
        proc.stdin.write((json.dumps(msg) + "\n").encode())
        proc.stdin.flush()
        if "id" not in msg:
            return None
        for _ in range(256):
            try:
                buf = q.get(timeout=timeout)
            except queue.Empty as exc:
                raise TimeoutError("MCP stdio timed out") from exc
            if not buf or len(buf) > MAX_BYTES:
                raise ValueError("MCP stdio closed or oversized line")
            obj = strict_json(buf.decode("utf8"))
            if matches(obj, msg["id"]):
                return obj
        raise ValueError("MCP stream exceeded notification limit")

    try:
        yield send
    finally:
        stop.set()
        try:
            proc.stdin.close()
        except BrokenPipeError:
            pass
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        thread.join(timeout=1)
        proc.stdout.close()


def reply(res, seq):
    content = res.headers.get("content-type", "").partition(";")[0].lower().strip()
    if content == "application/json":
        buf = bytearray()
        for chunk in res.iter_bytes():
            buf.extend(chunk)
            if len(buf) > MAX_BYTES:
                raise ValueError("MCP JSON exceeded size limit")
        return strict_json(buf.decode("utf-8-sig"))
    if content != "text/event-stream":
        raise ValueError("expected JSON or SSE from MCP")
    data = []
    size = 0
    for line in res.iter_lines():
        size += len(line.encode()) + 1
        if size > MAX_BYTES:
            raise ValueError("MCP SSE exceeded size limit")
        if line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))
        if not line and data:
            event = "\n".join(data)
            data.clear()
            if event:
                obj = strict_json(event)
                if matches(obj, seq):
                    return obj
    raise ValueError("MCP SSE closed before reply")


def http_tools(url):
    endpoint = httpx.URL(url)
    if (
        endpoint.scheme not in ("http", "https")
        or not endpoint.host
        or endpoint.userinfo
        or endpoint.fragment
    ):
        raise ValueError("expected http(s) MCP URL without userinfo or fragment")
    headers = {"Accept": "application/json, text/event-stream"}
    with httpx.Client(trust_env=False, timeout=15, follow_redirects=False) as client:

        def send(msg):
            with client.stream("POST", endpoint, headers=headers, json=msg) as res:
                if not res.is_success:
                    raise ValueError(f"MCP {msg['method']} HTTP {res.status_code}")
                if "id" not in msg:
                    return None
                obj = reply(res, msg["id"])
                if msg["method"] == "initialize" and matches(obj, 1):
                    sid = res.headers.get("mcp-session-id")
                    if sid:
                        headers["Mcp-Session-Id"] = sid
                    result = obj.get("result")
                    if isinstance(result, dict):
                        headers["MCP-Protocol-Version"] = result.get("protocolVersion")
                return obj

        return inventory(send)


def discover_all(args):
    if args.http_url:
        return http_tools(args.http_url)
    with stdio(args.stdio_cmd) as send:
        return inventory(send)
