"""SchemaRelay CLI. A trace uses shadow replay unless a real server is supplied."""

import argparse
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import httpx

from . import report, scan
from .core.generate import generate
from .core.schema import Unobservable, strict_json, validator
from .core.trace import PATHS, PRESETS, blocked, trace
from .corpus import contracts
from .proxy import stdio_tool, tool

EXITS = "Exit 0 clean, 1 confirmed divergence, 2 invalid usage, 3 unobservable or execution error."
FAMILIES = ["shape", "choice", "length", "pattern", "numeric", "nested"]


def parser():
    app = argparse.ArgumentParser(prog="schemarelay", description=__doc__, epilog=EXITS)
    commands = app.add_subparsers(dest="command", required=True)
    scan.configure(commands)
    for key, desc in [
        ("trace", "Trace a JSON Schema or an MCP tool declaration with paired probes."),
        ("audit", "Sweep the frozen suite. Default includes intentionally broken fixtures."),
        ("bench-layers", "Evaluate first divergence across both paths."),
        ("bench-llama", "Run the frozen local experiments, or verify the raw archives offline."),
        ("bench-v2", "Verify or measure b13731 token masks and paired hard tool calls."),
        ("export-demo", "Build the portable viewer dataset from verified records."),
    ]:
        sub = commands.add_parser(key, help=desc, description=desc, epilog=EXITS)
        if key in ("trace", "audit"):
            sub.add_argument(
                "--direction", choices=list(PATHS), default="request" if key == "trace" else None
            )
            sub.add_argument(
                "--proxy",
                help="Preset ("
                + ", ".join((*PRESETS, "pattern-first"))
                + ") or trusted MCP stdio command.",
            )
            sub.add_argument(
                "--export-ci",
                type=Path,
                metavar="DIR",
                help="Write a witness and a pytest regression.",
            )
            sub.add_argument("--junit-xml", type=Path, metavar="FILE", help="JUnit test suite.")
            sub.add_argument(
                "--github-annotations", action="store_true", help="Emit Actions error annotations."
            )
            if key == "trace":
                sub.add_argument(
                    "--schema",
                    type=Path,
                    required=True,
                    help="UTF-8 Draft 2020-12 schema or MCP tool.",
                )
                sub.add_argument(
                    "--probes",
                    type=Path,
                    help="Optional JSON array containing legal and illegal examples.",
                )
                sub.add_argument(
                    "--tool", help="Tool name for MCP tools/list (default first tool)."
                )
                sub.add_argument(
                    "--backend", help="Send request probes to this llama-server base URL."
                )
                sub.add_argument(
                    "--report-html", type=Path, metavar="FILE", help="Self-contained trace."
                )
            else:
                sub.add_argument("--suite", default="all", choices=["all", *FAMILIES])
        else:
            sub.add_argument(
                "--check",
                action="store_true",
                help="Offline verification. No writes, no inference.",
            )
            if key.startswith("bench"):
                sub.add_argument("--output", type=Path, default=Path("benchmarks"), metavar="DIR")
            if key in ("bench-llama", "bench-v2"):
                studies = (
                    ["all", "prefix", "hard"] if key == "bench-v2" else ["all", "matrix", "repair"]
                )
                sub.add_argument("--study", choices=studies, default="all")
                sub.add_argument("--weights", type=Path, help="Pinned GGUF file.")
                sub.add_argument("--server", type=Path, help="Path to llama-server.")
                sub.add_argument(
                    "--device", default="Vulkan0", help="llama.cpp device name, or none for CPU."
                )
    return app


def run_path(spec, values, direction, proxy, name=None, source=None, backend=None):
    observed = None
    if proxy not in (*PRESETS, "pattern-first"):
        observed = stdio_tool(proxy, name)
        proxy = "stdio"
        if source is None:
            source = tool(spec, observed["name"])
            source.pop("annotations")
    return trace(
        spec,
        values,
        direction,
        proxy,
        name=name or "relay",
        source=source,
        observed=observed,
        backend=backend,
    )


def one(args):
    from .eval.protocol import live_decoder

    doc = strict_json(args.schema.read_text(encoding="utf-8-sig"))
    if not isinstance(doc, dict):
        raise Unobservable("expected an MCP object schema")
    key = "inputSchema" if args.direction == "request" else "outputSchema"
    source = doc if any(k in doc for k in ("inputSchema", "outputSchema")) else None
    if source and (not source.get("name") or key not in source):
        raise Unobservable("source tool is missing a name or " + key)
    spec = source[key] if source else doc
    validator(spec)
    matched = next((row for row in contracts().values() if row.contract == spec), None)
    if args.probes:
        values = strict_json(args.probes.read_text(encoding="utf-8-sig"))
        if not isinstance(values, list) or not values:
            raise ValueError("supply a nonempty probe array")
    elif matched:
        values = [p.value for p in matched.probes]
    else:
        values = generate(spec)
    if args.backend and (args.direction != "request" or args.proxy == "pattern-first"):
        raise ValueError("real backend only applies to request traces without a simulated decoder")
    name = args.tool or (source["name"] if source else None)
    return run_path(
        spec,
        values,
        args.direction,
        args.proxy or "healthy",
        name,
        source,
        live_decoder(args.backend) if args.backend else None,
    )


def audit(args):
    runs = []
    for c in contracts().values():
        if args.suite not in ("all", c.family):
            continue
        for d in [args.direction] if args.direction else PATHS:
            for proxy in [args.proxy] if args.proxy else PRESETS:
                runs.append(run_path(c.contract, [p.value for p in c.probes], d, proxy, c.tool))
    return runs


def diagnose(args):
    is_trace = args.command == "trace"
    runs = [one(args)] if is_trace else audit(args)
    if is_trace:
        run = runs[0]
        if args.report_html:
            report.html(run, args.report_html)
        print(json.dumps(run, ensure_ascii=False, indent=2))
    else:
        counts = Counter(r["first"] or "clear" for r in runs)
        print(f"{len(runs)} paths · {sum(blocked(r) for r in runs)} divergences · {dict(counts)}")
    if args.github_annotations:
        for run in runs:
            text = report.failure(run)
            if text:
                print(report.annotation(text))
    if args.junit_xml:
        report.junit(runs, args.junit_xml)
    if args.export_ci:
        report.export(runs, args.export_ci)
    if any(blocked(run) for run in runs):
        return 1
    if any(
        c["status"] == "UNCHECKED" and c.get("reason") != "substitution"
        for run in runs
        for row in run["probes"]
        for c in row["checks"]
    ):
        return 3
    return 0


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command in ("scan-mcp", "lint-schema"):
            return scan.run(args)
        if args.command == "bench-v2":
            from .study.run import run

            return run(args)
        if args.command in ("audit", "trace"):
            return diagnose(args)
        if args.command == "export-demo":
            from .demo import build

            build(args.check)
            return 0
        from .eval.archive import layers, perform

        if args.command == "bench-layers":
            print(json.dumps(layers(args.output, args.check)["summary"], indent=2))
        else:
            for study in ["matrix", "repair"] if args.study == "all" else [args.study]:
                perform(
                    args.output,
                    study,
                    args.check,
                    server=args.server,
                    weights=args.weights,
                    device=args.device,
                )
        return 0
    except KeyboardInterrupt:
        return 130
    except Unobservable as exc:
        print(f"UNOBSERVABLE: {exc}", file=sys.stderr)
    except (
        OSError,
        ValueError,
        RuntimeError,
        httpx.HTTPError,
        KeyError,
        TypeError,
        IndexError,
        subprocess.SubprocessError,
        MemoryError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
    return 3
