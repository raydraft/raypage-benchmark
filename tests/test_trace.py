import http.client
import json
import subprocess
import threading
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from benchmark import corpus, recorder, stack, traces
from benchmark.profile import load
from benchmark.runs import load_run

KEY = "sk-PRIVATE-TRACE-KEY"
EMBED_KEY = "sk-PRIVATE-EMBED-KEY"
MIXED = (
    'provider = "openai"\nbase_url = "https://chat.example.com/v1"\n'
    'embedding_base_url = "https://embed.example.org/v1"\n'
    'chat_model = "m"\nembedding_model = "e"\n'
)


def serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def upstream():
    """A local model API that remembers what reached it."""
    seen = []

    class Upstream(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, self.headers.get("Authorization"), body))
            if self.path.endswith("/embeddings"):
                status, data = (
                    200,
                    json.dumps(
                        {"data": [{"index": i, "embedding": [0.125] * 4} for i in range(3)]}
                    ),
                )
            elif body.get("model") == "broken":
                status, data = 503, "upstream unavailable"
            elif body.get("model") == "moved":
                status, data = 302, ""
            else:
                status, data = 200, json.dumps({"choices": [{"message": {"content": "{}"}}]})
            raw = data.encode()
            self.send_response(status)
            if status == 302:
                self.send_header("Location", "http://127.0.0.1:9/elsewhere")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    server = serve(Upstream)
    yield f"http://127.0.0.1:{server.server_port}", seen
    server.shutdown()


@pytest.fixture
def recording(upstream, tmp_path, monkeypatch):
    base, seen = upstream
    trace = tmp_path / "calls.jsonl"
    monkeypatch.setattr(recorder, "TRACE", trace)
    monkeypatch.setattr(
        recorder, "ROUTES", {"provider": f"{base}/chat-v1", "embedding": f"{base}/embed-v1"}
    )
    server = serve(recorder.Recorder)

    def post(path, payload, key=None):
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {key}"}
        connection.request("POST", path, body=json.dumps(payload), headers=headers)
        response = connection.getresponse()
        return response.status, response.read()

    yield post, seen, trace
    server.shutdown()


def test_recorder_forwards_and_records_without_keys(recording):
    post, seen, trace = recording
    chat = {"model": "m", "messages": [{"role": "user", "content": "Frage?"}]}
    status, body = post("/provider/chat/completions", chat, KEY)
    assert status == 200 and json.loads(body) == {"choices": [{"message": {"content": "{}"}}]}
    query = {"model": "e", "input": ["Wann ist das Sommerfest?"]}
    status, body = post("/embedding/embeddings", query, EMBED_KEY)
    assert status == 200 and len(json.loads(body)["data"]) == 3
    post("/embedding/embeddings", {"model": "e", "input": ["ab", "cde"]}, EMBED_KEY)
    # Each key reaches only its own upstream, unchanged.
    assert seen[0][:2] == ("/chat-v1/chat/completions", f"Bearer {KEY}")
    assert seen[1][:2] == ("/embed-v1/embeddings", f"Bearer {EMBED_KEY}")
    assert seen[0][2] == chat and seen[1][2] == query
    calls, broken = traces.load_calls(trace)
    assert broken == 0 and [c["seq"] for c in calls] == [1, 2, 3]
    first, single, batch = calls
    assert first["kind"] == "chat" and first["route"] == "provider" and first["status"] == 200
    assert first["request"] == chat and first["response"]["choices"]
    assert single["embedding"] == {"inputs": 1, "characters": 24, "input": query["input"][0]}
    assert batch["embedding"] == {"inputs": 2, "characters": 5}
    assert "response" not in single and "0.125" not in trace.read_text()
    content = trace.read_text()
    assert KEY not in content and EMBED_KEY not in content and "Bearer" not in content
    assert all(type(c["seconds"]) is float and c["time"].endswith("+00:00") for c in calls)


def test_recorder_passes_status_and_body_through(recording):
    post, seen, trace = recording
    assert post("/provider/chat/completions", {"model": "broken"}) == (
        503,
        b"upstream unavailable",
    )
    # A redirect is returned to Raypage, never followed.
    assert post("/provider/chat/completions", {"model": "moved"})[0] == 302
    assert len(seen) == 2
    calls, _ = traces.load_calls(trace)
    assert [c["status"] for c in calls] == [503, 302]
    assert calls[0]["response"] == "upstream unavailable"


@pytest.mark.parametrize(
    "path",
    [
        "/other/chat/completions",
        "/provider/models",
        "/provider/chat/completions/x",
        "http://evil.example/provider/chat/completions",
    ],
)
def test_recorder_refuses_other_targets(recording, path):
    post, seen, trace = recording
    assert post(path, {"model": "m"}, KEY)[0] == 404
    assert not seen and not trace.exists()


def test_recorder_reports_unreachable_upstream(tmp_path, monkeypatch):
    monkeypatch.setattr(recorder, "TRACE", tmp_path / "calls.jsonl")
    monkeypatch.setattr(recorder, "ROUTES", {"provider": "http://127.0.0.1:9/v1"})
    server = serve(recorder.Recorder)
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    connection.request("POST", "/provider/embeddings", body=b'{"input": []}')
    assert connection.getresponse().status == 502
    server.shutdown()
    (call,), _ = traces.load_calls(tmp_path / "calls.jsonl")
    assert call["status"] == 502 and call["error"] == "ConnectionRefusedError"


def test_recorder_routes_fail_closed():
    good = {"provider": "https://inference.hetzner.com/v1", "embedding": "https://e.example:8443"}
    assert recorder.routes(json.dumps(good)) == good
    assert recorder.routes(json.dumps({"provider": recorder.PLAIN})) == {"provider": recorder.PLAIN}
    for bad in (
        None,
        "",
        "[]",
        "{}",
        '{"provider": "http://127.0.0.1:8080/v1"}',
        '{"provider": "http://fixture:8080/v2"}',
        '{"provider": "ftp://example.com"}',
        '{"provider": "https://user:pw@example.com/v1"}',
        '{"provider": "https://example.com/v1?key=1"}',
        '{"provider": "https://example.com/v1/"}',
        '{"provider": "https://example.com:99999/v1"}',
        '{"pro/vider": "https://example.com/v1"}',
        '{"provider": 1}',
    ):
        with pytest.raises(SystemExit):
            recorder.routes(bad)


def egress(config):
    """Services attached to a network that is not internal."""
    open_networks = {n for n, spec in config["networks"].items() if not spec.get("internal")}
    return sorted(
        name
        for name, service in config["services"].items()
        if open_networks & set(service.get("networks", []))
    )


def test_compose_without_trace_is_unchanged(tmp_path):
    for live in (False, True):
        config = stack.configuration(tmp_path, live)
        text = json.dumps(config)
        assert "recorder" not in text and "upstream" not in text and "/trace" not in text
        assert "AI_ALLOW_INSECURE_HTTP" not in text
    live = stack.configuration(tmp_path, True)
    assert egress(live) == ["proxy"]
    assert live["services"]["raypage"]["environment"]["HTTPS_PROXY"] == "http://proxy:8080"


def test_compose_with_trace_live(tmp_path):
    config = stack.configuration(tmp_path, True, load("hetzner-glm-5.3-flash"), trace=True)
    services = config["services"]
    env = services["raypage"]["environment"]
    assert "proxy" not in services and egress(config) == ["recorder"]
    assert config["networks"]["models"] == {"internal": True}
    assert {k: env[k] for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")} == {
        "HTTP_PROXY": "",
        "HTTPS_PROXY": "",
        "ALL_PROXY": "",
        "NO_PROXY": "*",
    }
    # One route: health reports the real provider and Raypage shares its single key.
    assert env["AI_BASE_URL"] == env["AI_EMBEDDING_BASE_URL"] == "http://recorder:8080/provider"
    assert env["AI_ALLOW_INSECURE_HTTP"] == "true" and "AI_EMBEDDING_API_KEY_FILE" not in env
    assert env["AI_API_KEY_FILE"] == "/run/secrets/provider"
    routes = json.loads(services["recorder"]["environment"]["RECORDER_ROUTES"])
    assert routes == {"provider": "https://inference.hetzner.com/v1"}
    recorder.routes(services["recorder"]["environment"]["RECORDER_ROUTES"])
    assert services["recorder"]["networks"] == ["models", "outbound"]
    assert f"{tmp_path / 'trace'}:/trace" in services["recorder"]["volumes"]
    assert not any("secrets" in v for v in services["recorder"]["volumes"])
    assert services["recorder"]["cap_drop"] == ["ALL"]
    assert services["recorder"]["user"] == "65534:65534"
    assert services["recorder"]["healthcheck"]["test"][0] == "CMD"


def test_compose_with_trace_mixed(tmp_path):
    custom = tmp_path / "mixed.toml"
    custom.write_text(MIXED)
    config = stack.configuration(tmp_path, True, load(str(custom)), trace=True)
    env = config["services"]["raypage"]["environment"]
    assert env["AI_BASE_URL"] == "http://recorder:8080/provider"
    assert env["AI_EMBEDDING_BASE_URL"] == "http://recorder:8080/embedding"
    assert env["AI_EMBEDDING_API_KEY_FILE"] == "/run/secrets/embedding"
    routes = json.loads(config["services"]["recorder"]["environment"]["RECORDER_ROUTES"])
    assert routes == {
        "provider": "https://chat.example.com/v1",
        "embedding": "https://embed.example.org/v1",
    }
    assert egress(config) == ["recorder"]


def test_compose_with_trace_check(tmp_path):
    config = stack.configuration(tmp_path, False, trace=True)
    services = config["services"]
    assert egress(config) == []
    assert config["networks"]["upstream"] == {"internal": True}
    assert services["fixture"]["networks"] == ["upstream"]
    assert services["recorder"]["networks"] == ["models", "upstream"]
    routes = services["recorder"]["environment"]["RECORDER_ROUTES"]
    assert recorder.routes(routes) == {"provider": recorder.PLAIN}
    assert "AI_API_KEY_FILE" not in services["raypage"]["environment"]


def embedding(seq, time, text):
    return {
        "seq": seq,
        "time": time,
        "kind": "embeddings",
        "embedding": {"inputs": 1, "input": text},
    }


def chat(seq, time, question, documents=("doc",)):
    content = {
        "conversation_context": [],
        "question": question,
        "source_excerpts": [
            {"id": i, "document": d, "page": 1, "text": "x"} for i, d in enumerate(documents, 1)
        ],
    }
    request = {"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": ""}]}
    request["messages"][1]["content"] = json.dumps(content)
    return {"seq": seq, "time": time, "kind": "chat", "status": 200, "request": request}


def seqs(entries):
    return [[e[k] and e[k]["seq"] for k in ("embedding", "chat")] for e in entries]


def test_assign_handles_duplicates_gaps_and_strays():
    t = "2026-01-01T00:00:00+00:00"
    questions = ["X", "X", "Y", None, "Z", "X"]
    calls = [
        embedding(1, t, "X"),  # first X: searched but no answer call
        embedding(2, t, "X"),
        chat(3, t, "X"),
        chat(4, t, "unrelated"),  # fits no turn
        embedding(5, t, "Y\nKontext: X"),
        chat(6, t, "Y"),
        # None: a skipped follow-up never reaches Raypage; Z made no call at all.
        embedding(7, t, "X 2025"),
        chat(8, t, "X"),
        chat(9, t, "X"),  # a second answer call for the same turn
    ]
    mapped, unmapped = traces.assign(calls, questions)
    assert seqs(mapped) == [[1, None], [2, 3], [5, 6], [None, None], [None, None], [7, 8]]
    assert [c["seq"] for c in unmapped] == [4, 9]


def test_build_splits_passes_and_import():
    turns = [{"id": "A", "question": "X"}, {"id": "B", "question": "X"}]
    starts = ["2026-01-01T00:01:00+00:00", "2026-01-01T00:02:00+00:00"]
    records = [{"series": {"index": n}, "observations": [{"id": "A"}, {"id": "B"}]} for n in (1, 2)]
    calls = [
        {"seq": 1, "time": "2026-01-01T00:00:30+00:00", "kind": "embeddings", "embedding": {}},
        embedding(2, "2026-01-01T00:01:01+00:00", "X"),
        chat(3, "2026-01-01T00:01:02+00:00", "X"),
        embedding(4, "2026-01-01T00:01:03+00:00", "X"),
        chat(5, "2026-01-01T00:01:04+00:00", "X"),
        # Pass 2: A has no answer call, B does.
        embedding(6, "2026-01-01T00:02:01+00:00", "X"),
        embedding(7, "2026-01-01T00:02:03+00:00", "X"),
        chat(8, "2026-01-01T00:02:04+00:00", "X"),
    ]
    first, second = traces.build(calls, 0, starts, records, turns)
    assert first["import_calls"] == 1 and [t["id"] for t in first["turns"]] == ["A", "B"]
    assert seqs(first["turns"]) == [[2, 3], [4, 5]] and not first["unmapped"]
    assert seqs(second["turns"]) == [[6, None], [7, 8]] and not second["unmapped"]
    assert traces.problems(first, ["doc"], every_turn=True) == []
    assert traces.problems(second, ["doc"], every_turn=True) == [
        "no chat call for 1 turns, first A"
    ]
    assert traces.problems(second, ["other"]) == ["excerpt titles that are not document ids"]
    # Unreadable times keep every call, unmapped where nothing fits.
    calls[3]["time"] = "yesterday"
    broken = traces.build(calls, 2, starts, records, turns)
    assert broken[0]["import_calls"] is None and broken[0]["unreadable_lines"] == 2
    assert traces.problems(broken[0], ["doc"])[:2] == ["2 unreadable lines", "4 unmapped calls"]


@pytest.fixture
def dataset(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus, "render", lambda doc, identity: (b"pdf", doc.pages, "test"))
    root = tmp_path / "v1"
    corpus.generate(root, suite="household")
    return root, json.loads((root / "manifest.json").read_bytes())


@pytest.fixture
def docker(monkeypatch, dataset):
    """Replace Docker. The fake recorder writes one search and one answer call per turn."""
    _, spec = dataset
    seen = {"configs": [], "calls": None}

    def write_calls(trace, passes):
        lines = [json.dumps({"seq": 1, "time": "2026-01-01T00:00:00+00:00", "kind": "embeddings"})]
        documents = [d["id"] for d in spec["documents"]]
        for n in range(1, passes + 1):
            for i, turn in enumerate(spec["turns"]):
                time = f"2026-01-0{n + 1}T00:{i // 60:02d}:{i % 60:02d}+00:00"
                for call in (
                    embedding(0, time, turn["question"]),
                    chat(0, time, turn["question"], documents[:2]),
                ):
                    call["seq"] = len(lines) + 1
                    lines.append(json.dumps(call))
        (trace / "calls.jsonl").write_text(seen["calls"] or "\n".join(lines) + "\n")

    def fake(command, **kwargs):
        config = Path(command[command.index("-f") + 1])
        if "run" not in command:
            return subprocess.CompletedProcess(command, 0, None)
        compose = json.loads(config.read_bytes())
        seen["configs"].append(compose)
        passes = int(compose["services"]["client"]["command"][-1])
        if "recorder" in compose["services"] and seen["calls"] != "missing":
            write_calls(config.parent / "trace", passes)
        profile = json.loads((config.parent / "input/profile.json").read_text())
        result = {
            "profile": {**profile, "version": "0.2.15"},
            "imports": [],
            "pages": {},
            "passes": [
                {
                    "started": f"2026-01-0{n + 1}T00:00:00+00:00",
                    "observations": [
                        {"id": t["id"], "answer": "a", "seconds": 1, "warnings": []}
                        for t in spec["turns"]
                    ],
                }
                for n in range(1, passes + 1)
            ],
        }
        return subprocess.CompletedProcess(command, 0, json.dumps(result))

    monkeypatch.setattr(stack, "local_docker_env", dict)
    monkeypatch.setattr(stack.subprocess, "run", fake)
    monkeypatch.setattr("builtins.input", lambda text: text.split("'")[1])
    monkeypatch.setattr("getpass.getpass", lambda _: KEY)
    return seen


def test_live_trace_files_are_hashed_and_mapped(dataset, docker, capsys):
    root, spec = dataset
    outputs = stack.run(
        root, live=True, profile=load("hetzner-glm-5.3-flash"), trace=True, repeats=2
    )
    assert "Warning" not in capsys.readouterr().err
    assert egress(docker["configs"][0]) == ["recorder"]
    for output in outputs:
        run, *_ = load_run(root, output)
        path = traces.path_for(output)
        assert path.name == output.name.replace("live-", "trace-")
        assert sha256(path.read_bytes()).hexdigest() == run["trace_sha256"]
        trace, notice = traces.load(output, run)
        assert notice is None and trace["import_calls"] == 1 and not trace["unmapped"]
        assert [t["id"] for t in trace["turns"]] == [t["id"] for t in spec["turns"]]
        assert all(t["chat"] and t["embedding"] for t in trace["turns"])
    for path in root.rglob("*"):
        assert path.is_dir() or KEY.encode() not in path.read_bytes()
    assert KEY not in json.dumps(docker["configs"])


@pytest.mark.parametrize("calls", ["missing", "not json\n{}\n"])
def test_live_run_survives_a_broken_trace(dataset, docker, capsys, calls):
    root, _ = dataset
    docker["calls"] = calls
    (output,) = stack.run(root, live=True, profile=load("hetzner-glm-5.3-flash"), trace=True)
    assert "Warning: Trace incomplete" in capsys.readouterr().err
    run, *_ = load_run(root, output)
    trace, notice = traces.load(output, run)
    if calls == "missing":
        assert "trace_sha256" not in run and notice == "no trace recorded for this run"
        assert not list(root.glob("trace-*.json"))
    else:
        assert trace["unreadable_lines"] == 2 and not any(t["chat"] for t in trace["turns"])


def test_live_run_survives_a_trace_crash(dataset, docker, capsys, monkeypatch):
    root, _ = dataset
    monkeypatch.setattr(traces, "build", lambda *args: 1 / 0)
    (output,) = stack.run(root, live=True, profile=load("hetzner-glm-5.3-flash"), trace=True)
    assert "ZeroDivisionError" in capsys.readouterr().err
    assert "trace_sha256" not in load_run(root, output)[0]


def test_check_fails_on_a_broken_trace(dataset, docker, monkeypatch):
    root, _ = dataset
    monkeypatch.setattr(stack, "check_fixture", lambda record, turns: None)
    assert len(stack.run(root, trace=True, repeats=2)) == 2
    docker["calls"] = "garbage\n"
    with pytest.raises(RuntimeError, match="Trace incomplete"):
        stack.run(root, trace=True)
    # The run file is still written before the check fails.
    assert len(list(root.glob("fixture-*.json"))) == 3
