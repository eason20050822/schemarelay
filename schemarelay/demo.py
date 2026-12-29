"""Derive every UI cell and downloadable test from the frozen measurements."""

import base64
import gzip
from pathlib import Path

from .core.schema import canonical
from .core.trace import PATHS, PRESETS, trace
from .corpus import calls, contracts
from .eval.archive import check_llama, layers
from .freeze import TAG, digest
from .report import pytest_source
from .study import hard
from .study.run import check as check_v2


def build(check=False):
    bench = Path("benchmarks")
    baseline = layers(bench, True)
    observed = check_llama(bench, "matrix")
    repair = check_llama(bench, "repair")
    prefix = check_v2(bench, "prefix")
    difficult = check_v2(bench, "hard")
    if prefix["commit"] != difficult["commit"]:
        raise ValueError("inconsistent Study v2 revisions")
    if repair["commit"] != observed["commit"]:
        raise ValueError("inconsistent frozen revisions")
    matrix = {(r["id"], r["probe"]): r for r in observed["rows"]}
    measured = {(r["id"], r["direction"], r["preset"]): r for r in baseline["rows"]}
    traces = []
    for case in contracts().values():
        values = [p.value for p in case.probes]
        for direction in PATHS:
            modes = (*PRESETS, "pattern-first", "live") if direction == "request" else PRESETS
            for mode in modes:
                callback = None
                if mode == "live":

                    def callback(schema, value, valid):
                        index = next(
                            i for i, v in enumerate(values) if canonical(v) == canonical(value)
                        )
                        row = matrix[case.id, index]
                        if (
                            schema != case.contract
                            or row["input"] != value
                            or row["legal"] != valid
                        ):
                            raise ValueError("incorrect matrix mapping")
                        return dict(
                            status=row["status"],
                            reason=row["reason"],
                            errors=row["result"]["errors"],
                            generated=row["result"]["value"],
                        )

                run = trace(
                    case.contract,
                    values,
                    direction,
                    "healthy" if mode == "live" else mode,
                    backend=callback,
                    name=case.tool,
                )
                if mode in PRESETS:
                    saved = measured[case.id, direction, mode]
                    if saved["first"] != [p["first"] for p in run["probes"]]:
                        raise ValueError("first divergence mismatch")
                run.update(id=case.id, mode=mode, pytest=pytest_source([run]))
                traces.append(run)
    data = dict(
        tag=TAG,
        freeze=digest(),
        cases=[c.model_dump() for c in contracts().values()],
        tasks={k: t.model_dump() for k, t in calls().items()},
        traces=traces,
        baseline=baseline,
        matrix=observed,
        repair=repair,
        v2=dict(prefix=prefix, hard=difficult, tasks=hard.tasks()),
    )
    raw = canonical(data).encode()
    path = Path("frontend/src/evidence.b64")
    if check:
        if gzip.decompress(base64.b64decode(path.read_bytes())) != raw:
            raise ValueError("viewer differs from measured data")
    else:
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(base64.b64encode(gzip.compress(raw, mtime=0)) + b"\n")
    print(
        f"{len(traces)} trace views · {len(matrix)} native probes · {len(repair['rows'])} paired trials"
    )
