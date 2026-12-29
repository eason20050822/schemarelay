"""Executable regressions, JUnit and portable HTML. No implicit command replay."""

import json
import xml.etree.ElementTree as ET
from html import escape

from .core.trace import blocked


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf8", newline="\n")


def failure(run):
    if not blocked(run):
        return ""
    first = run["first"]
    idx = next(i for i, stage in enumerate(run["layers"]) if stage["name"] == first)
    row = next(p for p in run["probes"] if p["first"] == first)
    check = row["checks"][idx]
    note = ("lost " + ", ".join(run["loss"])) if run["loss"] else check["status"]
    return f"{run['tool']} {run['direction']}/{first} {note} {row['path'] or '/'} probe={json.dumps(row['value'], ensure_ascii=False)}"


def annotation(text):
    return "::error title=SchemaRelay contract divergence::" + text.replace("%", "%25").replace(
        "\r", "%0D"
    ).replace("\n", "%0A")


def junit(runs, path):
    suite = ET.Element(
        "testsuite",
        name="SchemaRelay",
        tests=str(len(runs)),
        failures=str(sum(blocked(r) for r in runs)),
        errors="0",
    )
    for run in runs:
        item = ET.SubElement(
            suite,
            "testcase",
            classname="relay." + run["direction"],
            name=run["tool"] + "." + run["preset"],
        )
        reason = failure(run)
        if reason:
            ET.SubElement(item, "failure", message=reason, type="ContractDivergence").text = reason
    write(path, ET.tostring(suite, encoding="unicode"))


def html(run, path):
    head = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>SchemaRelay trace</title>
<style>body{margin:4vw auto;padding:0 4vw;background:#0a111b;color:#def;font:15px/1.6 system-ui;max-width:1140px}
section,details{padding:16px;margin:12px 0;border:1px solid #2a3b4e;background:#101c2a;border-radius:12px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;color:#dbecff}b{color:#67dfc8}i{color:#ff9680}
code{color:#91bbff}summary{cursor:pointer}strong{margin-right:18px}</style><h1>SchemaRelay</h1>"""
    body = [
        head,
        "<code>"
        + escape(run["tool"] + " / " + run["direction"] + " / " + run["preset"])
        + "</code>",
        "<h2>" + escape(failure(run) or "No confirmed violation") + "</h2>",
    ]
    for row in run["probes"]:
        body.append(
            "<section><pre>"
            + escape(json.dumps(row["value"], indent=2, ensure_ascii=False))
            + "</pre>"
        )
        for layer, check in zip(run["layers"], row["checks"]):
            tag = "b" if check["status"].startswith("CORRECT") else "i"
            body.append(f"<strong>{layer['name']} <{tag}>{check['status']}</{tag}></strong>")
        body.append(
            "<details><summary>Evidence</summary><pre>"
            + escape(json.dumps(row, indent=2, ensure_ascii=False))
            + "</pre></details></section>"
        )
    for layer in run["layers"]:
        body.append(
            "<details><summary>"
            + layer["name"]
            + "</summary><pre>"
            + escape(json.dumps(layer, indent=2, ensure_ascii=False))
            + "</pre></details>"
        )
    write(path, "".join(body) + "</html>")


def pytest_source(runs):
    # Trusted opt-in values can replace the captured stage on the next CI run.
    def generated(run):
        import json

        values = []
        for row in run["probes"]:
            for check in row["checks"]:
                if check.get("reason") not in (
                    "echo_valid",
                    "echo_invalid",
                    "substitution",
                    "other_invalid",
                ):
                    continue
                if "generated" in check:
                    values.append(check["generated"])
                else:
                    text = check["turn"]["response"]["choices"][0]["message"]["content"]
                    values.append(json.loads(text))
        return values

    cases = [
        dict(
            schema=r["layers"][0]["declared"],
            tool=r["tool"],
            direction=r["direction"],
            values=[p["value"] for p in r["probes"]],
            preset=r["preset"],
            captured=blocked(r),
            emitted=generated(r),
            live=any(stage["mode"] == "llama.cpp" for stage in r["layers"]),
        )
        for r in runs
    ]
    return (
        '''"""Set RELAY_PROXY or RELAY_BACKEND explicitly to recheck an external implementation."""
import os

import pytest

from schemarelay.core.schema import issues
from schemarelay.core.trace import PRESETS, blocked, trace
from schemarelay.eval.protocol import live_decoder
from schemarelay.proxy import stdio_tool

CASES = '''
        + repr(cases)
        + """


@pytest.mark.parametrize("case", CASES)
def test_tool_contract(case):
    proxy = os.environ.get("RELAY_PROXY", case["preset"])
    url = os.environ.get("RELAY_BACKEND")
    if proxy == "stdio" or (case["live"] and not url):
        for actual in case["emitted"]:
            assert not issues(case["schema"], actual), (actual, "Set RELAY_BACKEND to retest")
        assert not case["captured"], "Captured fault. Set RELAY_PROXY or RELAY_BACKEND to retest."
        return
    observed = None
    if proxy not in (*PRESETS, "pattern-first"):
        observed = stdio_tool(proxy, case["tool"])
        proxy = "stdio"
    result = trace(case["schema"], case["values"], case["direction"], proxy,
                   name=case["tool"], observed=observed,
                   backend=live_decoder(url) if case["live"] else None)
    assert not blocked(result), result
"""
    )


def export(runs, folder):
    write(
        folder / "witness.json",
        json.dumps(runs[0] if len(runs) == 1 else runs, indent=2, ensure_ascii=False) + "\n",
    )
    write(folder / "test_schemarelay_regression.py", pytest_source(runs))
