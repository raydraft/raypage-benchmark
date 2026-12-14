import json
from hashlib import sha256
from pathlib import Path

import pytest

from benchmark import scoring
from benchmark.runs import live_path, load_run
from benchmark.stack import APP, BASELINE

LEGACY = Path("runs/v1/live-20261214T004817378687.json")


@pytest.fixture
def dataset(tmp_path):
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
    # Exactly the keys of a run recorded before model profiles existed.
    legacy = {
        "manifest_sha256": digest,
        "mode": "live",
        "profile": dict(BASELINE),
        "image": APP,
        "reasoning_effort": "low",
        "pricing": None,
        "started": "2026-12-14T00:48:17.378687+00:00",
        "pages": {},
        "imports": [],
        "observations": [{"id": "a", "answer": "Leon", "seconds": 1}, {"id": "b", "seconds": 1}],
    }
    current = {
        **legacy,
        "profile": {
            "provider": "mixed",
            "chat_model": "vendor/chat-1",
            "embedding_model": "vendor/embed-1",
            "version": "0.3.0-dev",
        },
        "image": "raypage:dev",
        "reasoning_effort": "",
        "profile_name": "custom",
        "endpoint": {
            "base_url": "https://api.example.com/v1",
            "embedding_base_url": "https://embed.example.org/v1",
            "json_mode": False,
        },
        "series": {"id": "20261214T004817378687", "index": 2, "count": 3},
        "trace_sha256": "0" * 64,
    }
    return tmp_path, save, legacy, current


def test_any_well_formed_run_loads(dataset):
    root, save, legacy, current = dataset
    for name, run in (("live-legacy", legacy), ("live-current", current)):
        save(name, run)
        loaded, _, turns = load_run(root, root / f"{name}.json")
        assert loaded == run and [t["id"] for t in turns] == ["a", "b"]
        assert scoring.score(root, root / f"{name}.json")["turns"] == 2
    assert scoring.load_run is load_run and scoring.live_path is live_path


@pytest.mark.skipif(not LEGACY.exists(), reason="local run data is not in the repository")
def test_recorded_legacy_run_still_loads():
    run, _, turns = load_run(LEGACY.parent, LEGACY)
    assert run["profile"] == BASELINE and len(run["observations"]) == len(turns)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda r: r.update(mode="fixture"), "fixture"),
        (lambda r: r.pop("mode"), "not a run file"),
        (lambda r: r.update(manifest_sha256="0" * 64), "Mismatched"),
        (lambda r: r["observations"].reverse(), "reordered"),
        (lambda r: r["observations"].pop(), "Incomplete"),
        (lambda r: r["profile"].pop("version"), "profile"),
        (lambda r: r["profile"].update(chat_model=""), "profile"),
        (lambda r: r["profile"].update(api_key="x"), "profile"),
        (lambda r: r.update(image=None), "image"),
        (lambda r: r.update(reasoning_effort=None), "reasoning"),
        (lambda r: r.update(profile_name=""), "profile name"),
        (lambda r: r["endpoint"].update(json_mode="true"), "endpoint"),
        (lambda r: r["profile"].update(provider="openai"), "endpoint"),
        (lambda r: r["series"].update(index=4), "series"),
        (lambda r: r["series"].update(count=True), "series"),
        (lambda r: r.update(trace_sha256="A" * 64), "trace hash"),
        (lambda r: r.update(trace_sha256=None), "trace hash"),
    ],
)
def test_bad_runs_are_rejected(dataset, change, message):
    root, save, _, current = dataset
    change(current)
    save("live-bad", current)
    with pytest.raises(ValueError, match=message):
        load_run(root, root / "live-bad.json")


def test_tampered_references_are_rejected(dataset):
    root, save, _, current = dataset
    save("live-ok", current)
    (root / "references.json").write_text("{}")
    with pytest.raises(ValueError, match="Mismatched"):
        load_run(root, root / "live-ok.json")
