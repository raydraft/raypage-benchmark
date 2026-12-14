import json
from hashlib import sha256
from pathlib import Path

import pytest

from benchmark import corpus, traces
from benchmark.diagnostics import analyze, diagnose
from benchmark.rubric import resolve
from benchmark.scoring import REFUSAL
from benchmark.stack import APP, BASELINE

NUMBERS = "Eine Aussage mit nicht belegten Zahlen wurde ausgelassen."
CORRECT = "Das Sommerfest des TSV findet am 20. Juni statt."


@pytest.fixture
def dataset(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus, "render", lambda doc, identity: (b"pdf", doc.pages, "test"))
    root = tmp_path / "v1"
    corpus.generate(root, suite="household", seed=431)
    manifest = (root / "manifest.json").read_bytes()
    spec = json.loads(manifest)
    rules = resolve(spec, json.loads((root / "references.json").read_bytes()))
    run = {
        "manifest_sha256": sha256(manifest).hexdigest(),
        "mode": "live",
        "profile": BASELINE,
        "image": APP,
        "reasoning_effort": "low",
        "pages": {},
        "imports": [],
        "observations": [
            {"id": t["id"], "seconds": 1, "answer": REFUSAL, "warnings": []} for t in spec["turns"]
        ],
    }
    return root, spec, rules, run


def answer_call(question, pages, paragraphs=(), insufficient=False):
    excerpts = [{"id": i, "document": d, "page": p} for i, (d, p) in enumerate(pages, 1)]
    user = {"conversation_context": [], "question": question, "source_excerpts": excerpts}
    model = {
        "insufficient": insufficient,
        "paragraphs": [{"text": t, "sources": [{"id": 1, "quote": "q"}]} for t in paragraphs],
    }
    return {
        "kind": "chat",
        "request": {"messages": [{"role": "user", "content": json.dumps(user)}]},
        "response": {"choices": [{"message": {"content": "```json\n" + json.dumps(model)}}]},
    }


def save(root, run, trace=None):
    if trace is not None:
        content = traces.encode(trace)
        (root / "trace-example.json").write_bytes(content)
        run = {**run, "trace_sha256": sha256(content).hexdigest()}
    path = root / "live-example.json"
    path.write_text(json.dumps(run))
    return path


@pytest.fixture
def scenario(dataset):
    """One turn per cause, all other turns without a recorded model call."""
    root, spec, rules, run = dataset
    rows = {row["id"]: row for row in run["observations"]}
    question = {t["id"]: t["question"] for t in spec["turns"]}
    evidence = {k: [tuple(p) for p in rules[k]["evidence"]] for k in rules}
    calls = {
        # The model answered correctly; Raypage discarded the answer.
        "C27": answer_call(question["C27"], evidence["C27"], [CORRECT, "Noch 99 Gäste."]),
        # Evidence was never retrieved.
        "C24": answer_call(question["C24"], [("elsewhere", 1)], ["Unbekannt."]),
        "C28": answer_call(question["C28"], evidence["C28"], insufficient=True),
        "C29": answer_call(question["C29"], evidence["C29"], ["Etwas.", "Noch 7 Euro."]),
        "C07": answer_call(question["C07"], evidence["C07"], ["Etwas anderes."]),
    }
    rows["C27"]["warnings"] = [NUMBERS]
    rows["C29"].update(answer="Etwas. [1]", warnings=[NUMBERS])
    rows["C07"]["answer"] = "Etwas anderes. [1]"
    rows["C01"] = {"id": "C01", "seconds": 1, "error": "chat returned HTTP 502"}
    run["observations"] = list(rows.values())
    search = {"kind": "embeddings", "embedding": {"inputs": 1, "input": question["C24"]}}
    trace = {
        "trace_version": traces.VERSION,
        "import_calls": 0,
        "unreadable_lines": 0,
        "unmapped": [],
        "turns": [
            {
                "id": t["id"],
                "embedding": search if t["id"] == "C24" else None,
                "chat": calls.get(t["id"]),
            }
            for t in spec["turns"]
        ],
    }
    return root, run, trace


def test_trace_attributes_each_failure(scenario):
    root, run, trace = scenario
    report = analyze(save(root, run, trace))
    assert report["mode"] == "trace" and report["notice"] is None
    d = {row["id"]: row for row in report["details"]}
    expected = {
        "C01": "technical_error",
        "W13": "no_model_call",
        "C24": "retrieval_miss",
        "C28": "model_insufficient",
        "C27": "validator_removed_correct",
        "C29": "validator_removed_other",
        "C07": "model_answer",
    }
    assert {k: d[k]["cause"] for k in expected} == expected
    assert d["C27"]["raw_outcome"] == "correct" and d["C27"]["produced"] == 2
    assert d["C27"]["kept"] == 0 and d["C27"]["retrieved"] is True
    assert (d["C29"]["produced"], d["C29"]["kept"]) == (2, 1)
    assert d["C24"]["retrieved"] is False and d["C24"]["missing_pages"]
    assert d["C24"]["query"].startswith("Wann wurde Emma") and d["C27"]["query"] is None
    assert d["C28"]["insufficient"] is True and d["W13"]["model_call"] is False
    assert report["validator_removed_correct"] == 1
    assert report["paragraphs"] == {"produced": 6, "kept": 2}
    retrieval = report["retrieval"]
    assert retrieval["retrieved"] == 4 and retrieval["requires_evidence"] > 100
    assert retrieval["without_model_call"] == retrieval["requires_evidence"] - 5
    causes = report["causes"]
    assert causes["all"]["validator_removed_correct"] == 1
    assert causes["original"]["technical_error"] == 1 and causes["variants"]["technical_error"] == 0
    assert sum(causes["all"].values()) == report["failures"]
    text = diagnose(root / "live-example.json")
    assert "validator_removed_correct" in text and "Retrieval recall 4/" in text
    assert CORRECT not in text and "Etwas" not in text
    assert "Etwas" not in diagnose(root, as_json=True)


def test_output_only_without_trace(scenario):
    root, run, _ = scenario
    report = analyze(save(root, run))
    assert report["mode"] == "output" and report["notice"] == "no trace recorded for this run"
    d = {row["id"]: row["cause"] for row in report["details"]}
    assert d["C01"] == "technical_error"
    assert d["C27"] == "refusal_validator" and d["C24"] == "refusal_unexplained"
    assert d["C29"] == "shortened_by_validator" and d["C07"] == "answered"
    split = report["coverage_split"]
    assert split["technical_error"] == 1 and split["shortened_by_validator"] == 1
    assert "retrieval" not in report
    assert "from the output alone" in diagnose(root)


@pytest.mark.parametrize("change", ["tamper", "delete", "reorder"])
def test_unverified_trace_falls_back(scenario, change):
    root, run, trace = scenario
    if change == "reorder":
        trace["turns"].reverse()
    path = save(root, run, trace)
    if change == "tamper":
        (root / "trace-example.json").write_text("{}")
    elif change == "delete":
        (root / "trace-example.json").unlink()
    report = analyze(path)
    assert report["mode"] == "output"
    assert "trace-example.json" in report["notice"]


def test_optional_frozen_output_split():
    path = Path("runs/v1/live-20261214T004817378687.json")
    if not path.exists():
        pytest.skip("Private live observations not distributed")
    report = analyze(path)
    assert report["mode"] == "output"
    assert report["coverage_split"] == {
        "technical_error": 0,
        "refusal_validator": 11,
        "refusal_unexplained": 11,
        "shortened_by_validator": 10,
        "missing_value": 7,
        "missing_page": 1,
        "rejected_on_review": 0,
    }


def test_validator_is_blamed_only_for_dropped_paragraphs(scenario):
    root, run, trace = scenario
    row = next(row for row in run["observations"] if row["id"] == "C27")
    # Both paragraphs survived, so the wrong final answer is not the validator's doing,
    # even though the model's own text would have been judged correct.
    row.update(answer="Etwas. [1]\n\nNoch etwas. [1]", warnings=[])
    d = {item["id"]: item for item in analyze(save(root, run, trace))["details"]}
    assert d["C27"]["raw_outcome"] == "correct"
    assert (d["C27"]["produced"], d["C27"]["kept"]) == (2, 2)
    assert d["C27"]["cause"] == "model_answer"


def test_report_shows_causes(scenario):
    from benchmark.rescore import rescore

    root, run, trace = scenario
    path = save(root, run, trace)
    rescore(path)
    html = path.with_name(f"scoring-2-{path.stem}.html").read_text()
    assert "Failure causes · from the recorded trace" in html
    assert "Cause · Validator removed a correct answer · paragraphs 2 → 0" in html
    assert "before validation Correct required facts" in html
    assert 'value=".cause-retrieval_miss"' in html and "cause-validator_removed_correct" in html
    assert "search “Wann wurde Emma" in html
    # Without a trace the report says what the output alone can and cannot show.
    path.with_name("trace-example.json").unlink()
    rescore(path, replace=True)
    html = path.with_name(f"scoring-2-{path.stem}.html").read_text()
    assert "Failure causes · from the output alone" in html and "Record one with --trace" in html
    assert "Cause · Refusal without a warning" in html
