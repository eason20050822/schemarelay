"""Loopback Streamable HTTP and real stdio transports. No business calls."""

import json
import sys
import threading
import xml.etree.ElementTree as ET
from http.server import ThreadingHTTPServer

import httpx
import pytest

from examples.inventory import SAFE, TOOLS, Inventory
from schemarelay.cli import main
from schemarelay.core.schema import issues
from schemarelay.discovery import http_tools, inventory, reply
from schemarelay.scan import candidates, lint, scan


class Handler(Inventory):
    # A deterministic, test-only llama-server stub shares the ephemeral HTTP listener.
    def do_GET(self):
        assert self.path == "/v1/models"
        self.respond(200, '{"data":[{"id":"fixture"}]}')

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            return super().do_POST()
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.completions.append(req)
        self.respond(
            200,
            json.dumps(
                {
                    "model": "fixture",
                    "choices": [{"message": {"content": req["messages"][-1]["content"]}}],
                    "usage": {"prompt_tokens": 6, "completion_tokens": 4, "total_tokens": 10},
                }
            ),
        )


@pytest.fixture
def loopback():
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.requests = []
        server.completions = []
        worker = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        worker.start()
        try:
            yield "http://127.0.0.1:" + str(server.server_port), server
        finally:
            server.shutdown()
            worker.join(timeout=2)


def test_http_inventory(loopback, tmp_path, capsys):
    origin, server = loopback
    assert (
        main(
            [
                "scan-mcp",
                "--http-url",
                origin + "/mcp",
                "--report-html",
                str(tmp_path / "scan.html"),
                "--junit-xml",
                str(tmp_path / "suite.xml"),
                "--github-annotations",
            ]
        )
        == 1
    )
    assert [m["method"] for m in server.requests] == [
        "initialize",
        "notifications/initialized",
        "tools/list",
        "tools/list",
    ]
    assert server.requests[-1]["params"] == {"cursor": "next/page"}
    assert server.completions == []
    stdout = capsys.readouterr().out
    assert "::error title=SchemaRelay contract review::" in stdout
    assert "pattern+length" in stdout and "missing-outputSchema" in stdout
    assert "multipleOf" in stdout and "uniqueItems" in stdout and "additionalProperties" in stdout
    assert "FALSE_ACCEPT" not in stdout
    assert "lookup" in (tmp_path / "scan.html").read_text(encoding="utf8")
    assert ET.parse(tmp_path / "suite.xml").getroot().get("failures") == "2"


def test_explicit_backend_only_probes_inputs(loopback, capsys):
    origin, server = loopback
    assert main(["scan-mcp", "--http-url", origin + "/mcp", "--backend", origin]) == 1
    rows = json.loads(capsys.readouterr().out)
    assert len(rows) == 2 and len(rows[0]["probes"]) == 4
    assert rows[0]["probes"][2]["status"] == "FALSE_ACCEPT"
    assert all(
        t["response_format"]["json_schema"]["schema"] in [tool["inputSchema"] for tool in TOOLS]
        for t in server.completions
    )
    assert not any(req["method"] == "tools/call" for req in server.requests)


def test_stdio_paginated(tmp_path, capsys):
    program = tmp_path / "inventory fixture.py"
    log = tmp_path / "methods.txt"
    program.write_text(
        """import json,sys
for line in sys.stdin:
    r=json.loads(line)
    with open(sys.argv[1],"a") as f:f.write(r["method"]+"\\n")
    if "id" not in r:continue
    if r["method"]=="initialize":
        res={"protocolVersion":"2025-06-18"}
    else:
        item={"type":"object","additionalProperties":False}
        res={"tools":[{"name":str(r["id"]),"inputSchema":item,"outputSchema":item}]}
        if not r["params"]:res["nextCursor"]="2"
    print(json.dumps({"result":res,"jsonrpc":"2.0","id":r["id"]}),flush=True)
""",
        encoding="utf8",
    )
    cmd = f'"{sys.executable}" "{program}" "{log}"'
    assert main(["scan-mcp", "--stdio-cmd", cmd]) == 0
    assert [r["name"] for r in json.loads(capsys.readouterr().out)] == ["2", "3"]
    assert log.read_text().splitlines() == [
        "initialize",
        "notifications/initialized",
        "tools/list",
        "tools/list",
    ]


@pytest.mark.parametrize("problem", ["id", "protocol", "error", "duplicate", "cursor", "missing"])
def test_inventory_fail_closed(problem):
    def send(msg):
        base = {"id": msg.get("id"), "jsonrpc": "2.0"}
        if msg["method"] == "initialize":
            return {
                **base,
                "result": {"protocolVersion": "bad" if problem == "protocol" else "2025-06-18"},
            }
        if "id" not in msg:
            return
        if problem == "error":
            return {**base, "error": {}}
        if problem == "id":
            base["id"] = -1
        name = "x" if problem == "duplicate" else str(msg["id"])
        result = {"tools": [{"name": name}], "nextCursor": "page"}
        if problem == "missing":
            del result["tools"]
        return {**base, "result": result}

    with pytest.raises(ValueError):
        inventory(send)


@pytest.mark.parametrize(
    "mime,text",
    [
        ("text/event-stream", "data: {}\n\n"),
        ("application/json", '{"id":1,"id":2}'),
        ("text/plain", "hi"),
    ],
)
def test_bad_responses(mime, text):
    with pytest.raises(ValueError):
        reply(httpx.Response(200, headers={"Content-Type": mime}, text=text), 2)


def test_invalid_url_and_redirects(loopback):
    with pytest.raises(ValueError):
        http_tools("file:///tmp/example")
    assert main(["scan-mcp", "--http-url", loopback[0] + "/wrong"]) == 3
    with pytest.raises(SystemExit):
        main(["scan-mcp", "--http-url", loopback[0], "--stdio-cmd", "x"])


def test_glob_exports_and_escapes(tmp_path, capsys):
    good = tmp_path / "clean.json"
    good.write_text(json.dumps(SAFE))
    assert main(["lint-schema", str(good)]) == 0
    capsys.readouterr()
    dirty = {
        "type": "object",
        "properties": {"a/b~c": {"type": "string", "pattern": "[a-z]", "minLength": 1}},
        "examples": ["<script>bad()</script>"],
    }
    (tmp_path / "open.json").write_text(json.dumps(dirty))
    xml = tmp_path / "a/results.xml"
    html = tmp_path / "report.html"
    assert (
        main(
            [
                "lint-schema",
                str(tmp_path / "**/*.json"),
                str(good),
                "--junit-xml",
                str(xml),
                "--report-html",
                str(html),
                "--github-annotations",
            ]
        )
        == 1
    )
    assert ET.parse(xml).getroot().get("tests") == "2"
    out = capsys.readouterr().out
    assert "/properties/a~1b~0c" in out and "::error" in out
    assert "<script>" not in html.read_text()
    assert main(["lint-schema", str(tmp_path / "not-found.*")]) == 3
    good.write_text("{")
    assert main(["lint-schema", str(good)]) == 3


def test_keyword_scope():
    s = {
        "type": "object",
        "additionalProperties": False,
        "examples": [{"multipleOf": 3}],
        "properties": {"uniqueItems": {"type": "boolean"}},
    }
    assert not list(lint(s))
    assert not list(lint({"type": "object", "unevaluatedProperties": False}))
    assert not list(lint({"uniqueItems": False}))
    assert (
        scan(
            "x",
            {
                "inputSchema": SAFE,
                "outputSchema": {
                    "type": "object",
                    "properties": {"n": {"type": "integer", "multipleOf": 4}},
                },
            },
        )["findings"][-1]["path"]
        == "/outputSchema/properties/n/multipleOf"
    )
    assert scan("x", {"$schema": "other"})["findings"][0]["kind"] == "error"
    assert scan("x", {"name": "x"}, tool=True)["findings"][-1]["kind"] == "error"


@pytest.mark.parametrize(
    ("field", "rule"),
    [
        (
            {"type": "array", "minItems": 3, "uniqueItems": True, "items": {"type": "integer"}},
            "uniqueItems",
        ),
        ({"type": "string", "pattern": "^[A-Z]+$", "maxLength": 6}, "maxLength"),
        ({"type": "integer", "multipleOf": 7}, "multipleOf"),
    ],
)
def test_ad_hoc_boundary_pairs(field, rule):
    schema = {
        "type": "object",
        "properties": {"key": field},
        "required": ["key"],
        "additionalProperties": False,
    }
    pair = candidates(schema)
    assert not issues(schema, pair[0])
    assert any([e["rule"] for e in issues(schema, p)] == [rule] for p in pair)


def test_failed_inventory_reports_error(loopback, tmp_path):
    path = tmp_path / "error.xml"
    assert main(["scan-mcp", "--http-url", loopback[0] + "/missing", "--junit-xml", str(path)]) == 3
    assert ET.parse(path).getroot().get("errors") == "1"
