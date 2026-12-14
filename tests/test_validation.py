import json
from types import SimpleNamespace

import pytest

from benchmark import validation
from benchmark.validation_cases import cases, claims, completeness, dates, quotes


def test_isolated_validation_inputs():
    suite = cases()
    assert len({(c.group, c.name) for c in suite}) == len(suite) == 80
    for case in suite:
        for paragraph in case.paragraphs:
            for source in paragraph["sources"]:
                assert 1 <= source["id"] <= len(case.excerpts)
                assert len(source["quote"].strip()) >= 12
    for case in [*dates(), *claims()]:
        source = case.paragraphs[0]["sources"][0]
        assert source["quote"] in case.excerpts[0]
    for case in dates():
        assert case.paragraphs[0]["sources"][0]["quote"] == case.excerpts[0]
    by_name = {c.name: c for c in dates()}
    assert "2026" not in by_name["expand-century"].excerpts[0]
    assert by_name["expand-century"].expected and not by_name["ambiguous-expanded"].expected
    assert not by_name["swap-short"].expected


def test_quote_controls_change_only_the_quote():
    pairs = list(quotes())
    for original, variant in zip(pairs[::2], pairs[1::2], strict=True):
        assert original.name == variant.name + "-exact"
        assert original.expected and original.excerpts == variant.excerpts
        a, b = original.paragraphs[0], variant.paragraphs[0]
        assert a["text"] == b["text"]
        assert a["sources"] == [{"id": 1, "quote": original.excerpts[0]}]
        assert b["sources"][0]["id"] == 1
        assert b["sources"][0]["quote"] != original.excerpts[0]


def test_retention_and_attribution_are_both_required():
    cases_by_name = {c.name: c for c in completeness()}
    supported = cases_by_name["middle-unsupported"]
    result = {
        "no_evidence": False,
        "answer": "Thomas ist Mitglied. [1]\n\nLeon ist Mitglied. [3]",
        "citations": [
            {
                "id": sid,
                "document_id": f"doc-{sid}",
                "version_id": f"version-{sid}",
                "page": 1,
                "quote": supported.excerpts[sid - 1],
            }
            for sid in (1, 3)
        ],
    }
    assert validation.compare(supported, result) is None
    assert validation.compare(cases_by_name["middle-format"], result)
    assert validation.compare(cases_by_name["none-supported"], result)
    assert validation.compare(
        supported, {**result, "answer": result["answer"].replace("[3]", "[1]")}
    )
    result["citations"][0]["document_id"] = "doc-3"
    assert validation.compare(supported, result) == "Incorrect source attribution"
    assert validation.compare(cases_by_name["none-supported"], {**result, "no_evidence": True})


@pytest.mark.parametrize(("name", "exit_code"), [("open", 1), ("contradiction", 0)])
def test_validator_is_isolated_and_reports_mismatches(tmp_path, monkeypatch, name, exit_code):
    case = next(c for c in claims() if c.name == name)
    monkeypatch.setattr(validation, "cases", lambda: [case])
    monkeypatch.setattr(validation, "local_docker_env", dict)

    def run(command, **kwargs):
        assert {"--network=none", "--read-only", "--pull=never"} <= set(command)
        assert not {"--volume", "-v", "--mount", "--env", "-e"} & set(command)
        assert kwargs["env"] == {}
        assert set(json.loads(kwargs["input"])[0]) == {"excerpts", "paragraphs"}
        result = {
            "answer": "No evidence",
            "no_evidence": True,
            "citations": [],
            "warnings": ["<script>unsafe</script>"],
        }
        return SimpleNamespace(stdout=json.dumps({"version": "test", "results": [result]}))

    monkeypatch.setattr(validation.subprocess, "run", run)
    assert validation.validate("raypage:local", tmp_path) == exit_code
    record = json.loads(next(tmp_path.glob("*.json")).read_bytes())["cases"][0]
    assert bool(record["failure"]) == bool(exit_code)
    assert "&lt;script&gt;" in next(tmp_path.glob("*.html")).read_text()
