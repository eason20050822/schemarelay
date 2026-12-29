import copy

import pytest

from schemarelay.eval import protocol
from schemarelay.study import hard, prefix, run


def test_v2_files():
    assert run.manifest()["schemarelay/corpus/hard_calls_v2.json"]
    assert len(hard.tasks()) == 30
    assert len(set(hard.schedule())) == 120


def fake(req, answer):
    return dict(
        request=req,
        status=200,
        elapsed_ms=1.2,
        response={
            "choices": [{"message": {"content": answer}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8},
        },
    )


@pytest.mark.parametrize("arm", hard.ARMS)
def test_blind_feedback(monkeypatch, arm):
    calls = []

    def send(client, req):
        calls.append(req)
        return fake(req, '{"alias":"gateway"}' if len(calls) == 1 else '{"alias":"gate"}')

    monkeypatch.setattr(hard, "complete", send)
    row = hard.trial(("hard-01", arm))
    assert row == hard.trial(("hard-01", arm), recorded=row["turns"])
    assert ("response_format" in calls[0]) == (arm != "prompt")
    assert '"gate"' not in str(calls[0])
    if arm in ("field", "blind"):
        assert row["joint"] and len(calls) == 2
        assert calls[0]["response_format"] == calls[1]["response_format"]
        feedback = calls[1]["messages"][-1]["content"]
        for token in ("/alias", "maxLength", "too long"):
            assert (token in feedback) == (arm == "field")
        bad = copy.deepcopy(row["turns"])
        bad[1]["request"]["response_format"]["json_schema"]["schema"] = {}
        with pytest.raises(ValueError):
            hard.trial(("hard-01", arm), recorded=bad)
    else:
        assert len(calls) == 1 and not row["joint"]


def test_valid_wrong_not_retried():
    t = hard.tasks()["hard-01"]
    req = protocol.question(t["schema"], t["tool"], t["prompt"], "field")
    row = hard.trial(("hard-01", "field"), recorded=[fake(req, '{"alias":"ga"}')])
    assert row["valid"] and not row["joint"]


def test_separate_denominators():
    a = hard.metrics([(True, True, True, False, 7, 2.0), (True, False, False, True, 21, 11.0)])
    assert a["repaired"] == 1 and a["faithful"] == 0 and a["p95_ms"] == 11 and a["cost"] == 28
    b = hard.metrics([(False, False, False, False, 1, 1.0)])
    assert b["cost"] is None and b["faithful"] is None


def test_prefix_must_accept_eog():
    ids = prefix.encode("a")
    m = {p: dict(ids=ids, logits=[0, "-inf"], eog=151645) for p in ("character", "bpe")}
    assert prefix.classify("a", m)[0] == prefix.BLOCKED
    m["character"]["logits"][-1] = 0
    assert prefix.classify("a", m)[0] == prefix.UNKNOWN
    m["bpe"]["logits"][-1] = 0
    assert prefix.classify("a", m)[0] == prefix.LEAK
    m["bpe"]["logits"].pop()
    with pytest.raises(ValueError):
        prefix.classify("a", m)


def test_absent_grammar_is_not_rejection():
    row = {"response": {"generation_settings": {}}, "status": 200}
    assert prefix.grammar(row) == (None, "no_exported_grammar")
