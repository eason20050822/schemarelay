"""Verify the published bytes separately from the frozen protocol and the UI."""

from hashlib import sha256
from pathlib import Path

import pytest

from schemarelay.eval.archive import read
from schemarelay.study import run

BASE = Path("benchmarks")
COMMIT = "dfe362af35950817718d50424058963cb14abe67"
SEALED = {
    "prefix": "5951633c4e78efbb9416b922e94cd6ed489c6c097c92425fa1d118ddb1593712",
    "hard": "d68335e7b66687f7e4e975d88436a05cd420fb9dba5f49070ad6a8da30c0c62c",
}


@pytest.mark.parametrize("name", run.FILES)
def test_measurement_hashes(name):
    path = BASE / run.FILES[name]
    assert sha256(path.read_bytes()).hexdigest() == SEALED[name]
    archive = run.check(BASE, name)
    assert archive["commit"] == COMMIT
    assert archive["session"]["port"] != 8080
    assert archive["session"]["stopped"]


def test_native_controls_and_sample():
    a = read(BASE / run.FILES["prefix"])
    assert len(a["masks"]) == 242
    assert a["summary"]["states"] == dict(
        GRAMMAR_BLOCKED=101, GRAMMAR_LEAK_LATENT=0, UNOBSERVABLE=0
    )
    assert a["summary"]["controls"]["echo_invalid"]["reachable"] == 17
    assert a["summary"]["controls"]["echo_valid"]["reachable"] == 120
    row = next(r for r in a["rows"] if r["id"] == "length-01" and r["probe"] == 3)
    assert row["routes"]["character"]["piece"] == "e"
    assert row["routes"]["bpe"]["piece"] == "de"
    a["masks"]["length-01/3"]["bpe"]["logits"][-1] = 0
    with pytest.raises(ValueError):
        run.verify(a, "prefix")


def test_repair_ablation():
    a = read(BASE / run.FILES["hard"])
    trials = a["rows"]
    assert len(trials) == 120
    calls = [t for r in trials for t in r["turns"]]
    assert len({t["response"]["id"] for t in calls}) == len(calls) == 142
    assert sum(t["response"]["usage"]["total_tokens"] for t in calls) == 27168
    arm = a["summary"]["arms"]
    assert [arm[k]["hits"]["joint"] for k in ("prompt", "constrained", "blind", "field")] == [
        15,
        15,
        17,
        20,
    ]
    assert a["summary"]["comparisons"]["field-blind"]["joint"]["ci"][0] < 0
    a["rows"][0]["turns"][0]["response"]["choices"][0]["message"]["content"] = "{}"
    with pytest.raises(ValueError):
        run.verify(a, "hard")
