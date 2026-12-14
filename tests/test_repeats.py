import json
import subprocess
from pathlib import Path

import pytest

from benchmark import corpus, stack
from benchmark.profile import load
from benchmark.rescore import compare
from benchmark.runs import load_run
from benchmark.scoring import score

KEY = "sk-PRIVATE-TEST-KEY"


@pytest.fixture
def dataset(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus, "render", lambda doc, identity: (b"pdf", doc.pages, "test"))
    root = tmp_path / "v1"
    corpus.generate(root, suite="household")
    return root, json.loads((root / "manifest.json").read_bytes())


@pytest.fixture
def docker(monkeypatch, dataset):
    """Replace Docker: record Compose calls and answer as the client container would."""
    _, spec = dataset
    seen = {"commands": [], "configs": [], "profiles": []}
    pages = {
        f"{d['id']}:{p}": ["Text"] for d in spec["documents"] for p in range(1, d["pages"] + 1)
    }

    def fake(command, **kwargs):
        seen["commands"].append(command)
        config = Path(command[command.index("-f") + 1])
        if "run" in command:
            compose = json.loads(config.read_bytes())
            seen["configs"].append(compose)
            seen["profiles"].append(json.loads((config.parent / "input/profile.json").read_text()))
            passes = int(compose["services"]["client"]["command"][-1])
            result = {
                "profile": {**seen["profiles"][-1], "version": "0.2.15"},
                "imports": [{"id": d["id"], "seconds": 1} for d in spec["documents"]],
                "pages": pages,
                "passes": [
                    {
                        # A client clock behind the host must not reorder or collide files.
                        "started": "2000-01-01T00:00:00+00:00",
                        "observations": [
                            {"id": t["id"], "answer": f"pass {n}", "seconds": 1, "warnings": []}
                            for t in spec["turns"]
                        ],
                    }
                    for n in range(1, passes + 1)
                ],
            }
            return subprocess.CompletedProcess(command, 0, json.dumps(result))
        return subprocess.CompletedProcess(command, 0, None)

    monkeypatch.setattr(stack, "local_docker_env", dict)
    monkeypatch.setattr(stack.subprocess, "run", fake)
    return seen


def test_live_repeats_write_self_contained_runs(dataset, docker, monkeypatch, capsys):
    root, spec = dataset
    prompts = []
    monkeypatch.setattr("builtins.input", lambda text: prompts.append(text) or text.split("'")[1])
    monkeypatch.setattr("getpass.getpass", lambda _: KEY)
    outputs = stack.run(root, live=True, profile=load("hetzner-glm-5.3-flash"), repeats=3)
    assert len(outputs) == 3 and outputs == sorted(outputs)
    assert [p.name for p in sorted(root.glob("live-*.json"))] == [p.name for p in outputs]
    approval = capsys.readouterr().out
    assert f"{len(spec['turns'])} turns x 3 pass(es)" in approval and len(prompts) == 1
    assert "inference.hetzner.com" in approval and "zai-org/GLM-5.3-Flash" in approval
    references = json.loads((root / "references.json").read_bytes())
    single = stack.estimate(spec, references, load("hetzner-glm-5.3-flash")["rates"])
    records = [json.loads(path.read_bytes()) for path in outputs]
    tokens = records[0]["pricing"]["estimated_tokens"]
    assert tokens["incoming"] == 3 * single["estimated_tokens"]["incoming"]
    assert tokens["outgoing"] == 3 * single["estimated_tokens"]["outgoing"]
    assert single["estimated_tokens"]["embeddings"] < tokens["embeddings"]
    assert [r["series"]["index"] for r in records] == [1, 2, 3]
    assert {r["series"]["id"] for r in records} == {outputs[0].stem.removeprefix("live-")}
    assert all(r["series"]["count"] == 3 for r in records)
    starts = [r["started"] for r in records]
    assert starts == sorted(set(starts))
    for n, (path, record) in enumerate(zip(outputs, records, strict=True), 1):
        assert record["observations"][0]["answer"] == f"pass {n}"
        assert record["profile"] == stack.BASELINE and record["image"] == stack.APP
        assert record["profile_name"] == "hetzner-glm-5.3-flash"
        assert record["endpoint"]["json_mode"] is True
        load_run(root, path)
        assert score(root, path)["turns"] == len(spec["turns"])
        assert len(compare(path)[0]["details"]) == len(spec["turns"])
    # One stack: a single start, one client run with three passes, one teardown.
    verbs = [c[c.index("-f") + 2] for c in docker["commands"]]
    assert verbs == ["up", "run", "down"]
    assert docker["profiles"] == [stack.BASELINE]
    env = docker["configs"][0]["services"]["raypage"]["environment"]
    proxy = docker["configs"][0]["services"]["proxy"]["environment"]
    assert proxy == {"PROXY_ALLOW": "inference.hetzner.com:443"}
    assert env["AI_API_KEY_FILE"] == "/run/secrets/provider"
    for path in root.rglob("*"):
        assert path.is_dir() or KEY.encode() not in path.read_bytes()
    assert KEY not in json.dumps(docker["configs"])


def test_fixture_check_runs_for_every_pass(dataset, docker, monkeypatch):
    root, _ = dataset
    checked = []
    monkeypatch.setattr(stack, "check_fixture", lambda record, turns: checked.append(record))
    monkeypatch.setattr("getpass.getpass", lambda _: pytest.fail("Unexpected key request"))
    outputs = stack.run(root, image="raypage:dev", repeats=2)
    assert [p.name.startswith("fixture-") for p in outputs] == [True, True]
    assert [r["series"]["index"] for r in checked] == [1, 2]
    assert all(r["image"] == "raypage:dev" and r["pricing"] is None for r in checked)
    # With an override image the client reports the version instead of a pinned guess.
    assert docker["profiles"] == [{k: v for k, v in stack.FIXTURE.items() if k != "version"}]
    assert docker["configs"][0]["services"]["raypage"]["pull_policy"] == "never"
    with pytest.raises(ValueError, match="Protocol fixtures"):
        load_run(root, outputs[0])


def test_no_rates_still_requires_approval(dataset, docker, monkeypatch, tmp_path, capsys):
    root, _ = dataset
    custom = tmp_path / "custom.toml"
    custom.write_text(
        'provider = "openai"\nbase_url = "https://api.example.com/v1"\n'
        'chat_model = "m"\nembedding_model = "e"\n'
    )
    monkeypatch.setattr("builtins.input", lambda _: "no")
    with pytest.raises(SystemExit, match="Cancelled"):
        stack.run(root, live=True, profile=load(str(custom)), repeats=2)
    out = capsys.readouterr().out
    assert "No cost estimate" in out and "api.example.com" in out and "reasoning not sent" in out
    assert not docker["commands"]


@pytest.mark.parametrize(("image", "repeats"), [("-x", 1), ("", 1), ("a b", 1), (stack.APP, 0)])
def test_bad_run_options(dataset, image, repeats):
    root, _ = dataset
    with pytest.raises(ValueError):
        stack.run(root, image=image, repeats=repeats)


def test_mixed_endpoints_get_separate_keys(dataset, docker, monkeypatch, tmp_path, capsys):
    root, _ = dataset
    custom = tmp_path / "mixed.toml"
    custom.write_text(
        'provider = "openai"\nbase_url = "https://chat.example.com/v1"\n'
        'embedding_base_url = "https://embed.example.org/v1"\n'
        'chat_model = "m"\nembedding_model = "e"\n'
    )
    asked, keys = [], {}
    monkeypatch.setattr("builtins.input", lambda text: text.split("'")[1])
    monkeypatch.setattr("getpass.getpass", lambda text: asked.append(text) or f"sk-{len(asked)}")
    fake = stack.subprocess.run

    def spy(command, **kwargs):
        work = Path(command[command.index("-f") + 1]).parent
        if "up" in command:
            keys.update({name: (work / name).read_text() for name in ("provider", "embedding")})
        return fake(command, **kwargs)

    monkeypatch.setattr(stack.subprocess, "run", spy)
    (output,) = stack.run(root, live=True, profile=load(str(custom)))
    assert keys == {"provider": "sk-1", "embedding": "sk-2"}
    assert "chat.example.com" in asked[0] and "embed.example.org" in asked[1]
    assert "Each key is asked separately" in capsys.readouterr().out
    env = docker["configs"][0]["services"]["raypage"]["environment"]
    assert env["AI_API_KEY_FILE"] != env["AI_EMBEDDING_API_KEY_FILE"]
    run, *_ = load_run(root, output)
    assert run["profile"]["provider"] == "mixed"
    assert "sk-" not in output.read_text()
