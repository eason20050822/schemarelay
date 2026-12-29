"""Local read-only, paginated MCP fixture. Run from the repository root."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

VERSION = "2025-06-18"
SAFE = {"type": "object", "properties": {"name": {"type": "string"}}, "additionalProperties": False}
TOOLS = [
    {
        "name": "lookup",
        "inputSchema": json.loads(Path(__file__).with_name("lookup.json").read_bytes()),
        "outputSchema": SAFE,
    },
    {
        "name": "batch",
        "inputSchema": {
            "type": "object",
            "properties": {
                "sizes": {
                    "type": "array",
                    "uniqueItems": True,
                    "items": {"type": "integer", "multipleOf": 4},
                }
            },
            "required": ["sizes"],
        },
    },
]


class Inventory(BaseHTTPRequestHandler):
    def respond(self, status, body="", mime="application/json", session=False):
        raw = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(raw)))
        if session:
            self.send_header("Mcp-Session-Id", "fixture-inventory")
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        if self.path != "/mcp":
            return self.respond(404)
        size = int(self.headers.get("Content-Length", 0))
        if not 0 < size < 65536:
            return self.respond(400)
        req = json.loads(self.rfile.read(size))
        method = req["method"]
        if hasattr(self.server, "requests"):
            self.server.requests.append(req)
        if "text/event-stream" not in self.headers.get(
            "Accept", ""
        ) or "application/json" not in self.headers.get("Accept", ""):
            return self.respond(406)
        initial = method == "initialize"
        if not initial and (
            self.headers.get("Mcp-Session-Id") != "fixture-inventory"
            or self.headers.get("MCP-Protocol-Version") != VERSION
        ):
            return self.respond(400)
        if method == "notifications/initialized":
            return self.respond(202)
        if initial:
            result = {
                "protocolVersion": VERSION,
                "serverInfo": {"name": "inventory", "version": "1.0"},
                "capabilities": {"tools": {}},
            }
        elif method == "tools/list":
            cursor = req["params"].get("cursor")
            if cursor not in (None, "next/page"):
                return self.respond(400)
            result = (
                {"tools": TOOLS[1:]} if cursor else {"tools": TOOLS[:1], "nextCursor": "next/page"}
            )
        else:
            return self.respond(405)
        body = json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result})
        if initial:
            return self.respond(200, body, session=True)
        notice = '{"jsonrpc":"2.0","method":"notifications/progress","params":{"progressToken":"list","progress":1}}'
        return self.respond(
            200,
            ": ready\n\ndata: " + notice + "\n\nevent: message\ndata: " + body + "\n\n",
            "text/event-stream",
        )


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Inventory) as server:
        print(
            f"schemarelay scan-mcp --http-url http://127.0.0.1:{server.server_port}/mcp", flush=True
        )
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
