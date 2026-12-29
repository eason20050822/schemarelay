"""Post-freeze integration checks against the actual archived evidence."""

import base64
import gzip
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from schemarelay.cli import main
from schemarelay.eval.archive import FILES, read, validate
from schemarelay.proxy import stdio_tool

BENCH = Path("benchmarks")
COMMIT = "2688446c081e9c33164d55236ebb8f50d684483d"


def test_provenance_and_calls():
    studies = [read(BENCH / FILES[name]) for name in ("matrix", "repair")]
    assert {r["commit"] for r in studies} == {COMMIT}
    turns = [t for archive in studies for r in archive["rows"] for t in r["turns"]]
    assert len(turns) == len({t["response"]["id"] for t in turns}) == 330
    for study in studies:
        for info in study["sessions"]:
            assert info["exit_code"] == 0 and info["stopped"] and info["port"] != 8080
    assert sum(t["response"]["usage"]["total_tokens"] for t in turns) == 23268


@pytest.mark.parametrize("study", ["matrix", "repair"])
def test_tampered_response(study):
    data = read(BENCH / FILES[study])
    data["rows"][0]["turns"][0]["response"]["choices"][0]["message"]["content"] = "{}"
    with pytest.raises(ValueError):
        validate(study, data)


def test_viewer_regression_is_executable(tmp_path):
    payload = Path("frontend/src/evidence.b64").read_bytes()
    data = json.loads(gzip.decompress(base64.b64decode(payload)))
    sample = next(r for r in data["traces"] if r["id"] == "pattern-01" and r["mode"] == "live")
    path = tmp_path / "test_schemarelay_regression.py"
    path.write_text(sample["pytest"], encoding="utf8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("RELAY_")}
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(path)], capture_output=True, env=env, timeout=40
    )
    assert proc.returncode == 1 and b"maxLength" in proc.stdout


@pytest.mark.skipif(shutil.which("node") is None, reason="Node 24 required for TypeScript proxy")
def test_two_process_proxy(tmp_path):
    command = "node examples/gateway.ts examples/lookup.json"
    assert "outputSchema" in stdio_tool(command)
    assert "outputSchema" in stdio_tool("node examples/relay.ts examples/lookup.json")
    argv = ["trace", "--schema", "examples/lookup-tool.json", "--direction", "response", "--proxy"]
    assert main([*argv, command]) == 0
    assert main([*argv, command + " --drop-output", "--export-ci", str(tmp_path)]) == 1
    witness = read(tmp_path / "witness.json")
    assert witness["loss"] == ["outputSchema", "annotations"]
    assert witness["first"] == "proxy"
    assert [s["name"] for s in witness["layers"]] == ["source", "proxy", "client"]
