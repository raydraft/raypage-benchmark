"""Coverage ranges, persistent adjudications and technical errors as failures."""

import json

import pytest
from test_scoring_v2 import dataset, rules  # noqa: F401  (shared fixtures)

from benchmark.adjudication import FILE, digest, index, key
from benchmark.analysis import measures
from benchmark.report_v2 import ratio, render
from benchmark.rescore import adjudicate, compare, evaluate
from benchmark.scoring import REFUSAL

EQUATION = "TSV 72,00 EUR + Schwimmverein 90,00 EUR = 162,00 EUR zusammen für Leon 2026."
KINDS = {"C16": "multi", "C30": "partial", "D05.1": "unknown", "D01.1": "manual"}


def cited(ref, answer, **row):
    """A turn whose single required page is verified, so only the values decide coverage."""
    ref = dict(ref, evidence=[["d", 1]], alternatives=[])
    row = {
        "id": "C16",
        "answer": answer + " [1]",
        "citations": [{"id": 1, "document": "d", "page": 1, "quote": "x"}],
        **row,
    }
    return row, ref, {"d:1": ["x"]}, {"d": {"pages": ["x"]}}


def entry(verdict, case="C16", name="0" * 64, note=""):
    return {"key": name, "case": case, "verdict": verdict, "note": note}


def turns(path):
    return json.loads((path.parent / "manifest.json").read_bytes())["turns"]


def keyed(path, answers, rules):  # noqa: F811
    """Write answers into the run and return their adjudication keys."""
    run = json.loads(path.read_bytes())
    questions = {t["id"]: t["question"] for t in turns(path)}
    for row in run["observations"]:
        if row["id"] in answers:
            row["answer"] = answers[row["id"]]
    path.write_text(json.dumps(run))
    return {k: key(k, questions[k], rules[k], a) for k, a in answers.items()}


def test_key_is_stable_and_bound_to_case_and_answer():
    ref = {"kind": "single", "expected": ["90,00 EUR"]}
    name = key("C29", "Wie hoch ist der Beitrag?", ref, "  Emmas Beitrag:  90,00 EUR. ")
    assert name == "1a761cb397e9f8216a9f1dc3a796d7292af30ec4f0fbc01f6bcfa97f72d5b3b9"
    assert key("C29", "Wie hoch ist der Beitrag?", ref, "emmas beitrag: 90,00 eur.") == name
    for changed in (
        key("C30", "Wie hoch ist der Beitrag?", ref, "Emmas Beitrag: 90,00 EUR."),
        key("C29", "Wie hoch war der Beitrag?", ref, "Emmas Beitrag: 90,00 EUR."),
        key(
            "C29", "Wie hoch ist der Beitrag?", dict(ref, kind="multi"), "Emmas Beitrag: 90,00 EUR."
        ),
        key("C29", "Wie hoch ist der Beitrag?", dict(ref, expected=["9 EUR"]), "Emmas: 90,00 EUR."),
        key("C29", "Wie hoch ist der Beitrag?", dict(ref, criterion="x"), "Emmas: 90,00 EUR."),
        key("C29", "Wie hoch ist der Beitrag?", ref, "Emmas Beitrag: 90,01 EUR."),
    ):
        assert changed != name


def test_shipped_file_has_no_verdicts():
    assert FILE.read_text(encoding="utf-8") == "key\tcase\tverdict\tnote\n"
    assert index(FILE, KINDS) == {}


@pytest.mark.parametrize(
    "entries,message",
    [
        ([entry("correct_partial")], "does not apply to multi"),
        ([entry("justified_uncertainty")], "does not apply to multi"),
        ([entry("correct", "C30")], "does not apply to partial"),
        ([entry("correct", "D05.1")], "does not apply to unknown"),
        ([entry("wrong")], "Unknown verdict"),
        ([entry("correct", name="abc")], "Invalid adjudication key"),
        ([entry("correct"), entry("incorrect")], "Conflicting adjudications"),
        ([entry("correct"), entry("correct", "C29")], "Conflicting adjudications"),
    ],
)
def test_invalid_entries_rejected(entries, message):
    with pytest.raises(ValueError, match=message):
        index(entries, KINDS)


def test_pending_rows_are_skipped():
    # `adjudicate` prints rows without a verdict. They stay open until one is filled in.
    assert index([entry("")], KINDS) == {}
    assert index([entry(""), entry("correct")], KINDS)["0" * 64]["verdict"] == "correct"
    with pytest.raises(ValueError, match="Invalid adjudication key"):
        index([entry("", name="abc")], KINDS)


def test_valid_entries_by_kind(tmp_path):
    entries = [
        entry("correct_partial", "C30", "1" * 64),
        entry("justified_uncertainty", "D05.1", "2" * 64),
        entry("correct", "D01.1", "3" * 64),
        entry("incomplete", "D01.1", "4" * 64),
        entry("correct", "X99", "5" * 64),  # another suite or dataset
        entry("correct", "C16", "6" * 64),
        entry("correct", "C16", "6" * 64, "same verdict twice"),
    ]
    assert len(index(entries, KINDS)) == 6
    path = tmp_path / "adjudications.tsv"
    lines = ["\t".join(e[c] for c in ("key", "case", "verdict", "note")) for e in entries]
    path.write_text("key\tcase\tverdict\tnote\n" + "\n".join(lines) + "\n")
    assert index(path, KINDS) == index(entries, KINDS)
    path.write_text("key\tcase\tverdict\n")
    with pytest.raises(ValueError, match="columns"):
        index(path, KINDS)


def test_open_coverage_and_verdicts(rules):  # noqa: F811
    d = evaluate(*cited(rules["C16"], EQUATION))
    assert d["statuses"] == ["review"] and d["outcome"] == "manual" and d["success"] is None
    assert d["coverage_open"] and not d["covered"] and not d["covered_auto"]
    assert not d["adjudicated"] and d["auto_outcome"] == "manual"
    confirmed = evaluate(*cited(rules["C16"], EQUATION), entry("correct", note="checked"))
    assert confirmed["covered"] and not confirmed["covered_auto"] and not confirmed["coverage_open"]
    assert confirmed["outcome"] == "correct" and confirmed["success"] is True
    assert confirmed["auto_outcome"] == "manual" and confirmed["adjudicated"]
    assert confirmed["note"] == "checked" and confirmed["statuses"] == ["review"]
    rejected = evaluate(*cited(rules["C16"], EQUATION), entry("incomplete"))
    assert not rejected["covered"] and rejected["success"] is False
    assert not rejected["coverage_open"]
    # A verdict also outranks a proven match, and a negative verdict removes coverage.
    proven = cited(rules["C16"], "Leon zahlt 2026 zusammen 162,00 EUR.")
    assert evaluate(*proven)["covered"] and not evaluate(*proven)["coverage_open"]
    assert not evaluate(*proven, entry("incorrect"))["covered"]
    # A confirming verdict vouches for every required fact, even one the rules call missing.
    missing = evaluate(*cited(rules["C16"], "Leon zahlt 2026 Beiträge."), entry("correct"))
    assert missing["outcome"] == "correct" and missing["statuses"] == ["missing"]
    assert missing["covered"] and not missing["covered_auto"]
    # It never replaces the page check.
    uncited = evaluate(*cited(rules["C16"], EQUATION)[:2], {}, {}, entry("correct"))
    assert uncited["success"] is True and not uncited["covered"]
    unverified = evaluate(*cited(rules["C16"], EQUATION)[:2], {}, {})
    assert not unverified["coverage_open"]
    measured = measures([d, confirmed, evaluate(*proven)])["coverage"]
    assert (measured["numerator"], measured["denominator"], measured["open"]) == (2, 3, 1)
    assert ratio(measured) == "2–3/3" and ratio(dict(measured, open=0)) == "2/3"


def test_never_on_errors_refusals_or_other_cases(rules):  # noqa: F811
    for row in ({"error": "timeout"}, {"answer": REFUSAL}, {"id": "C29"}):
        args = cited(rules["C16"], EQUATION)
        args[0].update(row)
        with pytest.raises(ValueError, match="cannot apply"):
            evaluate(*args, entry("correct"))


def test_errors_fail_but_keep_their_label(rules):  # noqa: F811
    for error in ("timeout", "previous_turn_failed"):
        d = evaluate({"id": "C16", "error": error}, rules["C16"], {}, {})
        assert d["outcome"] == d["auto_outcome"] == "unavailable"
        assert d["success"] is False and d["covered"] is False and not d["coverage_open"]


def test_compare_applies_only_matching_entries(dataset, rules):  # noqa: F811
    answers = {
        "C29": "Emmas Schwimmbeitrag beträgt für 2026 90,00 EUR.",
        "D01.1": "Julia war bis Ende 2025 Mitglied im TSV.",
        "C16": EQUATION,
    }
    keys = keyed(dataset, answers, rules)
    base, *_ = compare(dataset, [])
    assert base["adjudications"] == {"applied": 0, "overrides": []}
    assert base["adjudications_sha256"] == digest([])
    d = {row["id"]: row for row in base["details"]}
    assert d["C29"]["outcome"] == "correct" and d["D01.1"]["outcome"] == "manual"
    assert d["C29"]["key"] == keys["C29"] and d["D01.1"]["success"] is None
    assert adjudicate(dataset).splitlines() == [
        f"{keys['C16']}\tC16\t\t",
        f"{keys['D01.1']}\tD01.1\t\t",
    ]
    entries = [
        entry("incorrect", "C29", keys["C29"], "fee belongs to Leon"),
        entry("correct", "D01.1", keys["D01.1"]),
    ]
    unrelated = [entry("correct", "C16", "f" * 64), entry("incorrect", "X01", "e" * 64)]
    result, *_ = compare(dataset, entries)
    assert result["adjudications"] == {"applied": 2, "overrides": ["C29"]}
    assert result["adjudications_sha256"] == digest(entries) != base["adjudications_sha256"]
    d = {row["id"]: row for row in result["details"]}
    assert d["C29"]["outcome"] == "incorrect" and d["C29"]["auto_outcome"] == "correct"
    assert d["C29"]["success"] is False and d["D01.1"]["success"] is True
    assert result["metrics"]["manual"]["numerator"] == base["metrics"]["manual"]["numerator"] - 1
    # Entries for other answers, cases or runs change nothing, not even the hash.
    assert compare(dataset, entries + unrelated)[0] == result
    # Confirming a decided label is not an override.
    agreed, *_ = compare(dataset, [entry("correct", "C29", keys["C29"])])
    assert agreed["adjudications"] == {"applied": 1, "overrides": []}


def test_errors_count_as_failures(dataset, rules):  # noqa: F811
    run = json.loads(dataset.read_bytes())
    for row, turn in zip(run["observations"], turns(dataset), strict=True):
        if "dialogue" in turn:
            row.clear()
            first = not turn["follow_up"]
            row.update(
                id=turn["id"], seconds=1, error="HTTP 502" if first else "previous_turn_failed"
            )
        elif row["id"] == "V01":
            row.update(error="timeout")
    dataset.write_text(json.dumps(run))
    result, *_ = compare(dataset, [])
    m = result["metrics"]
    errors = 41
    assert (m["errors"]["numerator"], m["errors"]["denominator"]) == (errors, 140)
    assert m["success"]["denominator"] + m["success"]["unassessed"] == 140
    details = result["details"]
    failed = [d for d in details if d["error"]]
    assert len(failed) == errors and all(d["success"] is False for d in failed)
    evidence = sum(bool(d["requires_evidence"]) for d in details)
    for name in ("documents", "pages", "verified_pages"):
        assert m[name]["denominator"] == evidence and m[name]["unassessed"] == 0
    assert m["completeness"]["denominator"] + m["completeness"]["unassessed"] == sum(
        bool(d["expected"]) for d in details
    )
    slots = sum(len(d["statuses"]) for d in details)
    assert m["value_recall"]["denominator"] + m["value_recall"]["unassessed"] == slots
    # Behavior of a returned response excludes technical errors.
    returned = [d for d in details if not d["error"]]
    assert m["manual"]["denominator"] == len(returned)
    assert m["false_refusals"]["denominator"] == sum(bool(d["expected"]) for d in returned)
    calculations = [d for d in details if d["requires_calculation"]]
    assert m["calculation"]["denominator"] == sum(
        d["calculation_correct"] is not None for d in calculations if not d["error"]
    )
    chats = result["dialogues"]
    assert {k: chats["complete"][k] for k in ("numerator", "denominator", "unassessed")} == {
        "numerator": 0,
        "denominator": 10,
        "unassessed": 0,
    }
    assert chats["chats"]["D01"] == {
        "success": False,
        "first_failure": 1,
        "possible_follow_on": [2, 3, 4],
        "unassessed_rounds": [],
    }
    assert all(chats["by_round"][n]["denominator"] == 10 for n in "1234")
    assert result["pairs"]["counts"]["unassessed"] == 0
    v01 = next(d for d in details if d["id"] == "V01")
    assert v01["covered_pair"] == "both_fail"


def test_report_shows_ranges_verdicts_and_keys(dataset, rules):  # noqa: F811
    keys = keyed(
        dataset,
        {"C29": "Emmas Schwimmbeitrag beträgt für 2026 90,00 EUR.", "D01.2": "Ja."},
        rules,
    )
    entries = [entry("incorrect", "C29", keys["C29"], "Mixed up <names>")]
    result, run, refs, turns = compare(dataset, entries)
    result["metrics"]["coverage"].update(numerator=3, open=2)
    html = render(dataset, result, run, refs, turns)
    for text in (
        "<dd>3–5/107</dd>",
        "<dt>Content success</dt>",
        "<dt>Technical errors</dt>",
        "<dt>Open manual turns</dt>",
        "<dt>False refusals</dt>",
        "Adjudicated Content error · automatic Correct required facts · Mixed up &lt;names&gt;",
        f"Adjudication key <code>{keys['D01.2']}</code>",
        "Adjudications applied 1. Overrides of a decided automatic label C29.",
        "adjudications_sha256",
        '<option value=".adjudicated">Adjudicated turns</option>',
        '<option value=".open">Open for adjudication</option>',
    ):
        assert text in html, text
    assert f"<code>{keys['C29']}</code>" not in html
