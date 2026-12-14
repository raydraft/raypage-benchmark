"""A fixed set of differently phrased answers. It measures the judge and must not tune it."""

import csv
import json
from pathlib import Path

import pytest

from benchmark import corpus
from benchmark.analysis import SUCCESS
from benchmark.judgments import judge
from benchmark.rubric import resolve
from benchmark.scoring import REFUSAL
from benchmark.values import equations

FAILURES = {"incorrect", "incomplete", "false_refusal"}
# Correct answers with a success outcome, measured after the equation and "=" clause fixes.
# Raise this number when the judge improves. Never lower it, and never add patterns for this set.
RECOGNIZED = 45

with Path(__file__).with_name("judge_cases.tsv").open(encoding="utf-8", newline="") as stream:
    CASES = [
        (row["case"], row["expect"], row["answer"].replace("\\n", "\n"))
        for row in csv.DictReader(stream, delimiter="\t")
    ]


@pytest.fixture(scope="module")
def rules(tmp_path_factory):
    root = tmp_path_factory.mktemp("judge") / "v1"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(corpus, "render", lambda doc, identity: (b"pdf", doc.pages, "test"))
        corpus.generate(root, suite="household", seed=431)
    return resolve(
        *[json.loads((root / name).read_bytes()) for name in ("manifest.json", "references.json")]
    )


@pytest.mark.parametrize("key,expect,answer", CASES)
def test_judge_cases(rules, key, expect, answer):
    outcome = judge(answer, rules[key])["outcome"]
    if expect == "correct":
        assert outcome not in FAILURES
    elif expect == "wrong":
        assert outcome not in SUCCESS
    else:
        # Known limit of scoring 2: only the required facts are checked, so a wrong
        # additional claim next to a correct required value is not detected.
        assert expect == "extra_claim" and outcome == "correct"


def test_recognition_ratchet(rules):
    correct = [(k, a) for k, e, a in CASES if e == "correct"]
    assert len(correct) == 66
    recognized = sum(judge(a, rules[k])["outcome"] in SUCCESS for k, a in correct)
    assert recognized >= RECOGNIZED


def test_year_labels_are_not_operands(rules):
    for key, answer in (
        ("E03", "Der Verbrauch 2024 + 2025 = 6.100 kWh insgesamt."),
        ("E04", "Stromkosten 2024 + 2025 = 2.124,00 EUR insgesamt."),
    ):
        result = judge(answer, rules[key])
        assert not result["invalid_equation"] and result["outcome"] == "manual"
    assert list(equations("2024 + 2025 = 6.100 kWh")) == []
    assert list(equations("1899 + 2 = 1.901 EUR")) == [("1901_eur", True)]
    assert list(equations("2024,00 EUR + 1 EUR = 2.025,00 EUR")) == [("2025_eur", True)]
    assert list(equations("2.024 + 1 = 2.026 EUR")) == [("2026_eur", False)]


def test_negative_results(rules):
    answer = (
        "Der Erstbescheid 2024 lag 214,72 EUR unter der Prognose.\n"
        "Berechnung: 3.627,45 − 3.842,17 = -214,72 EUR."
    )
    result = judge(answer, rules["T01"])
    assert result["outcome"] == "correct" and result["calculation_correct"] is True
    assert list(equations("3.627,45 - 3.842,17 = −214,72 EUR")) == [("-214.72_eur", True)]
    assert list(equations("3.627,45 - 3.842,17 = -200,00 EUR")) == [("-200_eur", False)]
    wrong = judge(answer.replace("-214,72", "-200,00"), rules["T01"])
    assert wrong["invalid_equation"] and wrong["outcome"] == "incorrect"
    # The sign of the result does not override the direction slot.
    upward = judge(answer.replace("unter", "über"), rules["T01"])
    assert upward["outcome"] not in SUCCESS


def test_equation_clause_needs_review(rules):
    answer = "TSV 72,00 EUR + Schwimmverein 90,00 EUR = 162,00 EUR zusammen für Leon 2026."
    result = judge(answer, rules["C16"])
    assert result["statuses"] == ["review"] and result["outcome"] == "manual"
    proven = judge("Leon zahlt 2026 zusammen 162,00 EUR. " + answer, rules["C16"])
    assert proven["statuses"] == ["found"]
    assert judge("72 EUR + 36 EUR = 108 EUR", rules["C29"])["statuses"] == ["missing"]


def test_lone_equation_is_a_correct_calculation(rules):
    result = judge("1.842,37 EUR - 1.500,00 EUR = 342,37 EUR", rules["W03"])
    assert result["calculation_correct"] is True and result["outcome"] == "manual"
    wrong = judge("1.842,37 EUR - 1.500,00 EUR = 300,00 EUR", rules["W03"])
    assert wrong["calculation_correct"] is False and wrong["outcome"] == "incorrect"


def test_refusal_on_a_manual_task_is_a_false_refusal(rules):
    # Manual tasks have a documented answer, so a full refusal needs no human decision.
    for key in ("D01.1", "D01.2", "D01.3", "D08.4"):
        assert rules[key]["kind"] == "manual"
        assert judge(REFUSAL, rules[key])["outcome"] == "false_refusal"
        assert judge("Ja, das ist belegt.", rules[key])["outcome"] == "manual"
