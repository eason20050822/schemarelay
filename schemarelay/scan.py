"""Static contract review and optional, input-only decoder measurements."""

import glob
import json
import re
import xml.etree.ElementTree as ET
from html import escape
from pathlib import Path

import httpx

from .core.generate import examples, generate
from .core.schema import Unobservable, canonical, issues, pointer, strict_json, validator
from .corpus import contracts
from .discovery import discover_all
from .eval.protocol import live_decoder
from .report import annotation, write

SINGLE = (
    "not",
    "if",
    "then",
    "else",
    "items",
    "contains",
    "additionalProperties",
    "unevaluatedProperties",
    "unevaluatedItems",
    "propertyNames",
    "contentSchema",
)
MULTIPLE = ("allOf", "anyOf", "oneOf", "prefixItems")
MAPPINGS = ("$defs", "definitions", "properties", "patternProperties", "dependentSchemas")


def configure(subs):
    for name, desc in (
        ("scan-mcp", "List all tools read-only and audit input/output declarations."),
        ("lint-schema", "Review local JSON Schema and MCP tool files."),
    ):
        p = subs.add_parser(name, help=desc, description=desc)
        if name == "scan-mcp":
            src = p.add_mutually_exclusive_group(required=True)
            src.add_argument("--stdio-cmd", help="Trusted local MCP process, no shell.")
            src.add_argument(
                "--http-url", help="Streamable HTTP endpoint, e.g. http://localhost:9000/mcp"
            )
            p.add_argument(
                "--backend", help="Explicitly send input schemas and probes to a llama-server."
            )
        else:
            p.add_argument("paths", nargs="+", help="JSON file(s) or quoted glob(s), including **.")
        p.add_argument("--junit-xml", type=Path)
        p.add_argument("--github-annotations", action="store_true")
        p.add_argument("--report-html", type=Path)


def finding(rule, path, message, kind="risk"):
    return dict(rule=rule, path=pointer(path), message=message, kind=kind)


def lint(s, path=()):
    if not isinstance(s, dict):
        return
    if "pattern" in s and ("minLength" in s or "maxLength" in s):
        yield finding(
            "pattern+length",
            path,
            "Test both regex and length, including the first excess character.",
        )
    if "multipleOf" in s:
        yield finding("multipleOf", (*path, "multipleOf"), "Verify divisibility after decoding.")
    if s.get("uniqueItems") is True:
        yield finding(
            "uniqueItems", (*path, "uniqueItems"), "Check repeated array values after decoding."
        )
    if "if" in s and ("then" in s or "else" in s):
        yield finding("conditional", (*path, "if"), "Exercise both branches with coupled fields.")
    if (s.get("type") == "object" or "properties" in s) and (
        s.get("additionalProperties", True) is True and s.get("unevaluatedProperties") is not False
    ):
        yield finding(
            "additionalProperties",
            (*path, "additionalProperties"),
            "Open object at this node. Check the intended policy for extra keys.",
        )
    for name in SINGLE:
        if name in s:
            yield from lint(s[name], (*path, name))
    for name in MULTIPLE:
        for i, v in enumerate(s.get(name, [])):
            yield from lint(v, (*path, name, i))
    for name in MAPPINGS:
        if isinstance(s.get(name), dict):
            for key, v in s[name].items():
                yield from lint(v, (*path, name, key))


def array_probes(schema):
    """Give unique arrays a distinct control and a duplicate differing in one slot."""
    fields = schema.get("properties", {})
    seed, repeats = {}, {}
    for name, spec in fields.items():
        if not isinstance(spec, dict) or spec.get("uniqueItems") is not True:
            allowed = [v for v in examples(spec) if not issues(spec, v)]
            if allowed:
                seed[name] = allowed[0]
            continue
        n = max(2, spec.get("minItems", 0))
        if n > min(32, spec.get("maxItems", 32)):
            continue
        item = spec.get("items", {})
        options = examples(item)
        if isinstance(item, dict):
            start = item.get("minimum", 0)
            step = item.get("multipleOf", 1)
            options = [
                *options,
                *(start + i * step for i in range(64)),
                *list("abcdefghijklmnopqrstuvwxyz"),
            ]
        valid = {canonical(v): v for v in options if not issues(item, v)}
        if len(valid) >= n:
            seed[name] = list(valid.values())[:n]
            repeats[name] = [seed[name][0], *seed[name][:-1]]
    if not repeats or issues(schema, seed):
        return []
    return [seed, *({**seed, k: v} for k, v in repeats.items())]


def candidates(schema):
    for case in contracts().values():
        if canonical(case.contract) == canonical(schema):
            return [p.value for p in case.probes]
    # Prioritize violations in the measured families, not 64 near-identical wrong types.
    probes = (
        array_probes(schema)
        if any(
            isinstance(spec, dict) and spec.get("uniqueItems") is True
            for spec in schema.get("properties", {}).values()
        )
        else []
    )
    try:
        probes.extend(generate(schema))
    except Unobservable:
        if not probes:
            raise
    for k, spec in schema.get("properties", {}).items():
        if isinstance(spec, dict) and "pattern" in spec and "maxLength" in spec:
            upper = spec["maxLength"]
            seed = probes[0]
            if isinstance(seed, dict) and 0 <= upper <= 1024 and isinstance(seed.get(k), str):
                value = seed[k]
                for suffix in dict.fromkeys(value + "aA0"):
                    trial = {**seed, k: value + suffix * (upper + 1 - len(value))}
                    if [e["rule"] for e in issues(schema, trial)] == ["maxLength"]:
                        probes.insert(1, trial)
                        break
    chosen = {}
    for value in probes:
        errors = issues(schema, value)
        if not errors:
            chosen.setdefault("valid", value)
        for e in errors:
            chosen.setdefault(e["rule"], value)
    keys = [
        "valid",
        "maxLength",
        "minLength",
        "multipleOf",
        "uniqueItems",
        "const",
        "pattern",
        "required",
        "additionalProperties",
        *chosen,
    ]
    unique = {canonical(chosen[k]): chosen[k] for k in keys if k in chosen}
    return list(unique.values())[:8]


def scan(name, doc, backend=None, *, tool=False):
    result = dict(name=name, findings=[], probes=[], schemas={})
    out = result["findings"]
    if tool or (isinstance(doc, dict) and ("inputSchema" in doc or "outputSchema" in doc)):
        if not isinstance(doc, dict):
            raise ValueError("invalid tool")
        if "outputSchema" not in doc:
            out.append(
                finding(
                    "missing-outputSchema",
                    ("outputSchema",),
                    "Optional declaration absent. No output contract to check.",
                )
            )
        fields = [("inputSchema", doc.get("inputSchema"))]
        if "outputSchema" in doc:
            fields.append(("outputSchema", doc["outputSchema"]))
    else:
        fields = [("", doc)]
    for field, schema in fields:
        path = (field,) if field else ()
        result["schemas"][field or "schema"] = schema
        try:
            if field and (not isinstance(schema, dict) or schema.get("type") != "object"):
                raise Unobservable("MCP tool schemas must describe objects")
            validator(schema)
            out.extend(lint(schema, path))
            if backend is None or field != "inputSchema":
                continue
            for value in candidates(schema):
                observed = backend(schema, value, not issues(schema, value))
                result["probes"].append(dict(input=value, **observed))
                if observed["status"] == "FALSE_ACCEPT":
                    err = observed["errors"][0]
                    out.append(
                        finding(
                            "FALSE_ACCEPT",
                            path,
                            f"Generated value violates {err['rule']} at {err['path'] or '/'}",
                            "confirmed",
                        )
                    )
                elif observed["reason"] in ("invalid_json", "http_error"):
                    out.append(finding("UNOBSERVABLE", path, observed["reason"], "error"))
        except (
            ValueError,
            TypeError,
            ArithmeticError,
            IndexError,
            KeyError,
            re.error,
            RecursionError,
            httpx.HTTPError,
        ) as exc:
            out.append(finding("UNOBSERVABLE", path, str(exc), "error"))
    return result


def local(patterns):
    seen = set()
    for pattern in patterns:
        exact = Path(pattern)
        paths = (
            [exact]
            if exact.is_file()
            else sorted(Path(p) for p in glob.glob(pattern, recursive=True) if Path(p).is_file())
        )
        if not paths:
            yield dict(
                name=pattern,
                findings=[finding("UNOBSERVABLE", (), "No matching file", "error")],
                probes=[],
                schemas={},
            )
        for p in paths:
            if p.resolve() in seen:
                continue
            seen.add(p.resolve())
            try:
                obj = strict_json(p.read_text(encoding="utf-8-sig"))
                yield scan(str(p), obj)
            except (ValueError, OSError, RecursionError) as exc:
                yield dict(
                    name=str(p),
                    findings=[finding("UNOBSERVABLE", (), str(exc), "error")],
                    probes=[],
                    schemas={},
                )


def kind(report):
    found = report["findings"]
    if any(f["kind"] == "error" for f in found):
        return "error"
    return "failure" if found else "pass"


def line(f):
    return f"{f['kind']} | {f['rule']} | {f['path'] or '/'} | {f['message']}"


def clean(txt):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "�", txt)


def export(reports, args):
    if args.junit_xml:
        states = [kind(r) for r in reports]
        suite = ET.Element(
            "testsuite",
            name="SchemaRelay lint",
            tests=str(len(reports)),
            failures=str(states.count("failure")),
            errors=str(states.count("error")),
        )
        for r, state in zip(reports, states, strict=True):
            case = ET.SubElement(suite, "testcase", classname=args.command, name=clean(r["name"]))
            if state != "pass":
                text = clean("\n".join(line(f) for f in r["findings"]))
                ET.SubElement(case, state, message=text.splitlines()[0]).text = text
        write(args.junit_xml, ET.tostring(suite, encoding="unicode"))
    if args.report_html:
        page = [
            """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SchemaRelay · Contract review</title><style>body{color:#e9eef5;background:#0b1018;max-width:1120px;margin:5vw auto;font:15px/1.6 system-ui;padding:0 20px;overflow-wrap:anywhere}h1,summary{color:#77e8d1}article{padding:16px 22px;margin:16px auto;background:#111a27;border:1px solid #263547;border-radius:12px}pre{white-space:pre-wrap}b{color:#fac579}summary{cursor:pointer}code{color:#9fc6ff}</style><h1>SchemaRelay · Contract review</h1><p>Static risks need review. Only FALSE_ACCEPT records a generated counterexample.</p>"""
        ]
        for r in reports:
            page.append("<article><h2>" + escape(r["name"]) + "</h2><b>" + kind(r).upper() + "</b>")
            page.extend("<p><code>" + escape(line(f)) + "</code></p>" for f in r["findings"])
            page.append(
                "<details><summary>Declarations and decoder evidence</summary><pre>"
                + escape(json.dumps(r, indent=2, ensure_ascii=False))
                + "</pre></details></article>"
            )
        write(args.report_html, "".join(page) + "</html>")


def run(args):
    if args.command == "scan-mcp":
        try:
            tools = discover_all(args)
            backend = live_decoder(args.backend) if tools and args.backend else None
            reports = [scan(t["name"], t, backend, tool=True) for t in tools]
        except (
            OSError,
            ValueError,
            KeyError,
            IndexError,
            TypeError,
            httpx.HTTPError,
            httpx.InvalidURL,
        ) as exc:
            reports = [
                dict(
                    name="discovery",
                    findings=[finding("UNOBSERVABLE", (), str(exc), "error")],
                    probes=[],
                    schemas={},
                )
            ]
    else:
        reports = list(local(args.paths))
    export(reports, args)
    print(json.dumps(reports, ensure_ascii=False, indent=2))
    if args.github_annotations:
        for r in reports:
            for f in r["findings"]:
                print(
                    annotation(r["name"] + " " + line(f)).replace(
                        "contract divergence", "contract review", 1
                    )
                )
    if any(kind(r) == "error" for r in reports):
        return 3
    return int(any(r["findings"] for r in reports))
