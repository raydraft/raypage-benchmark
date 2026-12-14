"""Expected problems end in a short parser message, never in a traceback."""

import sys

import pytest
from test_scoring_v2 import dataset  # noqa: F401  (shared fixture)

from benchmark import __main__ as cli
from benchmark import rescore


def run(monkeypatch, capsys, *argv):
    monkeypatch.setattr(sys, "argv", ["benchmark", *map(str, argv)])
    with pytest.raises(SystemExit) as stop:
        cli.main()
    assert stop.value.code == 2
    error = capsys.readouterr().err
    assert "Traceback" not in error
    return error.splitlines()[-1]


@pytest.mark.parametrize(
    "command,message",
    [
        ("score", "Cannot score run: Mismatched"),
        ("report", "Cannot build report: Mismatched"),
        ("rescore", "Cannot rescore run: Mismatched"),
        ("adjudicate", "Cannot list open turns: Mismatched"),
    ],
)
def test_tampered_dataset(dataset, monkeypatch, capsys, command, message):  # noqa: F811
    (dataset.parent / "references.json").write_text("{}")
    assert run(monkeypatch, capsys, command, dataset).startswith(f"benchmark: error: {message}")


def test_different_stored_comparison(dataset, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(sys, "argv", ["benchmark", "rescore", str(dataset)])
    cli.main()
    stored = dataset.parent / "scoring-2-live-example.json"
    content = stored.read_bytes()
    stored.write_text("older rules")
    for command in ("rescore", "report"):
        assert "Pass --replace to overwrite it." in run(monkeypatch, capsys, command, dataset)
    monkeypatch.setattr(sys, "argv", ["benchmark", "report", str(dataset), "--replace"])
    cli.main()
    assert stored.read_bytes() == content


def test_malformed_adjudication(dataset, monkeypatch, capsys, tmp_path):  # noqa: F811
    verdicts = tmp_path / "adjudications.tsv"
    verdicts.write_text("key\tcase\tverdict\tnote\nnot-a-key\tC01\tcorrect\t\n")
    monkeypatch.setattr(rescore.compare, "__defaults__", (verdicts,))
    line = run(monkeypatch, capsys, "adjudicate", dataset)
    assert line == "benchmark: error: Cannot list open turns: Invalid adjudication key 'not-a-key'"


def test_publish_has_no_scoring_version(dataset, monkeypatch, capsys):  # noqa: F811
    assert "unrecognized arguments" in run(
        monkeypatch, capsys, "publish", dataset, "--scoring-version", "2"
    )
