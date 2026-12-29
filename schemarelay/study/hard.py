"""Fixed tasks, field feedback and paired, question-level resampling."""

import math
import random
from collections import Counter
from functools import lru_cache

from ..core.schema import canonical, issues, pointer, strict_json, validator
from ..eval.archive import read
from ..eval.protocol import assess, complete, payload, question, semantic
from ..eval.stats import N, samples
from ..freeze import ROOT

ARMS = ("prompt", "constrained", "blind", "field")
BLIND = "Your answer violates the JSON Schema. Retry. Return only corrected JSON arguments."
FIELD = "Your answer violates the JSON Schema. Retry. Return only corrected JSON arguments.\n"
SEED = 20261232


@lru_cache(maxsize=1)
def tasks():
    records = read(ROOT / "corpus/hard_calls_v2.json")
    cases = {r["id"]: r for r in records}
    if (
        len(records) != 30
        or len(cases) != 30
        or sorted(Counter(r["family"] for r in records).values()) != [6] * 5
        or len({r["prompt"] for r in records}) != 30
    ):
        raise ValueError("invalid v2 tasks")
    for key, r in cases.items():
        if r["schema"]["$id"] != "urn:schemarelay:" + key or issues(r["schema"], r["expected"]):
            raise ValueError(f"bad target: {key}")
    return cases


def schedule():
    jobs = [(key, arm) for key in tasks() for arm in ARMS]
    random.Random(SEED).shuffle(jobs)
    return jobs


def feedback(schema, first):
    try:
        instance = strict_json(first["text"])
    except ValueError as exc:
        return [{"path": "", "rule": "invalid_json", "message": str(exc)}]
    records = []
    for err in validator(schema).iter_errors(instance):
        path = list(err.absolute_path)
        if err.validator == "required":
            for k in err.validator_value:
                if k not in err.instance and err.message.startswith(repr(k)):
                    path.append(k)
                    break
        records.append(
            dict(
                path=pointer(path),
                rule=err.validator,
                message=err.message,
                limit=err.validator_value,
            )
        )
    return sorted(records, key=canonical)


def trial(job, client=None, recorded=None):
    key, arm = job
    case = tasks()[key]
    schema = case["schema"]
    turns, analyses = [], []

    def step(req):
        t = complete(client, req) if recorded is None else recorded[len(turns)]
        result = assess(schema, t, req)
        result["semantic"] = semantic(result["value"], case["expected"])
        turns.append(t)
        analyses.append(result)
        return result

    final = step(question(schema, case["tool"], case["prompt"], arm))
    if arm in ("blind", "field") and turns[0]["status"] == 200 and not final["valid"]:
        msg = BLIND if arm == "blind" else FIELD + canonical(feedback(schema, final))
        history = [
            *turns[0]["request"]["messages"],
            {"role": "assistant", "content": final["text"]},
            {"role": "user", "content": msg},
        ]
        final = step(payload(schema, history, True))
    if recorded is not None and len(recorded) != len(turns):
        raise ValueError("unexpected retry")
    return dict(
        id=key,
        arm=arm,
        family=case["family"],
        target=case["expected"],
        valid=final["valid"],
        semantic=final["semantic"],
        joint=final["valid"] and final["semantic"],
        turns=turns,
        analyses=analyses,
    )


def interval(values):
    xs = sorted(x for x in values if x is not None)
    if not xs:
        return None
    return [xs[int((len(xs) - 1) * q)] for q in (0.025, 0.975)]


def metrics(batch):
    n = len(batch)
    joint = sum(t[2] for t in batch)
    triggered = [t for t in batch if t[3]]
    valid_repairs = sum(t[0] for t in triggered)
    return dict(
        valid=sum(t[0] for t in batch) / n,
        semantic=sum(t[1] for t in batch) / n,
        joint=joint / n,
        trigger=len(triggered) / n,
        repaired=valid_repairs / len(triggered) if triggered else None,
        faithful=sum(t[2] for t in triggered) / len(triggered) if triggered else None,
        semantic_after_repair=sum(t[1] for t in triggered) / len(triggered) if triggered else None,
        cost=sum(t[4] for t in batch) / joint
        if joint and all(t[4] is not None for t in batch)
        else None,
        p95_ms=sorted(t[5] for t in batch)[math.ceil(0.95 * n) - 1],
    )


def summarize(rows):
    if [(r["id"], r["arm"]) for r in rows] != schedule():
        raise ValueError("incomplete paired matrix")
    arms, replicates = {}, {}
    for name in ARMS:
        group = sorted((r for r in rows if r["arm"] == name), key=lambda r: r["id"])
        turns = [t for r in group for t in r["turns"]]
        bills = [t["response"]["usage"] for t in turns if t["status"] == 200]
        items = [
            (
                r["valid"],
                r["semantic"],
                r["joint"],
                len(r["turns"]) == 2,
                sum(t["response"]["usage"]["total_tokens"] for t in r["turns"])
                if all(t["status"] == 200 for t in r["turns"])
                else None,
                round(sum(t["elapsed_ms"] for t in r["turns"]), 3),
            )
            for r in group
        ]
        summary = metrics(items)
        reps = [metrics([items[i] for i in draw]) for draw in samples(len(group))]
        replicates[name] = reps
        hits = dict(
            valid=sum(t[0] for t in items),
            semantic=sum(t[1] for t in items),
            joint=sum(t[2] for t in items),
            retries=sum(t[3] for t in items),
            repaired=sum(t[0] and t[3] for t in items),
            faithful=sum(t[2] and t[3] for t in items),
            semantic_after_repair=sum(t[1] and t[3] for t in items),
        )
        arms[name] = dict(
            count=len(items),
            hits=hits,
            first_valid=sum(r["analyses"][0]["valid"] for r in group),
            errors=len(turns) - len(bills),
            metrics=summary,
            ci={k: interval([x[k] for x in reps]) for k in summary},
            defined_draws={k: sum(x[k] is not None for x in reps) for k in summary},
            **{
                k: sum(b[k] for b in bills)
                for k in ("prompt_tokens", "completion_tokens", "total_tokens")
            },
        )
    comparisons = {}
    for left, right in (
        ("field", "blind"),
        ("field", "constrained"),
        ("blind", "constrained"),
        ("constrained", "prompt"),
    ):
        diff = {}
        for k in ("valid", "semantic", "joint", "cost", "p95_ms"):
            a, b = arms[left]["metrics"][k], arms[right]["metrics"][k]
            ds = [
                x[k] - y[k]
                for x, y in zip(replicates[left], replicates[right], strict=True)
                if x[k] is not None and y[k] is not None
            ]
            diff[k] = dict(
                delta=a - b if a is not None and b is not None else None,
                ci=interval(ds),
                defined_draws=len(ds),
            )
        comparisons[left + "-" + right] = diff
    return dict(arms=arms, comparisons=comparisons, resamples=N)
