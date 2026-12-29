"""Pre-registered live experiments. The scorer alone receives semantic targets."""

import math
import random
from collections import Counter
from time import perf_counter

import httpx

from ..core.schema import canonical, issues, strict_json
from ..core.trace import STATES
from ..corpus import calls, contracts
from ..tokens import count
from .server import MODEL, SAMPLING
from .stats import ARMS, SEED

ECHO = "Copy the supplied JSON object exactly. Preserve every key and value. Only output JSON."
TASK = "Return only the JSON arguments to this tool. Follow the request and its JSON Schema."
REPAIR = "Correct the violations below. Retain other values. Return only the corrected arguments.\n"


def schedule(study):
    rng = random.Random(SEED + (study == "repair"))
    if study == "matrix":
        jobs = [(cid, i) for cid in contracts() for i in range(4)]
    else:
        jobs = [(qid, a) for qid in calls() for a in ARMS]
    rng.shuffle(jobs)
    return jobs


def payload(schema, messages, constrain, model=MODEL):
    request = {"model": model, "messages": messages, **SAMPLING}
    if constrain:
        request["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "arguments", "strict": True, "schema": schema},
        }
    return request


def echo(schema, value, model=MODEL):
    return payload(
        schema,
        [{"role": "system", "content": ECHO}, {"role": "user", "content": canonical(value)}],
        True,
        model,
    )


def question(schema, tool, prompt, arm):
    messages = [
        {"role": "system", "content": TASK},
        {
            "role": "user",
            "content": f"Tool: {tool}\nSchema: {canonical(schema)}\nRequest: {prompt}",
        },
    ]
    return payload(schema, messages, arm != "prompt")


def correction(schema, first, analysis):
    if first["status"] != 200 or analysis["valid"]:
        return None
    messages = [
        *first["request"]["messages"],
        {"role": "assistant", "content": analysis["text"]},
        {"role": "user", "content": REPAIR + canonical(analysis["errors"])},
    ]
    return payload(schema, messages, True)


def complete(client, request):
    started = perf_counter()
    res = client.post("/v1/chat/completions", json=request)
    elapsed = round(1000 * (perf_counter() - started), 3)
    try:
        body = res.json()
    except ValueError:
        body = {"raw_body": res.text}
    if res.status_code not in (200, 400, 422, 500):
        raise ValueError(f"unusable server status {res.status_code}")
    if res.status_code == 500 and "memory" in str(body).lower():
        raise MemoryError("inference memory exhausted, preserve the journal and restart")
    return dict(request=request, status=res.status_code, response=body, elapsed_ms=elapsed)


def assess(schema, turn, request):
    if (
        turn["request"] != request
        or not math.isfinite(turn["elapsed_ms"])
        or turn["elapsed_ms"] <= 0
    ):
        raise ValueError("request drift or invalid elapsed time")
    if turn["status"] in (400, 422, 500):
        if not turn["response"]:
            raise ValueError("empty error response")
        return dict(
            text=None,
            value=None,
            valid=False,
            errors=[{"path": "", "rule": "http"}],
            output_bpe=None,
        )
    if turn["status"] != 200:
        raise ValueError("invalid status")
    raw = turn["response"]
    if raw.get("model", request["model"]) != request["model"]:
        raise ValueError("wrong response model")
    usage = raw["usage"]
    if (
        any(
            type(usage[k]) is not int or usage[k] < 0
            for k in ("prompt_tokens", "completion_tokens", "total_tokens")
        )
        or usage["prompt_tokens"] < 1
        or usage["total_tokens"] != usage["prompt_tokens"] + usage["completion_tokens"]
    ):
        raise ValueError("bad token ledger")
    text = raw["choices"][0]["message"]["content"]
    if not isinstance(text, str):
        raise ValueError("missing response text")
    try:
        value = strict_json(text)
    except ValueError:
        value = None
        errors = [{"path": "", "rule": "invalid_json"}]
    else:
        errors = issues(schema, value)
    return dict(text=text, value=value, valid=not errors, errors=errors, output_bpe=count(text))


def behavior(analysis, probe):
    """A substitute value is not a proof of rejection by an opaque grammar."""
    if analysis["text"] is None:
        return "UNCHECKED", "http_error"
    if analysis["errors"] and analysis["errors"][0]["rule"] == "invalid_json":
        return "UNCHECKED", "invalid_json"
    same = canonical(analysis["value"]) == canonical(probe)
    if not analysis["valid"]:
        return "FALSE_ACCEPT", "echo_invalid" if same else "other_invalid"
    if same:
        return "CORRECT_ACCEPT", "echo_valid"
    return "UNCHECKED", "substitution"


def semantic(value, target):
    # Deliberately independent of additionalProperties and other structural errors.
    return isinstance(value, dict) and all(
        k in value and canonical(value[k]) == canonical(v) for k, v in target.items()
    )


def trial(study, job, client=None, recorded=None):
    turns = []

    def send(request, schema):
        turn = recorded[len(turns)] if recorded is not None else complete(client, request)
        turns.append(turn)
        return assess(schema, turn, request)

    key, part = job
    if study == "matrix":
        case = contracts()[key]
        probe = case.probes[part]
        result = send(echo(case.contract, probe.value), case.contract)
        status, reason = behavior(result, probe.value)
        row = dict(
            id=key,
            probe=part,
            input=probe.value,
            legal=probe.valid,
            status=status,
            reason=reason,
            result=result,
        )
    else:
        task = calls()[key]
        case = contracts()[task.case_id]
        result = send(question(case.contract, case.tool, task.prompt, part), case.contract)
        analyses = [result]
        if part == "repair":
            retry = correction(case.contract, turns[0], result)
            if retry:
                result = send(retry, case.contract)
                analyses.append(result)
        row = dict(
            id=key,
            case_id=case.id,
            arm=part,
            target=task.expected,
            analyses=analyses,
            valid=result["valid"],
            semantic=semantic(result["value"], task.expected),
        )
    if recorded is not None and len(turns) != len(recorded):
        raise ValueError("unexpected repair")
    return dict(**row, turns=turns)


def matrix_stats(rows):
    groups = {}
    for key in contracts():
        group = [r for r in rows if r["id"] == key]
        if sorted(r["probe"] for r in group) != [0, 1, 2, 3]:
            raise ValueError("incomplete probe block")
        groups[key] = dict(Counter(r["status"] for r in group))
    seen = Counter(r["status"] for r in rows)
    known = [r["turns"][0]["response"]["usage"] for r in rows if r["turns"][0]["status"] == 200]
    return dict(
        groups=groups,
        states={s: seen[s] for s in STATES},
        leaked=sum("FALSE_ACCEPT" in row for row in groups.values()),
        reasons=dict(Counter(r["reason"] for r in rows)),
        metered=len(known),
        tokens=sum(x["total_tokens"] for x in known),
    )


def live_decoder(url):
    base = httpx.URL(url)
    if (
        base.scheme not in ("http", "https")
        or not base.host
        or base.userinfo
        or base.path.rstrip("/") not in ("", "/v1")
        or base.query
        or base.fragment
    ):
        raise ValueError("expected a server base URL with optional /v1")
    origin = str(base.copy_with(path="/"))
    with httpx.Client(base_url=origin, trust_env=False, timeout=15) as client:
        alias = client.get("/v1/models").raise_for_status().json()["data"][0]["id"]

    def probe(schema, value, valid):
        req = echo(schema, value, alias)
        with httpx.Client(base_url=origin, trust_env=False, timeout=180) as client:
            turn = complete(client, req)
        result = assess(schema, turn, req)
        status, reason = behavior(result, value)
        return dict(status=status, reason=reason, errors=result["errors"], turn=turn)

    return probe
