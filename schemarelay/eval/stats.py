"""Resample questions, never strategy rows independently."""

import math
import random
from functools import lru_cache
from statistics import mean

SEED = 20261230
N = 5000
ARMS = ("prompt", "constrained", "repair")


@lru_cache(maxsize=4)
def samples(n):
    rng = random.Random(SEED)
    return [rng.choices(range(n), k=n) for _ in range(N)]


def bootstrap(values):
    n = len(values)
    if not n:
        return None
    means = sorted(sum(values[i] for i in draw) / n for draw in samples(n))
    return [means[int((N - 1) * p)] for p in (0.025, 0.975)]


def repair_stats(rows):
    arms = {}
    for name in ARMS:
        group = sorted((r for r in rows if r["arm"] == name), key=lambda r: r["id"])
        if len(group) != 30 or len({r["id"] for r in group}) != 30:
            raise ValueError("incomplete paired sample")
        measured = [t["response"]["usage"] for r in group for t in r["turns"] if t["status"] == 200]
        ms = sorted(sum(t["elapsed_ms"] for t in r["turns"]) for r in group)
        stats = dict(
            count=len(group),
            retries=sum(len(r["turns"]) - 1 for r in group),
            p95_ms=ms[math.ceil(0.95 * len(ms)) - 1],
            metered=len(measured),
            errors=sum(t["status"] != 200 for r in group for t in r["turns"]),
        )
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            stats[key] = sum(m[key] for m in measured)
        for key in ("valid", "semantic"):
            values = [int(r[key]) for r in group]
            stats[key] = dict(hits=sum(values), rate=mean(values), ci=bootstrap(values))
        arms[name] = stats
    ref = {r["id"]: r for r in rows if r["arm"] == "constrained"}
    for name in ARMS:
        group = sorted((r for r in rows if r["arm"] == name), key=lambda r: r["id"])
        for key in ("valid", "semantic"):
            deltas = [int(r[key]) - int(ref[r["id"]][key]) for r in group]
            arms[name][key].update(
                delta=mean(deltas),
                delta_ci=bootstrap(deltas),
                wins=deltas.count(1),
                losses=deltas.count(-1),
            )
    return arms
