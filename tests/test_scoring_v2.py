import json
from hashlib import sha256
from pathlib import Path

import pytest

from benchmark import corpus
from benchmark.analysis import dialogues, measures, pairs, warnings
from benchmark.judgments import judge
from benchmark.rescore import compare, evaluate, evidence, rescore
from benchmark.rubric import resolve
from benchmark.scoring import REFUSAL
from benchmark.stack import APP, BASELINE
from benchmark.values import contains


@pytest.fixture
def dataset(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus, "render", lambda doc, identity: (b"pdf", doc.pages, "test"))
    root = tmp_path / "v1"
    corpus.generate(root, suite="household", seed=431)
    manifest = (root / "manifest.json").read_bytes()
    turns = json.loads(manifest)["turns"]
    run = {
        "manifest_sha256": sha256(manifest).hexdigest(),
        "mode": "live",
        "profile": BASELINE,
        "image": APP,
        "reasoning_effort": "low",
        "pages": {},
        "imports": [],
        "observations": [{"id": t["id"], "seconds": 1, "answer": REFUSAL} for t in turns],
    }
    path = root / "live-example.json"
    path.write_text(json.dumps(run))
    return path


@pytest.fixture
def rules(dataset):
    return resolve(
        *[
            json.loads((dataset.parent / name).read_bytes())
            for name in ("manifest.json", "references.json")
        ]
    )


@pytest.mark.parametrize(
    "text,target",
    [
        ("1 842,37 Euro", "1842,37 EUR"),
        ("1,842.37 €", "1.842,37 EUR"),
        ("EUR 1842.37", "1842,37 EUR"),
        ("216,– €", "216 EUR"),
        ("2 ct", "0,02 EUR"),
        ("fünf aktive Vereinsmitgliedschaften", "5 Mitgliedschaften"),
        ("3 Kilowattstunden", "3 kWh"),
        ("zwei Kilometer", "2 km"),
        ("1. März 2024", "01.03.2024"),
        ("2024-03-01", "01.03.2024"),
        ("1.3.24", "01.03.2024"),
        ("eine beschädigte Plombe", "beschädigt"),
        ("einen beschädigten Zustand", "beschädigt"),
        ("intakter Zustand", "intakt"),
        *((w, "mehr") for w in ["mehr", "höher", "gestiegen", "stieg", "stiegen"]),
        *((w, "weniger") for w in ["weniger", "niedriger", "gesunken", "sank", "sanken"]),
    ],
)
def test_exact_equivalents(text, target):
    assert contains(text, target)


@pytest.mark.parametrize(
    "text,target",
    [
        ("nicht beschädigt", "beschädigt"),
        ("unbeschädigten", "beschädigt"),
        ("Leonard", "Leon"),
        ("2 EUR", "2 Cent"),
        ("300 km", "300 kWh"),
        ("-342,37 €", "342,37 EUR"),
        ("1.342,37 €", "342,37 EUR"),
        ("342,371 EUR", "342,37 EUR"),
        ("1.3.1924", "01.03.2024"),
        ("3. Januar 2024", "01.03.2024"),
        ("5 Personen", "5 Mitgliedschaften"),
        ("nicht gesunken", "weniger"),
    ],
)
def test_no_fuzzy_values(text, target):
    assert not contains(text, target)


def test_directions_in_scope(rules):
    for text in ("Die Gesamtkosten sanken um 36 Euro.", "Die Kosten waren 36 EUR niedriger."):
        assert judge(text, rules["E02"])["outcome"] == "correct"
    for text in (
        "Die Kosten stiegen um 36 Euro.",
        "Die Kosten sanken nicht um 36 EUR.",
        "Der Verbrauch sank. Die Erstattung lag bei 36 €. Die Kosten stiegen.",
        "Die Kosten sanken um 36 kWh.",
        "Die Gesamtkosten sanken um 36 Euro. Die Kosten stiegen um 36 Euro.",
    ):
        assert judge(text, rules["E02"])["outcome"] != "correct"


def test_membership_states(rules):
    others = "Thomas ist beim TSV aktiv. Leon ist beim TSV und beim Schwimmverein aktiv. Emma ist im Schwimmverein aktiv. "
    ref = rules["C01"]
    assert (
        judge(
            others
            + "Julia ist im Schwimmverein aktiv. Julias Mitgliedschaft beim TSV ist beendet.",
            ref,
        )["outcome"]
        == "correct"
    )
    for claim in (
        "Julia.",
        "Julia ist nicht im Schwimmverein aktiv.",
        "Für Julia ist keine aktive Mitgliedschaft belegt.",
        "Julia ist beim TSV aktiv und Leon beim Schwimmverein.",
        "Julia hat die Mitgliedschaft im Schwimmverein beendet.",
    ):
        result = judge(others + claim, ref)
        assert result["statuses"][1] != "found"
        assert result["outcome"] != "correct"
    assert (
        judge(others + "Julia ist im Schwimmverein aktiv. Julia ist beim TSV aktiv.", ref)[
            "outcome"
        ]
        == "incorrect"
    )


@pytest.mark.parametrize(
    "key,answer",
    [
        (
            "C29",
            "Leon zahlt 2026 beim Schwimmverein 90 EUR. Emma zahlt 2026 beim Schwimmverein 180 EUR.",
        ),
        ("C12", "Julia hat beim TSV L-3120 und beim Schwimmverein S-8082."),
        ("C20", "TSV BG-771. Schwimmverein BG-770."),
        ("D03.3", "Im Erstbescheid 2023 vom 04.03.2024 wurden 3.627,45 EUR festgesetzt."),
        ("T09", "Für 2024 wurden 3.842,17 EUR festgesetzt. Die Prognose ist unbekannt."),
        ("T10", "Die Prognose für 2024 betrug 3.700,00 EUR."),
        ("W01", "Rechnung 1.842,37 EUR. Erstattung 1.500 EUR. Eigenanteil 342,37 EUR."),
        ("W03", "Die Versicherung erstattete 342,37 EUR. Der Eigenanteil beträgt 1.500 EUR."),
        ("W03", "Der Eigenanteil beträgt 342,37 EUR. Der Eigenanteil beträgt 1500 EUR."),
        ("D04.2", "Die Versicherung versprach maximal 1500 EUR."),
        ("D02.2", "2025 betrug der Verbrauch 2900 km."),
        ("W05", "Fällig am 05.03.2026. Überwiesen am 26.02.2026."),
        (
            "D05.1",
            "Emma wurde am 14.11.2026 eingeladen. Sie hat teilgenommen. Die Teilnahme ist nicht belegt.",
        ),
        ("D05.1", "Emma war am 11.11.2026 eingeladen. Ob sie erschien, ist nicht belegt."),
    ],
)
def test_wrong_associations(rules, key, answer):
    assert judge(answer, rules[key])["outcome"] not in (
        "correct",
        "justified_uncertainty",
        "correct_partial",
    )


@pytest.mark.parametrize(
    "key,ending",
    [("D10.3", "eine beschädigte Plombe"), ("E16", "einen beschädigten Zustand der Plombe")],
)
def test_seal(rules, key, ending):
    answer = f"Die Protokolle widersprechen sich. Protokoll A nennt die Plombe intakt, während Protokoll B {ending} beschreibt."
    assert judge(answer, rules[key])["outcome"] == "correct"
    assert judge(answer.replace("Protokoll A", "Protokoll B"), rules[key])["outcome"] != "correct"


def test_knowledge_boundaries(rules):
    answer = "Einladung zum Probetraining für Emma am 14.11.2026. Ob sie das Training besucht hat, ist nicht belegt."
    assert judge(answer, rules["D05.1"])["outcome"] == "justified_uncertainty"
    assert judge(answer, rules["C30"])["outcome"] == "correct_partial"
    assert judge(REFUSAL, rules["D05.1"])["outcome"] == "correct_refusal"
    assert judge(REFUSAL, rules["C30"])["outcome"] == "false_refusal"
    assert judge("Emma wurde am 14.11.2026 eingeladen.", rules["C30"])["outcome"] == "incomplete"
    assert judge("Vielleicht.", rules["D05.1"])["outcome"] == "manual"


def test_arithmetic_does_not_depend_on_sources_or_id(rules):
    answer = "Eigenanteil 342,37 EUR. 1.842,37 EUR - 1.500,00 EUR = 342,37 EUR"
    row = {"answer": answer, "id": "new"}
    d = evaluate(row, rules["V10"], {}, {})
    assert d["calculation_correct"] and d["complete"] and d["outcome"] == "correct"
    assert d["all_documents"] is d["all_pages"] is d["covered"] is False
    assert evaluate(dict(row, id="other"), rules["W03"], {}, {}) == dict(d, id="other")
    for expression in (
        answer.replace("1.500", "1.000"),
        answer.replace("1.500,00 EUR", "1.500,00 km"),
        "Eigenanteil 343 EUR",
    ):
        assert judge(expression, rules["V10"])["calculation_correct"] is False
    assert judge(REFUSAL, rules["V10"])["calculation_correct"] is None
    assert measures([d])["calculation"]["numerator"] == 1


def test_source_alternatives_do_not_mix():
    ref = {"evidence": [["a", 1], ["b", 1]], "alternatives": [[["c", 1], ["d", 1]]]}
    sources = {key: {"pages": ["first", "second"]} for key in "abcd"}
    pages = {f"{k}:{n}": [s] for k, v in sources.items() for n, s in enumerate(v["pages"], 1)}

    def check(a, b, page=1, quote="first"):
        row = {
            "answer": "Answer [1] [2]",
            "citations": [
                {"id": 1, "document": a, "page": 1, "quote": quote},
                {"id": 2, "document": b, "page": page, "quote": "second" if page == 2 else "first"},
            ],
        }
        return evidence(row, ref, pages, sources)

    assert check("c", "d")["all_pages"]
    assert not check("a", "d")["all_pages"]
    assert check("a", "b", 2)["all_documents"] and not check("a", "b", 2)["all_pages"]
    assert not check("a", "b", quote="other")["quotes"][0]["verified"]


def test_warning_categories():
    numbers = "Eine Aussage mit nicht belegten Zahlen wurde ausgelassen."
    sources = "Eine Aussage mit nicht überprüfbarem Quellenbeleg wurde ausgelassen."
    for messages, kind in [
        ([numbers], "numbers"),
        ([sources], "sources"),
        ([numbers, sources], "both"),
        (["other"], "unclassified"),
    ]:
        result = warnings({"answer": "x", "warnings": messages}, False)
        assert result["category"] == kind
        assert result["partially_discarded"] == (kind != "unclassified")
    assert warnings({"usage": {"output_tokens": 990}}, True)["refusal_without_warning"]


def test_pairs_and_dialogues():
    rows = [{"id": k, "kind": "single", "error": None, "covered": k == "a"} for k in ("a", "b")]
    for n, (base, success) in enumerate([("a", True), ("a", False), ("b", True), ("b", False)]):
        rows.append(
            {"id": str(n), "kind": "single", "error": None, "covered": success, "variant_of": base}
        )
    result = pairs(rows, "covered")
    assert result["counts"] == {
        "both_pass": 1,
        "both_fail": 1,
        "original_only": 1,
        "variant_only": 1,
        "unassessed": 0,
    }
    assert result["weights"] == {"a": 2, "b": 2}
    chat = dialogues(
        [
            {
                "dialogue": "x",
                "follow_up": n > 0,
                "success": s,
                "events": ["correction"] if n == 1 else [],
            }
            for n, s in enumerate([True, False, None, False])
        ]
    )
    assert chat["chats"]["x"] == {
        "success": False,
        "first_failure": 2,
        "possible_follow_on": [4],
        "unassessed_rounds": [3],
    }
    assert chat["errors"]["correction"]["numerator"] == 1


def test_offline_replay_is_deterministic(dataset):
    run = json.loads(dataset.read_bytes())
    run["observations"][0]["answer"] = "<script>alert(1)</script>"
    run["observations"][-1]["error"] = "timeout"
    dataset.write_text(json.dumps(run))
    original = dataset.read_bytes()
    legacy = dataset.with_suffix(".html")
    legacy.write_text("unchanged")
    rescore(dataset)
    comparison = dataset.parent / "scoring-2-live-example.json"
    content = comparison.read_bytes()
    result = json.loads(content)
    assert result["scoring_version"] == 2
    assert result["outcomes"]["unavailable"] == 1
    assert result["metrics"]["pages"]["unassessed"] == 0
    assert result["metrics"]["errors"]["numerator"] == 1
    assert result["pairs_v1"]["counts"]["both_fail"] == 17
    assert result["pairs"]["weights"]["C18"] == 2
    assert result["run_sha256"] == sha256(original).hexdigest()
    # Refusals and the technical error are all decided, so no round stays open.
    assert result["dialogues"]["by_round"]["4"]["unassessed"] == 0
    assert result["dialogues"]["complete"]["denominator"] == 10
    html = comparison.with_suffix(".html").read_text()
    assert (
        html.count('<article class="chat">') == 10 and html.count('<article class="variant">') == 20
    )
    assert "Original · C01" in html and "Variant · V01" in html and "&lt;script&gt;" in html
    assert "Correct answer with incomplete sources" in html and "Manual content review" in html
    rescore(dataset.parent)
    assert dataset.read_bytes() == original and legacy.read_text() == "unchanged"
    assert comparison.read_bytes() == content
    assert "verbatim_support" not in result["metrics"]
    assert "Manual source review" not in html and "Support " not in html
    assert "does not assess whether the cited sources support the claims" in html
    comparison.write_text("different")
    with pytest.raises(ValueError, match="Pass --replace to overwrite"):
        rescore(dataset)
    assert comparison.read_text() == "different"
    rescore(dataset, replace=True)
    assert comparison.read_bytes() == content


def test_report_shows_run_date(dataset):
    assert "scoring 2 · run date unknown" in rescore_html(dataset)
    run = json.loads(dataset.read_bytes())
    run["started"] = "2026-12-15T00:30:00+01:00"
    dataset.write_text(json.dumps(run))
    assert "scoring 2 · run 2026-12-14 23:30 UTC" in rescore_html(dataset, replace=True)


def rescore_html(path, replace=False):
    rescore(path, replace)
    return path.with_name(f"scoring-2-{path.stem}.html").read_text()


def test_tampering_fails_before_overlay(dataset):
    refs = dataset.parent / "references.json"
    refs.write_text("{}")
    with pytest.raises(ValueError, match="Mismatched"):
        compare(dataset)


def test_optional_frozen_live_replay():
    path = Path("runs/v1/live-20261214T004817378687.json")
    if not path.exists():
        pytest.skip("Private live observations not distributed")
    result, *_ = compare(path)
    assert result["v1"]["answerable_covered"] == 67
    assert result["pairs_v1"]["counts"] == {
        "both_pass": 7,
        "both_fail": 5,
        "original_only": 5,
        "variant_only": 0,
        "unassessed": 0,
    }
    d = {row["id"]: row for row in result["details"]}
    assert d["C01"]["missing"] == ["Julia"]
    assert all(d[k]["complete"] for k in ("E02", "E16", "D10.3"))
    assert d["D05.1"]["outcome"] == "justified_uncertainty"
    assert d["V10"]["calculation_correct"] and not d["V10"]["all_pages"]
    assert d["D03.3"]["wrong_year"] and result["dialogues"]["chats"]["D03"]["first_failure"] == 3


def test_rehashed_but_incompatible_labels_rejected(dataset):
    root = dataset.parent
    refs = json.loads((root / "references.json").read_bytes())
    refs["cases"]["V10"]["variant_of"] = "W04"
    labels = json.dumps(refs).encode()
    (root / "references.json").write_bytes(labels)
    spec = json.loads((root / "manifest.json").read_bytes())
    spec["references_sha256"] = sha256(labels).hexdigest()
    manifest = json.dumps(spec).encode()
    (root / "manifest.json").write_bytes(manifest)
    run = json.loads(dataset.read_bytes())
    run["manifest_sha256"] = sha256(manifest).hexdigest()
    dataset.write_text(json.dumps(run))
    with pytest.raises(ValueError, match="Incompatible scoring-2"):
        compare(dataset)


def test_separate_quote_and_reference_checks(rules):
    ref = rules["C27"]
    doc, page = ref["evidence"][0]
    claim = "Das Sommerfest findet am 20. Juni statt."
    row = {
        "id": "test",
        "answer": claim + " [1]",
        "citations": [{"document": doc, "page": page, "quote": claim, "id": 1}],
    }
    sources = {doc: {"pages": [claim]}}
    verified = evaluate(row, ref, {f"{doc}:{page}": [claim]}, sources)
    assert verified["all_pages"] and "support" not in verified
    broken = evaluate(row, ref, {f"{doc}:{page}": ["other"]}, sources)
    assert broken["all_documents"] and broken["referenced_pages"]
    assert not broken["all_pages"]
    assert broken["outcome"] == "correct" and not broken["covered"]


@pytest.mark.parametrize(
    "answer",
    [
        "Der Abschlag sank um 36 EUR, die Kosten blieben gleich.",
        "Die Kosten sanken um 36 EUR, nachdem sie zuvor gestiegen waren.",
        "Die Kosten sanken auf 36 EUR.",
    ],
)
def test_conflicting_comparison_context(rules, answer):
    assert judge(answer, rules["E02"])["outcome"] == "manual"


@pytest.mark.parametrize(
    "claim",
    [
        "Julia ist als Mitglied aus dem Schwimmverein ausgeschieden.",
        "Julia ist im Schwimmverein Mitglied gewesen.",
        "Julia war am 01.01.2024 im Schwimmverein aktiv.",
    ],
)
def test_past_membership_not_current(rules, claim):
    assert judge(claim, rules["C01"])["statuses"][1] != "found"


def test_disclaimer_cannot_cover_an_assertion(rules):
    answer = (
        "Emma wurde am 14.11.2026 eingeladen. Sie war anwesend. Ihre Teilnahme ist nicht belegt."
    )
    assert judge(answer, rules["D05.1"])["outcome"] == "manual"


def test_result_scope(rules):
    assert judge("Der Eigenanteil wäre 342,37 EUR.", rules["W03"])["outcome"] == "manual"
    assert (
        judge("Insgesamt 999 EUR. Details siehe Beleg.", rules["D07.3"])["calculation_correct"]
        is False
    )
    assert judge("2 × 90 EUR + 36 EUR = 216 EUR", rules["C14"])["invalid_equation"] is False
    assert (
        judge(
            "Der Verbrauch 2025 betrug 2900 kWh. Der Verbrauch 2025 kostete 870 EUR. Der Verbrauch 2025 sank um 300 kWh.",
            rules["D02.2"],
        )["outcome"]
        == "correct"
    )


def test_group_total_needs_the_expected_people(rules):
    assert (
        judge("Die Stromkosten 2026 waren insgesamt 216 Euro.", rules["C14"])["outcome"]
        != "correct"
    )
    assert (
        judge("Julia und Emma zahlen 2026 Beiträge von zusammen 216 Euro.", rules["C14"])["outcome"]
        != "correct"
    )
    assert (
        judge("Thomas und Leon zahlen 2026 Beiträge von zusammen 216 Euro.", rules["C14"])[
            "outcome"
        ]
        == "correct"
    )
