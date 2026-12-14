import json
from hashlib import sha256
from pathlib import Path

import pytest

from benchmark import corpus
from benchmark.publish import END, START, publish
from benchmark.stack import APP, BASELINE


@pytest.fixture
def dataset(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(corpus, "render", lambda doc, identity: (b"pdf", doc.pages, "test"))
    root = Path("runs/private-directory")
    corpus.generate(root, suite="household")
    Path("README.md").write_text(f"Intro\n{START}\n{END}\nLicense\n")
    manifest = (root / "manifest.json").read_bytes()
    spec = json.loads(manifest)
    documents = spec["documents"]
    secret = "PRIVATE-CANARY"
    run = {
        "mode": "live",
        "profile": BASELINE.copy(),
        "image": APP,
        "reasoning_effort": "low",
        "manifest_sha256": sha256(manifest).hexdigest(),
        "started": "2026-12-14T01:00:00+01:00",
        "pricing": {
            "rates_eur_per_million": {
                "input": "1",
                "output": "2",
                "embedding": "0.1",
                "other": secret,
            }
        },
        "pages": {f"{d['id']}:{p}": [secret] for d in documents for p in range(1, d["pages"] + 1)},
        "imports": [{"id": d["id"], "seconds": 1, "warning": secret} for d in documents],
        "observations": [
            {
                "id": turn["id"],
                "answer": secret,
                "seconds": 2,
                "warnings": [secret],
                "usage": {"input_tokens": 1000, "output_tokens": 100, "other": secret},
                "citations": [
                    {"id": 1, "document": documents[0]["id"], "page": 1, "quote": secret}
                ],
            }
            for turn in spec["turns"]
        ],
        "api_key": secret,
    }
    run["observations"][0]["error"] = secret
    return root, run


def test_publish_is_aggregate_only_and_repeatable(dataset):
    root, run = dataset
    source = root / "live-02.json"
    original = json.dumps(run)
    source.write_text(original)
    (root / "live-01.json").write_text("{}")
    path, second = publish(root)
    assert path.parent == Path("results/v1/raypage-0.2.15")
    assert second == path.parent / "scoring-2" / path.name
    output, comparison = path.read_text(), second.read_text()
    table = Path("README.md").read_text()
    for text in (output, comparison, table):
        assert "PRIVATE-CANARY" not in text and "private-directory" not in text
        assert "observations" not in text and "details" not in text
    ids = {t["id"] for t in json.loads((root / "manifest.json").read_bytes())["turns"]}
    assert not any(f'"{i}"' in comparison for i in ids)
    result = json.loads(output)
    assert result["dataset"]["questions"] == 140
    assert result["summary"]["errors"] == 1
    assert result["chat"]["input_tokens"] == 140000
    assert result["chat"]["estimated_eur_excl_vat_uncached"] == "0.168000"
    assert result["by_group"]["dialogues"]["turns"] == 40
    assert result["by_kind"]["unknown"]["turns"] > 0
    assert result["started_utc"] == "2026-12-14T00:00:00+00:00"
    aggregate = json.loads(comparison)
    assert aggregate["summary"] == {"turns": 140, "responses": 139}
    assert aggregate["chat"] == result["chat"]
    assert aggregate["timing_seconds"] == result["timing_seconds"]
    assert aggregate["by_group"]["dialogues"]["errors"]["denominator"] == 40
    assert aggregate["coverage_changes"] == {"gained": 0, "lost": 0}
    assert "verbatim_support" not in aggregate["metrics"]
    assert table.startswith("Intro\n") and table.endswith("License\n")
    assert table.count(second.as_posix()) == 1 and path.as_posix() not in table
    row = (
        f"| [v1]({second.as_posix()}) | 0.2.15 | hetzner | zai-org/GLM-5.3-Flash | BAAI/bge-m3 "
        "| low | 140 | 0/107 (0.0%) | 0/107 (0.0%) | 0/121 (0.0%) · 19 open | 0/124 | 1/140 | €0.1680 |"
    )
    assert row in table
    assert "Latest run · v1 · 2026-12-14 00:00 UTC" in table
    assert "59 documents · 85 pages · 139/140 responses" in table
    assert "| Question group | Questions | Coverage | Content success |" in table
    assert "| Four-turn chats | 40 | 0/30 (0.0%) | 0/32 (0.0%) · 8 open | 0/36 | 0/4 |" in table
    assert publish(source) == (path, second)
    assert Path("README.md").read_text() == table
    assert path.read_text() == output and second.read_text() == comparison
    assert source.read_text() == original
    # An earlier run adds a row. The latest run, now read back from its file, looks the same.
    latest = table[table.index("### Latest run") :]
    (root / "live-02.json").write_text(json.dumps({**run, "started": "2026-12-13T09:00:00+00:00"}))
    publish(root)
    table = Path("README.md").read_text()
    assert table.count("| [v1](") == 2 and table.endswith(latest)


def test_scoring_one_is_frozen_and_scoring_two_replaced_on_request(dataset):
    root, run = dataset
    source = root / "live-01.json"
    source.write_text(json.dumps(run))
    path, second = publish(source)
    output, comparison = path.read_bytes(), second.read_bytes()
    readme = Path("README.md").read_bytes()
    second.write_text("stale")
    with pytest.raises(ValueError, match="Pass --replace"):
        publish(source)
    assert second.read_text() == "stale" and Path("README.md").read_bytes() == readme
    assert publish(source, replace=True) == (path, second)
    assert second.read_bytes() == comparison and path.read_bytes() == output
    run["observations"][1]["usage"] = None
    source.write_text(json.dumps(run))
    for replace in (False, True):
        with pytest.raises(ValueError, match="never replaced"):
            publish(source, replace=replace)
    assert path.read_bytes() == output and second.read_bytes() == comparison
    assert Path("README.md").read_bytes() == readme


def test_runs_without_scoring_two_show_dashes(dataset):
    root, run = dataset
    source = root / "live-01.json"
    source.write_text(json.dumps(run))
    first, missing = publish(source)
    missing.unlink()
    run["started"] = "2026-12-13T23:00:00+01:00"
    source.write_text(json.dumps(run))
    second, _ = publish(source)
    table = Path("README.md").read_text()
    assert f"| [v1]({first.as_posix()}) |" in table and table.count("| [v1](") == 2
    assert "| low | 140 | — | 0/107 (0.0%) | — | — | — | €0.1680 |" in table
    # The latest run has no scoring-2 aggregate, so its group table shows dashes.
    assert "Latest run · v1 · 2026-12-14 00:00 UTC" in table
    assert "| Four-turn chats | 40 | — | — | — | — |" in table
    # An aggregate from before this schema must be published again on purpose.
    stale = json.loads(missing.with_name(second.name).read_bytes())
    stale.update(schema_version=2, started_utc="2026-12-14T00:00:00+00:00")
    missing.write_text(json.dumps(stale))
    with pytest.raises(ValueError, match="Publish its run again with --replace"):
        publish(source)


@pytest.mark.parametrize(
    "bad", ["fixture", "profile", "usage", "duration", "imports", "turns", "references"]
)
def test_publish_rejects_bad_inputs_before_writing(dataset, bad):
    root, run = dataset
    if bad == "fixture":
        run["mode"] = "fixture"
    elif bad == "profile":
        run["profile"]["chat_model"] = None
    elif bad == "usage":
        run["observations"][0]["usage"]["input_tokens"] = "secret"
    elif bad == "duration":
        run["imports"][0]["seconds"] = float("nan")
    elif bad == "imports":
        run["imports"].pop()
    elif bad == "turns":
        run["observations"].pop()
    else:
        (root / "references.json").write_text("{}")
    (root / "live-01.json").write_text(json.dumps(run))
    with pytest.raises(ValueError):
        publish(root)
    assert not Path("results").exists()
    assert Path("README.md").read_text() == f"Intro\n{START}\n{END}\nLicense\n"
