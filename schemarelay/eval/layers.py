"""First-locus benchmark with an injection manifest independent of observations."""

from collections import Counter
from statistics import mean

from ..core.trace import BAD, PATHS, PRESETS, trace
from ..corpus import contracts
from .stats import bootstrap

TRUTH = {
    "request": {"strip": "proxy", "tighten": "client", "stale": "client", "skip": "server"},
    "response": {"strip": "proxy", "tighten": "client", "stale": "client", "skip": "client"},
}
METHODS = ("text", "endpoint", "relay")


def predict(run):
    layers = run["layers"]
    # The textual comparator sees declarations only, not the cached validator.
    text = next(
        (b["name"] for a, b in zip(layers, layers[1:]) if a["declared"] != b["declared"]), None
    )
    last = layers[-1]["name"]
    # Attribute an observed failure to the final validator. A silent skip has no
    # error at that interface. Give this baseline credit for terminal misjudgments.
    end = (
        last
        if any(p["checks"][-1]["status"] in BAD - {"UNCHECKED"} for p in run["probes"])
        else None
    )
    return dict(text=text, endpoint=end, relay=run["first"])


def metrics(rows):
    faults = [r for r in rows if r["truth"]]
    controls = [r for r in rows if not r["truth"]]
    result = {}
    for method in METHODS:
        hits = [int(r["truth"] == r["predicted"][method]) for r in faults]
        fp = sum(r["predicted"][method] is not None for r in controls)
        unknown = sum(r["predicted"][method] is None for r in faults)
        result[method] = dict(
            hits=sum(hits),
            faults=len(faults),
            controls=len(controls),
            accuracy=mean(hits),
            false_alarms=fp,
            false_rate=fp / len(controls),
            unknown=unknown,
            unknown_rate=unknown / len(faults),
        )
    return result


def measure():
    rows = []
    for c in contracts().values():
        for direction in PATHS:
            for scenario in PRESETS:
                run = trace(
                    c.contract, [p.value for p in c.probes], direction, scenario, name=c.tool
                )
                labels = predict(run)
                counts = Counter(x["status"] for p in run["probes"] for x in p["checks"])
                rows.append(
                    dict(
                        id=c.id,
                        direction=direction,
                        preset=scenario,
                        truth=TRUTH[direction].get(scenario),
                        predicted=labels,
                        counts=dict(counts),
                        first=[p["first"] for p in run["probes"]],
                    )
                )
    results = metrics(rows)
    clusters = [metrics([r for r in rows if r["id"] == k]) for k in contracts()]
    for m in METHODS:
        values = [x[m]["accuracy"] for x in clusters]
        results[m]["ci"] = bootstrap(values)
        results[m]["delta_vs_endpoint_ci"] = bootstrap(
            [v - c["endpoint"]["accuracy"] for c, v in zip(clusters, values)]
        )
    return dict(
        rows=rows,
        summary=results,
        by_direction={d: metrics([r for r in rows if r["direction"] == d]) for d in PATHS},
    )
