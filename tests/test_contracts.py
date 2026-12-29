import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from schemarelay.cli import main
from schemarelay.core.generate import generate
from schemarelay.core.schema import Unobservable, issues, strict_json
from schemarelay.core.trace import PATHS, blocked, state, trace
from schemarelay.corpus import calls, contracts
from schemarelay.eval.layers import TRUTH, measure
from schemarelay.proxy import Fixture, discover, rpc, stdio_tool, tool
from schemarelay.report import annotation

C = contracts()["pattern-01"]
VALUES = [p.value for p in C.probes]
EX = "examples/lookup.json"


@pytest.mark.parametrize("cid", contracts())
def test_all_labels(cid):
    case = contracts()[cid]
    assert [bool(issues(case.contract, p.value)) for p in case.probes] == [False, False, True, True]


def test_shape():
    assert len(contracts()) == 60 and len(calls()) == 30
    assert sum(len(c.probes) for c in contracts().values()) == 240
    assert issues({"type": "integer"}, True)
    assert issues({"required": ["x/y~"]}, {})[0]["path"] == "/x~1y~0"
    assert not issues({"type": "string", "maxLength": 1}, "🎯")
    assert not issues({"type": "number", "multipleOf": 0.25}, 1.5)


@pytest.mark.parametrize(
    "ok,taken,label",
    [
        (True, True, "CORRECT_ACCEPT"),
        (False, False, "CORRECT_REJECT"),
        (True, False, "FALSE_REJECT"),
        (False, True, "FALSE_ACCEPT"),
        (False, None, "UNCHECKED"),
    ],
)
def test_five_states(ok, taken, label):
    assert state(ok, taken) == label


@pytest.mark.parametrize("direction", PATHS)
@pytest.mark.parametrize("preset", ["healthy", "equivalent", "strip", "tighten", "stale", "skip"])
def test_fixture(direction, preset):
    run = trace(C.contract, VALUES, direction, preset)
    assert [s["name"] for s in run["layers"]] == list(PATHS[direction])
    assert run["first"] == TRUTH[direction].get(preset)
    assert blocked(run) == (preset not in ("healthy", "equivalent"))
    if preset == "stale":
        layer = run["layers"][2]
        assert layer["declared"]["$id"] == layer["effective"]["$id"]
        assert run["probes"][2]["checks"][2]["status"] == "FALSE_ACCEPT"
    if direction == "response" and preset == "strip":
        assert run["loss"] == ["outputSchema", "annotations"]
        assert run["probes"][2]["checks"][-1]["status"] == "UNCHECKED"


def test_classic():
    run = trace(C.contract, VALUES, preset="pattern-first")
    assert run["first"] == "decoder"
    bad = run["probes"][2]
    assert bad["path"] == "/code" and bad["value"] == {"code": "abcde"}
    assert [x["status"] for x in bad["checks"]] == ["CORRECT_REJECT"] * 3 + [
        "FALSE_ACCEPT",
        "CORRECT_REJECT",
    ]
    assert run["probes"][3]["first"] is None
    assert C.contract["properties"]["code"]["maxLength"] == 4


def test_benchmark():
    data = measure()
    assert len(data["rows"]) == 720
    assert data["summary"]["relay"]["hits"] == 480
    assert data["summary"]["text"]["false_alarms"] == 120
    assert data["summary"]["relay"]["false_alarms"] == 0


def test_no_external_references():
    with pytest.raises(Unobservable):
        issues({"$ref": "https://example.invalid/a"}, 0)
    for bad in ("NaN", '{"x":1,"x":2}', "1e1000"):
        with pytest.raises(ValueError):
            strict_json(bad)


def test_stdio_python():
    cmd = f'"{Path(sys.executable).as_posix()}" -m schemarelay.proxy --schema {EX} --direction response --preset strip'
    assert "outputSchema" not in stdio_tool(cmd)
    assert main(["trace", "--schema", EX, "--direction", "response", "--proxy", cmd]) == 1


def test_mcp_wire():
    f = Fixture(tool(C.contract))
    assert "error" in f.handle(rpc("tools/list", {}, 1))
    assert discover(f.handle)["name"] == "relay"
    assert (
        f.handle(rpc("tools/call", {"name": "relay", "arguments": VALUES[0]}, 7))["result"][
            "structuredContent"
        ]
        == VALUES[0]
    )


def test_generation():
    schema = {
        "type": "object",
        "properties": {"n": {"type": "integer", "minimum": 2}},
        "required": ["n"],
    }
    assert {bool(issues(schema, v)) for v in generate(schema)} == {False, True}
    with pytest.raises(Unobservable):
        generate({"type": "string", "pattern": "^UNSAMPLED$"})


def test_cli_reports(tmp_path, capsys):
    suite = tmp_path / "suite.xml"
    html = tmp_path / "trace.html"
    args = ["--junit-xml", str(suite), "--github-annotations", "--export-ci", str(tmp_path)]
    assert (
        main(
            ["trace", "--schema", EX, "--proxy", "pattern-first", "--report-html", str(html), *args]
        )
        == 1
    )
    assert "::error title=SchemaRelay" in capsys.readouterr().out
    assert ET.parse(suite).find(".//failure") is not None
    assert "/code" in html.read_text(encoding="utf8")
    assert json.loads((tmp_path / "witness.json").read_text(encoding="utf8"))["first"] == "decoder"
    test = tmp_path / "test_schemarelay_regression.py"
    for proxy, code in [("pattern-first", 1), ("healthy", 0)]:
        p = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", str(test)],
            capture_output=True,
            env={**os.environ, "RELAY_PROXY": proxy},
            timeout=40,
        )
        assert p.returncode == code, p.stderr
    assert main(["audit", "--suite", "shape", "--proxy", "healthy", *args]) == 0
    assert len(ET.parse(suite).findall("testcase")) == 20
    assert main(["audit", "--suite", "choice", "--proxy", "strip", *args]) == 1
    assert len(ET.parse(suite).findall(".//failure")) == 20
    assert "%0A" in annotation("a\nb")


def test_unsupported(tmp_path, capsys):
    p = tmp_path / "bad.json"
    p.write_text('{"$schema":"http://json-schema.org/draft-07/schema#"}')
    assert main(["trace", "--schema", str(p)]) == 3
    assert "UNOBSERVABLE" in capsys.readouterr().err


def test_annotations_only():
    observed = tool(C.contract)
    observed.pop("annotations")
    run = trace(C.contract, VALUES, "response", "stdio", observed=observed)
    assert run["first"] == "proxy" and run["loss"] == ["annotations"]
    assert blocked(run) and run["probes"][0]["checks"][1]["status"] == "CORRECT_ACCEPT"
