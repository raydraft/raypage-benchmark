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
    path = publish(root)
    assert path.parent == Path("results/v1/raypage-0.2.15")
    output = path.read_text()
    table = Path("README.md").read_text()
    assert "PRIVATE-CANARY" not in output + table
    assert "private-directory" not in output + table
    assert "observations" not in output
    result = json.loads(output)
    assert result["dataset"]["questions"] == 140
    assert result["summary"]["errors"] == 1
    assert result["chat"]["input_tokens"] == 140000
    assert result["chat"]["estimated_eur_excl_vat_uncached"] == "0.168000"
    assert result["by_group"]["dialogues"]["turns"] == 40
    assert result["by_kind"]["unknown"]["turns"] > 0
    assert result["started_utc"] == "2026-12-14T00:00:00+00:00"
    assert table.startswith("Intro\n") and table.endswith("License\n")
    assert table.count(path.as_posix()) == 1
    assert "Latest run · v1 · 2026-12-14 00:00 UTC" in table
    assert "59 documents · 85 pages · 139/140 responses" in table
    assert "| Language variants | 20 |" in table and "| Four-turn chats | 40 |" in table
    assert publish(source) == path
    assert Path("README.md").read_text() == table
    assert source.read_text() == original

    run["observations"][1]["usage"] = None
    source.write_text(json.dumps(run))
    with pytest.raises(ValueError, match="different result"):
        publish(source)
    assert path.read_text() == output
    run["started"] = "2026-12-14T02:00:00+01:00"
    source.write_text(json.dumps(run))
    second = publish(source)
    assert second != path and path.read_text() == output
    table = Path("README.md").read_text()
    assert table.count("results/v1/") == 2 and "—" in table
    assert table.count("Latest run") == 1 and "2026-12-14 01:00 UTC" in table
    source.write_text(original)
    publish(source)
    assert Path("README.md").read_text() == table


@pytest.mark.parametrize(
    "bad", ["fixture", "profile", "usage", "duration", "imports", "turns", "references"]
)
def test_publish_rejects_bad_inputs_before_writing(dataset, bad):
    root, run = dataset
    if bad == "fixture":
        run["mode"] = "fixture"
    elif bad == "profile":
        run["profile"]["chat_model"] = "unverified"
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
