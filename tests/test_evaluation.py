"""Scoring unit fixtures are never written as measurements."""

import pytest

from schemarelay.corpus import calls, contracts
from schemarelay.eval import protocol as p
from schemarelay.eval import server
from schemarelay.eval.stats import bootstrap


def turn(req, text):
    return {
        "request": req,
        "response": {
            "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
            "choices": [{"message": {"content": text}}],
        },
        "status": 200,
        "elapsed_ms": 1.0,
    }


def test_order():
    a = p.schedule("matrix")
    b = p.schedule("repair")
    assert len(a) == len(set(a)) == 240
    assert len(b) == len(set(b)) == 90
    assert p.schedule("repair") == b
    assert bootstrap([1] * 30) == [1, 1]


def test_repair_has_same_contract_and_no_gold():
    t = calls()["call-16"]
    c = contracts()[t.case_id]
    request = p.question(c.contract, c.tool, t.prompt, "repair")
    first = turn(request, '{"code":"alphabet"}')
    observed = p.assess(c.contract, first, request)
    repair = p.correction(c.contract, first, observed)
    assert repair["response_format"] == request["response_format"]
    assert "maxLength" in repair["messages"][-1]["content"]
    assert "alph" not in repair["messages"][-1]["content"]
    final = turn(repair, '{"code":"beta"}')
    row = p.trial("repair", (t.id, "repair"), recorded=[first, final])
    assert row["valid"] and not row["semantic"]
    with pytest.raises(ValueError):
        p.trial("repair", (t.id, "repair"), recorded=[first, final, final])
    final["response"]["usage"]["total_tokens"] = 1
    with pytest.raises(ValueError):
        p.trial("repair", (t.id, "repair"), recorded=[first, final])


def test_semantic_orthogonality():
    assert p.semantic({"n": 2, "extra": 3}, {"n": 2})
    assert not p.semantic({"n": True}, {"n": 1})
    assert not p.semantic(None, {"n": 0})


@pytest.mark.parametrize(
    "text,expected",
    [
        ('{"code":"abcde"}', "FALSE_ACCEPT"),
        ('{"code":"ok"}', "UNCHECKED"),
        ("{}", "FALSE_ACCEPT"),
        ('{"code":', "UNCHECKED"),
    ],
)
def test_echo_avoids_guessing_rejection(text, expected):
    c = contracts()["pattern-01"]
    req = p.echo(c.contract, c.probes[2].value)
    row = p.trial("matrix", (c.id, 2), recorded=[turn(req, text)])
    assert row["status"] == expected


def test_low_memory(monkeypatch):
    monkeypatch.setattr(server.time, "sleep", lambda _: None)
    for free, layers in [(1000, 0), (3500, 10), (6500, 99)]:
        monkeypatch.setattr(server, "free_memory", lambda: free)
        info = {}
        actual = server.plan("Vulkan0", info)
        assert info["gpu_layers"] == layers
        assert (actual == "none") == (layers == 0)


def test_wrong_weights(tmp_path):
    fake = tmp_path / "bad.gguf"
    fake.write_bytes(b"test")
    with pytest.raises(ValueError, match="SHA-256"), server.connect({}, fake, fake):
        pytest.fail("invalid weights must not launch a child")
