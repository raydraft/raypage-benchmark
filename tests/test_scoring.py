import json
from hashlib import sha256

import pytest

from benchmark import raypage
from benchmark.report import report
from benchmark.scoring import REFUSAL, check_turn, contains, score
from benchmark.stack import APP, BASELINE


@pytest.mark.parametrize(
    ("answer", "target", "matches"),
    [
        ("1.842,37 €", "1842,37 EUR", True),
        ("1842,37 Euro", "1.842,37 EUR", True),
        ("-342,37 EUR", "342,37 EUR", False),
        ("1.342,37 EUR", "342,37 EUR", False),
        ("300 EUR", "300 kWh", False),
        ("1.3.2024", "01.03.2024", True),
        ("03.01.2024", "01.03.2024", False),
        ("Leonard", "Leon", False),
        ("Zitat [5]", "5", False),
    ],
)
def test_values(answer, target, matches):
    assert contains(answer, target) == matches


def test_quote_must_be_on_correct_page():
    ref = {"kind": "multi", "expected": ["214,72 EUR"], "evidence": [["a", 1], ["b", 2]]}
    row = {
        "id": "q",
        "answer": "214,72 EUR weniger [1] [2]",
        "citations": [
            {"id": 1, "document": "a", "page": 1, "quote": "Die Prognose"},
            {"id": 2, "document": "b", "page": 2, "quote": "Der Bescheid"},
        ],
    }
    pages = {"a:1": ["Die Prognose ist da"], "b:2": ["Der Bescheid liegt vor"]}
    assert check_turn(row, ref, pages)["all_pages"]
    row["citations"][1]["page"] = 1
    result = check_turn(row, ref, pages)
    assert result["invalid_quotes"] == 1 and not result["all_pages"]
    assert result["matched"] == 1 and result["needs_review"]


def test_fixture_cannot_be_scored(tmp_path):
    for name in ("manifest", "references", "fixture"):
        (tmp_path / f"{name}.json").write_text('{"mode":"fixture"}')
    with pytest.raises(ValueError, match="fixture"):
        score(tmp_path, tmp_path / "fixture.json")


def test_report_preserves_errors_and_missing_usage(tmp_path):
    def save(name, data):
        content = json.dumps(data).encode()
        (tmp_path / f"{name}.json").write_bytes(content)
        return sha256(content).hexdigest()

    ref = {"kind": "single", "expected": ["Leon"], "evidence": [["doc", 1]]}
    labels = save("references", {"documents": {}, "cases": {"a": ref, "b": ref}})
    turns = [
        {"id": i, "account": "owner", "question": "Who?", "follow_up": False} for i in ("a", "b")
    ]
    digest = save("manifest", {"turns": turns, "references_sha256": labels})
    run = {
        "manifest_sha256": digest,
        "mode": "live",
        "profile": BASELINE,
        "image": APP,
        "reasoning_effort": "low",
        "pages": {},
        "imports": [],
        "observations": [
            {
                "id": "a",
                "answer": "Leon <script>alert(1)</script>",
                "seconds": 1,
                "usage": {"total_tokens": 18, "input_tokens": None},
            },
            {"id": "b", "error": "timeout", "seconds": 2},
        ],
    }
    save("output", run)
    result = score(tmp_path, tmp_path / "output.json")
    assert result["errors"] == 1 and result["turns"] == 2
    assert result["value_hits"] == 1 and result["values"] == 2
    assert result["chat_usage"] == {"total_tokens": 18} and result["missing_usage"] == 1
    with pytest.raises(SystemExit, match="No live run"):
        report(tmp_path)
    save("live-01", {})
    save("live-02", run)
    save("fixture-03", {})
    summary = report(tmp_path)
    assert "Responses  1/2" in summary and "Errors 1" in summary
    html = (tmp_path / "live-02.html").read_text()
    assert "&lt;script&gt;" in html and "<script>alert" not in html
    assert "timeout" in html and html.count("<details ") == 2
    assert report(tmp_path / "live-02.json") == summary
    run["observations"].pop()
    save("output", run)
    with pytest.raises(ValueError, match="Incomplete"):
        score(tmp_path, tmp_path / "output.json")
    assert result["median_seconds"] == result["p95_seconds"] == 1


def test_progress_is_separate_from_results(monkeypatch, capsys):
    monkeypatch.setattr(raypage, "monotonic", lambda: 25)
    raypage.progress("Questions", 2, 10, 5)
    captured = capsys.readouterr()
    assert not captured.out
    assert "Questions 2/10 | 20s elapsed | ~1:20 left" in captured.err


def test_partial_is_not_a_refusal():
    ref = {"kind": "partial", "evidence": [], "expected": ["Leon"]}
    row = {"id": "q", "answer": f"Leon. {REFUSAL}"}
    result = check_turn(row, ref, {})
    assert not result["refusal"] and result["needs_review"]
    row["answer"] = REFUSAL
    assert check_turn(row, ref, {})["refusal"]


def test_person_overprediction():
    ref = {"kind": "multi", "evidence": [], "expected": ["Leon"]}
    row = {"id": "q", "answer": "Julia, Leon und Emma."}
    assert check_turn(row, ref, {})["extra_people"] == ["Emma", "Julia"]


def test_difference():
    ref = {"kind": "multi", "evidence": [], "expected": ["214,72 EUR", "weniger"]}
    assert check_turn({"id": "q", "answer": "-214,72 €"}, ref, {})["matched"] == 2
    assert contains("EUR 1.500,00", "1500 EUR")
    assert contains("216,– €", "216,00 EUR")
    assert contains("2 ct", "2,00 Cent")
    assert not contains("5 Personen", "5 Mitgliedschaften")
    assert contains("fünf aktive Mitgliedschaften", "5 Mitgliedschaften")


def test_quote_can_match_ocr_but_differ_from_original():
    ref = {"kind": "single", "evidence": [["doc", 1]], "expected": ["Julia"]}
    row = {
        "id": "q",
        "answer": "Julio [1]",
        "citations": [{"id": 1, "document": "doc", "page": 1, "quote": "Julio Bergmann"}],
    }
    sources = {
        "doc": {
            "issuer": "Sender",
            "date": "01.01.2026",
            "subject": "Membership",
            "pages": ["Julia Bergmann"],
        }
    }
    result = check_turn(row, ref, {"doc:1": ["Julio Bergmann"]}, sources)
    assert result["invalid_quotes"] == 0 and result["source_text_differences"] == 1
