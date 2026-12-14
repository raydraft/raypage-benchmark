import pytest

from benchmark import profile as profiles
from benchmark import proxy
from benchmark.stack import BASELINE, FIXTURE, FIXTURE_PROFILE, configuration

GOOD = """
provider = "openai"
base_url = "https://api.example.com:8443/v1/"
embedding_base_url = "https://embed.example.org/v1"
chat_model = "vendor/chat-1"
embedding_model = "vendor/embed-1"
reasoning_effort = ""
json_mode = false
"""


def write(tmp_path, body, name="custom"):
    path = tmp_path / f"{name}.toml"
    path.write_text(body)
    return str(path)


def test_default_profile_reproduces_the_baseline():
    profile = profiles.load(profiles.DEFAULT)
    assert {**profiles.health(profile), "version": BASELINE["version"]} == BASELINE
    assert profiles.environment(profile) == {
        "AI_PROVIDER": "hetzner",
        "AI_BASE_URL": "https://inference.hetzner.com/v1",
        "AI_EMBEDDING_BASE_URL": "https://inference.hetzner.com/v1",
        "AI_CHAT_MODEL": "zai-org/GLM-5.3-Flash",
        "AI_EMBEDDING_MODEL": "BAAI/bge-m3",
        "AI_REASONING_EFFORT": "low",
        "AI_JSON_MODE": "true",
    }
    assert profile["rates"] == {
        "as_of": "2026-12-14",
        "input": "0.10",
        "output": "0.40",
        "embedding": "0.01",
    }
    assert profiles.allowlist(profile) == ["inference.hetzner.com:443"]
    assert {**profiles.health(FIXTURE_PROFILE), "version": "0.2.15"} == FIXTURE
    assert profiles.DEFAULT in profiles.shipped()


def test_mixed_profile_from_path(tmp_path):
    profile = profiles.load(write(tmp_path, GOOD))
    assert profile["name"] == "custom" and profile["rates"] is None
    assert profile["base_url"] == "https://api.example.com:8443/v1"
    assert profiles.health(profile)["provider"] == "mixed"
    env = profiles.environment(profile)
    assert env["AI_JSON_MODE"] == "false" and env["AI_REASONING_EFFORT"] == ""
    assert env["AI_EMBEDDING_BASE_URL"] == "https://embed.example.org/v1"
    assert profiles.allowlist(profile) == ["api.example.com:8443", "embed.example.org:443"]
    live = configuration(tmp_path, True, profile)
    raypage = live["services"]["raypage"]["environment"]
    # Each endpoint reads its own key file. One provider's key never goes to the other host.
    assert raypage["AI_API_KEY_FILE"] == "/run/secrets/provider"
    assert raypage["AI_EMBEDDING_API_KEY_FILE"] == "/run/secrets/embedding"
    mounts = [
        v.rpartition(":")[0].rpartition(":")[2] for v in live["services"]["raypage"]["volumes"]
    ]
    assert {"/run/secrets/provider", "/run/secrets/embedding"} <= set(mounts)
    assert {k: raypage[k] for k in env} == env
    allow = live["services"]["proxy"]["environment"]["PROXY_ALLOW"]
    assert allow == "api.example.com:8443,embed.example.org:443"
    # Same URL after Raypage's normalization is not mixed.
    same = GOOD.replace("https://embed.example.org/v1", "https://api.example.com:8443/v1")
    profile = profiles.load(write(tmp_path, same, "same"))
    assert profiles.health(profile)["provider"] == "openai"
    assert profiles.allowlist(profile) == ["api.example.com:8443"]
    assert "AI_EMBEDDING_API_KEY_FILE" not in str(configuration(tmp_path, True, profile))


def test_image_override_is_never_pulled(tmp_path):
    config = configuration(tmp_path, False, image="raypage:dev", repeats=3)
    assert config["services"]["raypage"]["image"] == "raypage:dev"
    assert config["services"]["raypage"]["pull_policy"] == "never"
    assert config["services"]["client"]["command"][-1] == "3"
    assert "pull_policy" not in configuration(tmp_path, False)["services"]["raypage"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (('"openai"', '"ollama"'), "local provider ollama"),
        (('"openai"', '"anthropic"'), "provider must be one of"),
        (("https://api", "http://api"), "only HTTPS"),
        (("https://api", "ftp://api"), "absolute HTTPS URL"),
        (("https://api", "https://user:pw@api"), "credentials"),
        (('v1/"', 'v1?key=1"'), "query or fragment"),
        (('v1/"', 'v1#frag"'), "query or fragment"),
        (("json_mode = false", 'api_key = "sk-1"'), "must not contain credentials"),
        (("json_mode = false", "temperature = 0.1"), "unknown fields temperature"),
        (('chat_model = "vendor/chat-1"\n', ""), "missing fields chat_model"),
        (('"vendor/chat-1"', '"two words"'), "chat_model"),
        (('reasoning_effort = ""', "reasoning_effort = 1"), "reasoning_effort"),
        (("json_mode = false", 'json_mode = "no"'), "json_mode"),
        (("https://api.example.com:8443", "https://api.example.com:99999"), "not a valid URL"),
    ],
)
def test_bad_profiles(tmp_path, change, message):
    old, new = change
    assert old in GOOD
    with pytest.raises(ValueError, match=message):
        profiles.load(write(tmp_path, GOOD.replace(old, new)))


@pytest.mark.parametrize(
    ("rates", "message"),
    [
        ('as_of = "2026-12-14"\ninput = 0.1\noutput = "1"\nembedding = "0"', "decimal string"),
        ('as_of = "yesterday"\ninput = "1"\noutput = "1"\nembedding = "0"', "as_of"),
        ('as_of = 2026-12-14\ninput = "-1"\noutput = "1"\nembedding = "0"', "non-negative"),
        ('as_of = 2026-12-14\ninput = "1"\noutput = "1"', "exactly"),
        ('as_of = 2026-12-14\ninput = "1"\noutput = "1"\nembedding = "0"\ntoken = "x"', "creden"),
    ],
)
def test_bad_rates(tmp_path, rates, message):
    with pytest.raises(ValueError, match=message):
        profiles.load(write(tmp_path, f"{GOOD}\n[rates]\n{rates}\n"))


def test_rates_accept_toml_dates(tmp_path):
    body = f'{GOOD}\n[rates]\nas_of = 2026-12-14\ninput = "1"\noutput = "2"\nembedding = "0"\n'
    assert profiles.load(write(tmp_path, body))["rates"]["as_of"] == "2026-12-14"


def test_profile_lookup_errors(tmp_path):
    with pytest.raises(ValueError, match="Unknown profile 'missing'"):
        profiles.load("missing")
    with pytest.raises(ValueError, match="Cannot read"):
        profiles.load(str(tmp_path / "absent.toml"))
    with pytest.raises(ValueError, match="Invalid TOML"):
        profiles.load(write(tmp_path, "provider = "))
    hetzner = GOOD.replace('"openai"', '"hetzner"').replace(
        "https://api.example.com:8443/v1/", "https://inference.hetzner.com/v1"
    )
    with pytest.raises(ValueError, match="reasoning_effort=low"):
        profiles.load(write(tmp_path, hetzner))


def test_proxy_allowlist_decision(monkeypatch):
    allow = frozenset({"inference.hetzner.com:443", "[2001:db8::1]:8443"})
    assert proxy.target("inference.hetzner.com:443", allow) == ("inference.hetzner.com", 443)
    assert proxy.target("[2001:db8::1]:8443", allow) == ("2001:db8::1", 8443)
    for path in ("inference.hetzner.com:80", "evil.example:443", "inference.hetzner.com", ""):
        assert proxy.target(path, allow) is None

    calls = []

    def connect(address, timeout):
        calls.append(address)
        raise ConnectionRefusedError  # stop before any tunnelling

    monkeypatch.setattr(proxy, "ALLOW", allow)
    monkeypatch.setattr(proxy.socket, "create_connection", connect)
    handler = object.__new__(proxy.Tunnel)
    handler.send_error = lambda code: calls.append(code)
    handler.path = "evil.example:443"
    handler.do_CONNECT()
    assert calls == [403]
    handler.path = "inference.hetzner.com:443"
    with pytest.raises(ConnectionRefusedError):
        handler.do_CONNECT()
    assert calls == [403, ("inference.hetzner.com", 443)]


def test_proxy_reads_allowlist_from_environment(monkeypatch):
    import importlib

    monkeypatch.setenv("PROXY_ALLOW", "a.example:443,b.example:8443")
    try:
        assert importlib.reload(proxy).ALLOW == {"a.example:443", "b.example:8443"}
        monkeypatch.delenv("PROXY_ALLOW")
        assert importlib.reload(proxy).ALLOW == frozenset()
    finally:
        importlib.reload(proxy)
