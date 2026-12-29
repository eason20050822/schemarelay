"""Collect the server's actual GBNF. Interrogate its pinned native sampler off-line."""

import hashlib
import json
import subprocess
import sys
from collections import Counter
from functools import lru_cache
from time import perf_counter

from ..core.schema import canonical
from ..corpus import contracts
from ..eval.archive import FILES, read
from ..freeze import ROOT
from ..tokens import tokenizer
from . import native

BLOCKED, LEAK, UNKNOWN = "GRAMMAR_BLOCKED", "GRAMMAR_LEAK_LATENT", "UNOBSERVABLE"


def request(case):
    return {
        "prompt": "Return one JSON object.\n",
        "json_schema": case.contract,
        "n_predict": 1,
        "temperature": 0,
        "seed": 0,
        "cache_prompt": False,
        "stream": False,
    }


def compile_one(client, case):
    req = request(case)
    start = perf_counter()
    res = client.post("/completion", json=req)
    elapsed = round((perf_counter() - start) * 1000, 3)
    try:
        body = res.json()
    except ValueError:
        body = {"text": res.text}
    return dict(id=case.id, request=req, response=body, status=res.status_code, elapsed_ms=elapsed)


def grammar(turn):
    settings = turn["response"].get("generation_settings", {})
    if turn["status"] != 200:
        return None, "http_" + str(turn["status"])
    if settings.get("grammar_lazy") or settings.get("generation_prompt"):
        return None, "nonempty_prefill_or_lazy"
    text = settings.get("grammar")
    if not isinstance(text, str) or not text.strip():
        return None, "no_exported_grammar"
    return text, None


def plan(turns):
    work = [
        {"key": "positive", "grammar": 'root ::= "{}"', "text": "{}"},
        {"key": "negative", "grammar": 'root ::= "{}"', "text": "[]"},
    ]
    for case, t in zip(contracts().values(), turns, strict=True):
        if (
            case.id != t["id"]
            or request(case) != t["request"]
            or not 0 < t["elapsed_ms"] < float("inf")
        ):
            raise ValueError("prefix request drift")
        gbnf, _ = grammar(t)
        if not gbnf:
            continue
        for i, p in enumerate(case.probes):
            # Preserve schema declaration order. Sorting keys can create artificial blocks.
            text = json.dumps(p.value, ensure_ascii=False, separators=(",", ":"))
            work.append(dict(key=f"{case.id}/{i}", text=text, grammar=gbnf))
    return work


def measure(turns, server, weights):
    cmd = [sys.executable, str(ROOT / "study" / "native.py"), str(server.parent), str(weights)]
    run = subprocess.run(
        cmd, input=json.dumps(plan(turns)).encode(), capture_output=True, timeout=150
    )
    if run.returncode:
        raise RuntimeError(
            f"native worker exit {run.returncode}: " + run.stderr.decode("utf8", "replace")[-800:]
        )
    return json.loads(run.stdout)


@lru_cache(maxsize=1024)
def encode(text):
    return tokenizer().encode(text, add_special_tokens=False).ids


def classify(text, paths):
    if set(paths) != {"bpe", "character"}:
        raise ValueError("missing native tokenization")
    routes = {}
    for name, m in paths.items():
        if m in ({"error": "native_parse_error"}, {"error": "unexpected_logit"}):
            return UNKNOWN, {"error": m["error"]}
        ids = encode(text) if name == "bpe" else [x for ch in text for x in encode(ch)]
        values = m["logits"]
        if (
            m["ids"] != ids
            or m["eog"] not in (151643, 151645)
            or not 0 < len(values) <= len(ids) + 1
            or any(x != 0 for x in values[:-1])
        ):
            raise ValueError("invalid candidate trace")
        last = len(values) - 1
        token = ids[last] if last < len(ids) else m["eog"]
        if values[-1] == "-inf":
            routes[name] = dict(
                blocked=True,
                step=last,
                token=token,
                prefix=tokenizer().decode(ids[:last], skip_special_tokens=False),
                piece=tokenizer().decode([token], skip_special_tokens=False),
            )
        elif values[-1] == 0 and len(values) == len(ids) + 1:
            routes[name] = dict(blocked=False, step=last, token=token, prefix=text, piece="<EOG>")
        else:
            raise ValueError("incomplete mask without rejection")
    if not any(p["blocked"] for p in routes.values()):
        return LEAK, routes
    if all(p["blocked"] for p in routes.values()):
        return BLOCKED, routes
    return UNKNOWN, routes


def evaluate(turns, masks):
    work = plan(turns)
    if {r["key"] for r in work} != set(masks):
        raise ValueError("mask/grammar coverage mismatch")
    tests = {r["key"]: classify(r["text"], masks[r["key"]]) for r in work}
    if tests["positive"][0] != LEAK or tests["negative"][0] != BLOCKED:
        raise ValueError("sentinel grammar failed")
    old = read(ROOT.parent / "benchmarks" / FILES["matrix"])["rows"]
    ref = {(r["id"], r["probe"]): r for r in old}
    rows, controls = [], []
    for t in turns:
        cid = t["id"]
        case = contracts()[cid]
        gbnf, problem = grammar(t)
        passing = all(tests.get(f"{cid}/{i}", (None,))[0] == LEAK for i in (0, 1))
        for i, p in enumerate(case.probes):
            key = f"{cid}/{i}"
            r = ref[cid, i]
            if canonical(r["input"]) != canonical(p.value):
                raise ValueError("v1 probe drift")
            status, detail = tests.get(key, (UNKNOWN, {}))
            if r["reason"] != "substitution":
                controls.append(dict(id=cid, probe=i, reason=r["reason"], observed=status))
                continue
            if p.valid or r["legal"] or r["status"] != "UNCHECKED":
                raise ValueError("invalid cohort")
            if not passing or status == UNKNOWN:
                reason = problem or (
                    "legal_control_failed"
                    if not passing
                    else detail.get("error", "inconsistent_routes")
                )
                status = UNKNOWN
            else:
                reason = "both_masked" if status == BLOCKED else "both_accepted_through_eog"
            rows.append(
                dict(
                    id=cid,
                    family=case.family,
                    probe=i,
                    input=p.value,
                    text=json.dumps(p.value, ensure_ascii=False, separators=(",", ":")),
                    replacement=r["result"]["value"],
                    status=status,
                    reason=reason,
                    routes=detail,
                    grammar_sha256=hashlib.sha256(gbnf.encode()).hexdigest() if gbnf else None,
                )
            )
    if len(rows) != 101:
        raise ValueError("cohort mismatch")
    checks = {}
    for reason in ("echo_valid", "echo_invalid"):
        group = [x for x in controls if x["reason"] == reason]
        checks[reason] = {
            "total": len(group),
            "reachable": sum(x["observed"] == LEAK for x in group),
        }

    def counts(group):
        freq = Counter(x["status"] for x in group)
        return {k: freq[k] for k in (BLOCKED, LEAK, UNKNOWN)}

    summary = dict(
        states=counts(rows),
        controls=checks,
        compiled=sum(bool(grammar(t)[0]) for t in turns),
        families={
            f: counts([r for r in rows if r["family"] == f])
            for f in sorted({r["family"] for r in rows})
        },
    )
    return dict(rows=rows, summary=summary, libraries=native.LIBRARIES)
