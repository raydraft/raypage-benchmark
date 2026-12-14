import json
import sys

import pytest

from benchmark import __main__ as cli
from benchmark import comparison
from benchmark.stack import APP, BASELINE

IDS = [f"q{i:02}" for i in range(40)]


def detail(qid, ok, *, error=None, kind="single", success="same"):
    item = {"id": qid, "kind": kind, "error": error, "covered": ok, "success": ok}
    if success != "same":
        item["success"] = success
    if qid in ("q30", "q31", "q32", "q33"):
        item["dialogue"] = "d1"
    if qid == "q35":
        item["variant_of"] = "q34"
    return item


@pytest.fixture
def runs(tmp_path, monkeypatch):
    """Write minimal run records; scoring-2 details come from a stand-in for rescore."""
    details = {}

    def save(name, passed, *, model="chat-a", manifest="m" * 64, extra=(), started=None):
        path = tmp_path / f"live-{name}.json"
        profile = {**BASELINE, "chat_model": model}
        record = {
            "manifest_sha256": manifest,
            "profile": profile,
            "image": APP,
            "reasoning_effort": "low",
        }
        if started:
            record["started"] = started
        path.write_text(json.dumps(record))
        details[path] = [detail(q, q in passed) for q in IDS] + list(extra)
        return path

    def fake(path):
        return {"details": details[path]}, json.loads(path.read_bytes()), None, None

    monkeypatch.setattr(comparison, "compare", fake)
    return tmp_path, save


def test_mcnemar_exact_table():
    assert comparison.mcnemar(0, 0) == 1.0
    assert comparison.mcnemar(6, 1) == comparison.mcnemar(1, 6) == pytest.approx(16 / 128)
    assert comparison.mcnemar(2, 2) == 1.0
    assert comparison.mcnemar(10, 0) == pytest.approx(2 / 1024)


def test_two_single_runs(runs):
    _, save = runs
    a = save("a", set(IDS) - {"q00"})
    b = save("b", set(IDS) - {f"q{i:02}" for i in range(1, 7)}, model="chat-b")
    result = comparison.analyze([a, b])
    assert [c["label"] for c in result["configurations"]] == ["A", "B"]
    coverage = result["configurations"][0]["metrics"]["coverage"]
    assert coverage["questions"] == 40 and coverage["clusters"] == 36
    assert coverage["estimate"] == 0.975 and coverage["sd"] is None
    paired = result["comparison"]["coverage"]
    assert (paired["only_a"], paired["only_b"]) == (6, 1)
    assert paired["difference"] == pytest.approx(5 / 40)
    assert paired["mcnemar_p"] == pytest.approx(0.125)
    assert paired["ci95"][0] <= paired["difference"] <= paired["ci95"][1]
    # Deterministic bootstrap: same input, same interval and text.
    assert comparison.analyze([a, b]) == result
    assert comparison.compare_runs([a, b]) == comparison.text(result)
    reverse = comparison.analyze([b, a])["comparison"]["coverage"]
    assert reverse["ci95"] == [-paired["ci95"][1], -paired["ci95"][0]]
    assert {paired["verdict"], reverse["verdict"]} <= {
        "A better",
        "B better",
        "not distinguishable at 95 %",
    }
    assert "details" not in json.dumps(result) and "answer" not in json.dumps(result)


def test_verdicts(runs):
    _, save = runs
    a = save("a", set(IDS))
    b = save("b", set(IDS[:20]), model="chat-b")
    same = save("c", set(IDS), model="chat-c")
    assert comparison.analyze([a, b])["comparison"]["coverage"]["verdict"] == "A better"
    assert comparison.analyze([b, a])["comparison"]["coverage"]["verdict"] == "B better"
    result = comparison.analyze([a, same])["comparison"]["coverage"]
    assert result["verdict"] == "not distinguishable at 95 %" and result["ci95"] == [0, 0]
    assert result["mcnemar_p"] == 1.0
    assert "comparison" not in comparison.analyze([a, b, same])


def test_repeats_and_unstable_questions(runs):
    root, save = runs
    first = save("1", set(IDS) - {"q03"})
    second = save("2", set(IDS) - {"q05"})
    other = save("3", set(IDS), model="chat-b")
    result = comparison.analyze([root])  # a directory selects every live file
    a, b = result["configurations"]
    assert a["files"] == [str(first), str(second)] and b["files"] == [str(other)]
    coverage = a["metrics"]["coverage"]
    assert coverage["unstable"] == ["q03", "q05"]
    assert [r["rate"] for r in coverage["runs"]] == [0.975, 0.975]
    assert coverage["mean"] == coverage["min"] == coverage["max"] == 0.975
    assert coverage["sd"] == 0 and coverage["estimate"] == 0.975
    paired = result["comparison"]["coverage"]
    assert (paired["only_a"], paired["only_b"], paired["mcnemar_p"]) == (0, 2, None)
    text = comparison.text(result)
    assert "unstable (2): q03, q05" in text and "Verdict" in text


def test_errors_fail_and_unassessed_turns_are_excluded(runs):
    _, save = runs
    extra = [
        detail("e1", True, error="timeout"),
        detail("e2", None, error="previous_turn_failed", kind="unknown", success=None),
        detail("m1", None, kind="manual", success=None),
        detail("u1", None, kind="unknown", success=True),
    ]
    path = save("a", set(IDS), extra=extra)
    metrics = comparison.analyze([path])["configurations"][0]["metrics"]
    assert metrics["coverage"]["questions"] == 41
    assert metrics["coverage"]["runs"][0]["passed"] == 40
    assert metrics["success"]["questions"] == 43
    assert metrics["success"]["runs"][0]["passed"] == 41


def test_mismatched_datasets_are_rejected(runs):
    root, save = runs
    a = save("a", set(IDS))
    b = save("b", set(IDS), manifest="n" * 64)
    with pytest.raises(ValueError, match="different datasets"):
        comparison.analyze([a, b])
    (root / "empty").mkdir()
    with pytest.raises(ValueError, match="No live run"):
        comparison.analyze([root / "empty"])


def test_cli_prints_json(runs, monkeypatch, capsys):
    _, save = runs
    a = save("a", set(IDS))
    monkeypatch.setattr(sys, "argv", ["benchmark", "compare", str(a), str(a), "--json"])
    cli.main()
    result = json.loads(capsys.readouterr().out)
    assert len(result["configurations"]) == 1 and result["configurations"][0]["files"] == [str(a)]


def test_same_model_at_another_endpoint_is_another_configuration(runs):
    _, save = runs
    legacy = save("a", set(IDS))
    hetzner = {"base_url": comparison.HETZNER_URL, "embedding_base_url": comparison.HETZNER_URL}
    recorded = save("b", set(IDS))
    elsewhere = save("c", set(IDS))
    for path, urls in ((recorded, hetzner), (elsewhere, dict(hetzner, base_url="https://x/v1"))):
        record = json.loads(path.read_bytes())
        path.write_text(json.dumps({**record, "endpoint": {**urls, "json_mode": True}}))
    # A run from before profiles used the Hetzner endpoint, so it joins the recorded one.
    grouped = comparison.analyze([legacy, recorded, elsewhere])["configurations"]
    assert [len(c["files"]) for c in grouped] == [2, 1]
    assert grouped[1]["base_url"] == "https://x/v1"


def test_run_dates_and_notice(runs):
    _, save = runs
    late = "2026-12-15T00:30:00+01:00"  # still 14 December in UTC
    a = save("a", set(IDS), started="2026-12-14T00:48:00+00:00")
    b = save("b", set(IDS), model="chat-b", started=late)
    result = comparison.analyze([a, b])
    assert [c["run_dates"] for c in result["configurations"]] == [
        {"first": "2026-12-14", "last": "2026-12-14"}
    ] * 2
    assert not result["different_dates"] and comparison.DATE_NOTICE not in comparison.text(result)
    c = save("c", set(IDS), model="chat-b", started="2026-12-16T09:00:00+00:00")
    result = comparison.analyze([a, b, c])
    assert result["different_dates"]
    assert result["configurations"][1]["run_dates"] == {"first": "2026-12-14", "last": "2026-12-16"}
    text = comparison.text(result)
    assert "   dates 2026-12-14\n" in text and "   dates 2026-12-14 to 2026-12-16" in text
    assert comparison.DATE_NOTICE in text and "letztes Jahr" in text
    # Repeats of one configuration on two days compare nothing, so no notice.
    alone = comparison.analyze([b, c])
    assert not alone["different_dates"] and len(alone["configurations"]) == 1
    unknown = comparison.analyze([save("d", set(IDS))])
    assert unknown["configurations"][0]["run_dates"] is None
    assert "   dates unknown" in comparison.text(unknown)
