import json
from hashlib import sha256

import pytest

from benchmark import corpus, raypage
from benchmark.archive import documents
from benchmark.report import report
from benchmark.scoring import REFUSAL, score
from benchmark.stack import APP, BASELINE


@pytest.fixture
def extended(tmp_path, monkeypatch):
    # Exercise scheduling independently of the PDF rendering tests.
    monkeypatch.setattr(corpus, "render", lambda doc, identity: (b"pdf", doc.pages, "test"))
    root = tmp_path / "extended"
    corpus.generate(root, suite="extended")
    return root


def test_extended_preserves_pilot(extended):
    pilot = extended.parent / "pilot"
    corpus.generate(pilot, suite="pilot")
    original = json.loads((pilot / "manifest.json").read_bytes())
    spec = json.loads((extended / "manifest.json").read_bytes())
    assert original["version"] == 3 and "suite" not in original
    assert spec["version"] == 4 and spec["suite"] == "extended"
    assert original["documents"] == spec["documents"]
    turns = spec["turns"]
    assert turns[:80] == original["turns"]
    assert len({t["id"] for t in turns}) == len(turns) == 140
    refs = json.loads((extended / "references.json").read_bytes())["cases"]
    for key, ref in json.loads((pilot / "references.json").read_bytes())["cases"].items():
        assert refs[key] == ref
    for t in turns[80:100]:
        ref = refs[t["id"]].copy()
        original_id = ref.pop("variant_of")
        assert ref == refs[original_id] and not t["follow_up"]
    for index, t in enumerate(turns[100:]):
        assert t["dialogue"] == f"D{index // 4 + 1:02d}"
        assert t["follow_up"] == (index % 4 != 0)
    docs = documents()
    for c in corpus.cases("extended"):
        assert c.question
        assert bool(c.evidence) == (c.kind != "unknown")
        assert c.expected or c.kind == "unknown" or (c.kind == "manual" and c.criterion)
        for location in c.evidence:
            key, _, page = location.partition(":")
            assert 1 <= int(page or 1) <= len(docs[key].pages)
    assert turns[113]["question"] == turns[115]["question"]
    assert refs["D04.2"]["expected"] != refs["D04.4"]["expected"]


def test_context_survives_refusal_and_resets_after_error(extended, monkeypatch):
    turns = json.loads((extended / "manifest.json").read_bytes())["turns"][100:112]
    histories = []

    def request(client, method, path, payload):
        histories.append(payload["history"])
        if payload["question"] == turns[5]["question"]:
            raise OSError()
        return {"answer": REFUSAL, "citations": [], "warnings": []}

    monkeypatch.setattr(raypage, "request", request)
    result = raypage.ask_all(turns, {"owner": object()}, {})
    assert [len(h) for h in histories] == [0, 2, 4, 6, 0, 2, 0, 2, 4, 6]
    assert [m["content"] for m in histories[3]] == [
        content for turn in turns[:3] for content in (turn["question"], REFUSAL)
    ]
    assert [r.get("error") for r in result[5:9]] == [
        "OSError",
        "previous_turn_failed",
        "previous_turn_failed",
        None,
    ]


def test_dialogue_report(extended):
    manifest = (extended / "manifest.json").read_bytes()
    turns = json.loads(manifest)["turns"]
    run = {
        "mode": "live",
        "profile": BASELINE,
        "image": APP,
        "reasoning_effort": "low",
        "manifest_sha256": sha256(manifest).hexdigest(),
        "pages": {},
        "imports": [],
        "observations": [{"id": t["id"], "seconds": 1, "answer": REFUSAL} for t in turns],
    }
    path = extended / "example.json"
    path.write_text(json.dumps(run))
    result = score(extended, path)
    assert result["groups"]["pilot"]["answerable"] == 60
    assert result["groups"]["dialogues"]["manual_only"] == 4
    assert result["groups"]["variants"]["turns"] == 20
    assert "Dialogues · 40 turns" in report(path)
    html = path.with_suffix(".html").read_text()
    assert html.count('<article class="chat">') == 10
    assert html.count('<article class="variant">') == 20
    assert html.count('<details class="turn ') == 140
    assert "Original · C01" in html and "Julia was a TSV member" in html
    assert html.index("Chat D01") < html.index("und 2026?") < html.index("Chat D02")
