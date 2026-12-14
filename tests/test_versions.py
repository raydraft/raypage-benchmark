import json
import sys
from pathlib import Path

import pytest

from benchmark import __main__ as cli
from benchmark import corpus


def test_numbered_generation(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(corpus, "render", lambda doc, identity: (b"pdf", doc.pages, "test"))
    monkeypatch.setattr(sys, "argv", ["benchmark", "generate"])
    cli.main()
    assert capsys.readouterr().out.strip() == "runs/v1/manifest.json"
    first = Path("runs/v1/manifest.json").read_bytes()
    assert json.loads(first)["suite"] == "household"
    cli.main()
    assert Path("runs/v2/manifest.json").read_bytes() == first
    assert Path("runs/v1/manifest.json").read_bytes() == first
    for name in ("legacy", "validation", "v9", "v10", "v100-old"):
        (Path("runs") / name).mkdir()
    latest = corpus.generate_version(Path("runs"), suite="pilot")
    assert latest == Path("runs/v11")
    assert len(json.loads((latest / "manifest.json").read_bytes())["turns"]) == 80
    with pytest.raises(ValueError, match="parent directory"):
        corpus.generate_version(latest)


def test_failed_generation_does_not_consume_a_version(tmp_path, monkeypatch):
    def broken(root, seed, suite):
        root.mkdir()
        (root / "partial").touch()
        raise RuntimeError("interrupted")

    monkeypatch.setattr(corpus, "generate", broken)
    with pytest.raises(RuntimeError, match="interrupted"):
        corpus.generate_version(tmp_path)
    assert not list(tmp_path.iterdir())
