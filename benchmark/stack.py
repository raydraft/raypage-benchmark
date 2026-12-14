"""Short-lived Compose projects for the Raypage adapter."""

import json
import os
import secrets
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from . import profile as profiles
from . import traces
from .corpus import generate, serialize
from .fixture import history_marker
from .pricing import estimate

APP = "ghcr.io/raydraft/raypage@sha256:339dca967242709a4a9352f372d37811e6acd0b14a860d7c8a40a9612a3eff1d"
PYTHON = "python@sha256:9aaa474097d094040649f2162a627c0049b408f52138d980916788d80f04802f"
POSTGRES = "postgres@sha256:4ea94de574c17f0372722806c949757050fbb1cd7648410fe45d6bba275cc00e"
BASELINE = {
    "provider": "hetzner",
    "chat_model": "zai-org/GLM-5.3-Flash",
    "embedding_model": "BAAI/bge-m3",
    "version": "0.2.15",
}
FIXTURE = {
    "provider": "openai",
    "chat_model": "fixture",
    "embedding_model": "fixture",
    "version": "0.2.15",
}
FIXTURE_PROFILE = {
    "name": "fixture",
    "provider": "openai",
    "base_url": "http://fixture:8080/v1",
    "embedding_base_url": "http://fixture:8080/v1",
    "chat_model": "fixture",
    "embedding_model": "fixture",
    "reasoning_effort": "low",
    "json_mode": True,
    "rates": None,
}
HERE = Path(__file__).resolve().parent
STAMP = "%Y%m%dT%H%M%S%f"
RECORDER = "http://recorder:8080"
LISTENING = {
    "test": [
        "CMD",
        "python",
        "-c",
        "import socket; socket.create_connection(('127.0.0.1',8080),2).close()",
    ],
    "interval": "2s",
}


def selected(profile, live):
    return (profile or profiles.load(profiles.DEFAULT)) if live else FIXTURE_PROFILE


def configuration(work: Path, live: bool, profile=None, image=APP, repeats=1, trace=False):
    profile = selected(profile, live)
    password = secrets.token_hex(24)
    env = {
        "DATABASE_URL": f"postgresql://postgres:{password}@db/raypage",
        "APP_ORIGIN": "http://raypage:8000",
        "RAYPAGE_UPDATE_CHECKS": "false",
        **profiles.environment(profile),
        "HTTP_PROXY": "",
        "HTTPS_PROXY": "",
        "ALL_PROXY": "",
        "NO_PROXY": "*",
    }

    services = {
        "db": {
            "image": POSTGRES,
            "environment": {"POSTGRES_PASSWORD": password, "POSTGRES_DB": "raypage"},
            "networks": ["database"],
            "volumes": ["database:/var/lib/postgresql"],
            "healthcheck": {
                "test": ["CMD", "pg_isready", "-U", "postgres", "-d", "raypage", "-h", "127.0.0.1"],
                "interval": "2s",
                "timeout": "3s",
                "retries": 30,
            },
        },
        "raypage": {
            "image": image,
            "networks": ["database", "client", "models"],
            "volumes": ["archive:/app/data"],
            "environment": env,
            "depends_on": {"db": {"condition": "service_healthy"}},
            "healthcheck": {"interval": "3s", "timeout": "5s", "retries": 30},
        },
        "client": {**script("raypage"), "networks": ["client"], "profiles": ["client"]},
    }
    if image != APP:
        services["raypage"]["pull_policy"] = "never"  # a local development build
    services["client"]["command"].append(str(repeats))
    services["client"]["volumes"].append(f"{work / 'input'}:/input:ro")
    networks = {n: {"internal": True} for n in ("database", "client", "models")}
    if trace:
        recorder(services, networks, env, work, live, profile)
    elif live:
        networks["outbound"] = {}
        services["proxy"] = {
            **script("proxy"),
            "networks": ["models", "outbound"],
            "environment": {"PROXY_ALLOW": ",".join(profiles.allowlist(profile))},
        }
        env.update(HTTPS_PROXY="http://proxy:8080", NO_PROXY="localhost,127.0.0.1")
    if live:
        env["AI_API_KEY_FILE"] = "/run/secrets/provider"
        if profiles.mixed(profile):
            # Never send one provider's key to another host: the second endpoint gets its own.
            env["AI_EMBEDDING_API_KEY_FILE"] = "/run/secrets/embedding"
            services["raypage"]["volumes"].append(f"{work / 'embedding'}:/run/secrets/embedding:ro")
        services["raypage"]["volumes"].append(f"{work / 'provider'}:/run/secrets/provider:ro")
    else:
        # With a trace only the recorder reaches the fixture.
        services["fixture"] = {**script("fixture"), "networks": ["upstream" if trace else "models"]}
    for name in ("proxy", "fixture", "recorder"):
        if name in services:
            services[name]["healthcheck"] = dict(LISTENING)
    return {"services": services, "networks": networks, "volumes": {"database": {}, "archive": {}}}


def script(name):
    return {
        "image": PYTHON,
        "user": "65534:65534",
        "command": ["python", "-B", f"/{name}.py"],
        "volumes": [f"{HERE / name}.py:/{name}.py:ro"],
        "cap_drop": ["ALL"],
        "healthcheck": {"disable": True},
    }


def recorder(services, networks, env, work, live, profile):
    """Route Raypage's model calls through the recorder, the only service with egress."""
    # One route per endpoint. Two routes keep /api/health at "mixed" and each key on its own
    # upstream; one shared route keeps the real provider name and Raypage's single key.
    embedding = "embedding" if profiles.mixed(profile) else "provider"
    upstreams = {"provider": profile["base_url"], embedding: profile["embedding_base_url"]}
    env.update(
        AI_BASE_URL=f"{RECORDER}/provider",
        AI_EMBEDDING_BASE_URL=f"{RECORDER}/{embedding}",
        AI_ALLOW_INSECURE_HTTP="true",  # plain HTTP only inside the internal models network
    )
    egress = "outbound" if live else "upstream"
    networks[egress] = {} if live else {"internal": True}
    service = script("recorder")
    service["volumes"].append(f"{work / 'trace'}:/trace")
    services["recorder"] = {
        **service,
        "networks": ["models", egress],
        "environment": {"RECORDER_ROUTES": json.dumps(upstreams, sort_keys=True)},
    }


def local_docker_env():
    env = {
        k: os.environ[k]
        for k in ("PATH", "HOME", "TMPDIR", "USER", "SYSTEMROOT")
        if k in os.environ
    }
    if os.environ.get("DOCKER_CONTEXT"):
        env["DOCKER_CONTEXT"] = os.environ["DOCKER_CONTEXT"]
    elif os.environ.get("DOCKER_HOST"):
        env["DOCKER_HOST"] = os.environ["DOCKER_HOST"]
    endpoint = subprocess.check_output(
        ["docker", "context", "inspect", "--format", '{{(index .Endpoints "docker").Host}}'],
        env=env,
        text=True,
    ).strip()
    if not endpoint.startswith(("unix://", "npipe://")):
        raise RuntimeError("A local Docker context is required")
    env.pop("DOCKER_CONTEXT", None)
    env["DOCKER_HOST"] = endpoint
    return env


def execute(work: Path, live: bool, profile=None, image=APP, repeats=1, trace=False):
    project = "rpb-" + secrets.token_hex(8)
    config = work / "compose.json"
    config.write_text(serialize(configuration(work, live, profile, image, repeats, trace)))
    command = [
        "docker",
        "compose",
        "--project-name",
        project,
        "--env-file",
        os.devnull,
        "-f",
        str(config),
    ]
    env = local_docker_env()

    def compose(*args, capture=False):
        return subprocess.run(
            command + list(args),
            check=True,
            env=env,
            text=True,
            stdout=subprocess.PIPE if capture else None,
        ).stdout

    try:
        print("Starting isolated Raypage stack...", file=sys.stderr, flush=True)
        compose("up", "-d", "--wait", "--wait-timeout", "120")
        return json.loads(compose("run", "--rm", "--no-deps", "-T", "client", capture=True))
    finally:
        original = sys.exception()
        print("Removing isolated stack...", file=sys.stderr, flush=True)
        try:
            compose("down", "--volumes", "--timeout", "10")
        except subprocess.CalledProcessError as cleanup:
            if original is None:
                raise
            original.add_note(f"Cleanup failed for Compose project {project}: {cleanup}")


def check_fixture(record, turns):
    history = []
    for row, turn in zip(record["observations"], turns, strict=True):
        if not turn["follow_up"]:
            history = []
        prefix = f"Kontext {history_marker(history[-6:])} "
        if (
            row["id"] != turn["id"]
            or row.get("error")
            or not row["answer"].startswith(prefix)
            or "99999999999" in row["answer"]
            or not any("nicht belegten Zahlen" in w for w in row["warnings"])
            or not row["citations"]
            or not row["citations"][0]["document"]
        ):
            raise RuntimeError(f"Protocol check failed on {turn['id']}")
        history.extend(
            [
                {"role": "user", "content": turn["question"]},
                {"role": "assistant", "content": row["answer"][:16000]},
            ]
        )


def approval(spec, digest, profile, image, repeats, pricing):
    """Lines shown before a paid run. They name the real endpoint, models and cost basis."""
    effort = profile["reasoning_effort"] or "not sent"
    build = f"pinned {BASELINE['version']}" if image == APP else f"{image} (override)"
    hosts = ", ".join(profiles.hosts(profile))
    lines = [
        (
            f"Paid inference run for {digest}: {len(spec['documents'])} imports, "
            f"document and query embeddings, {len(spec['turns'])} turns x {repeats} pass(es)."
        ),
        f"Profile {profile['name']}: {profile['provider']} at {hosts}.",
        (
            f"Models: {profile['embedding_model']}, {profile['chat_model']}, reasoning {effort}, "
            f"JSON mode {'on' if profile['json_mode'] else 'off'}. Raypage image: {build}."
        ),
    ]
    if profiles.mixed(profile):
        lines.append("Chat and embeddings use different endpoints. Each key is asked separately.")
    if pricing is None:
        lines.append(f"No cost estimate: profile {profile['name']} has no rates. No spending cap.")
        return lines
    rates = pricing["rates_eur_per_million"]
    cost = float(pricing["estimate_eur"])
    return [
        *lines,
        (
            f"Approx. EUR {cost:.2f} before VAT, cache discounts and rounding "
            f"(rates as of {rates['as_of']}). No spending cap."
        ),
        (
            "Assumes 8,000 input and 400 output tokens per turn and pass, "
            "and 3 characters per embedding token."
        ),
    ]


def key_prompts(profile):
    """Key file name and prompt for every endpoint that needs its own key."""
    if not profiles.mixed(profile):
        return {"provider": "Dedicated test API key: "}
    chat, embedding = (urlsplit(profile[k]).netloc for k in ("base_url", "embedding_base_url"))
    return {
        "provider": f"Dedicated test API key for chat at {chat}: ",
        "embedding": f"Dedicated test API key for embeddings at {embedding}: ",
    }


def records(result, started, repeats, fields):
    """Split one client result into self-contained single-run records with series metadata."""
    passes = result["passes"]
    if len(passes) != repeats:
        raise RuntimeError("Incomplete passes")
    times = [started]
    for item in passes[1:]:
        # Strictly increasing start times keep file names unique and ordered.
        reported = datetime.fromisoformat(item["started"])
        times.append(max(reported, times[-1] + timedelta(microseconds=1)))
    series = times[0].strftime(STAMP)
    return [
        {
            **{key: result[key] for key in ("profile", "imports", "pages")},
            **fields,
            "observations": item["observations"],
            "started": time.isoformat(),
            "series": {"id": series, "index": index, "count": repeats},
        }
        for index, (item, time) in enumerate(zip(passes, times, strict=True), 1)
    ]


def traced(work: Path, result, runs, spec, strict):
    """Trace file contents per run record (None when nothing was recorded) and any problems."""
    try:
        calls, broken = traces.load_calls(work / "trace" / "calls.jsonl")
    except OSError:
        return [None] * len(runs), ["no trace recorded"]
    starts = [item["started"] for item in result["passes"]]
    built = traces.build(calls, broken, starts, runs, spec["turns"])
    documents = [d["id"] for d in spec["documents"]]
    issues = [issue for t in built for issue in traces.problems(t, documents, strict)]
    return [traces.encode(t) for t in built], list(dict.fromkeys(issues))


def run(
    root: Path,
    *,
    live: bool = False,
    profile=None,
    image: str = APP,
    repeats: int = 1,
    trace: bool = False,
):
    from getpass import getpass

    if type(repeats) is not int or repeats < 1:
        raise ValueError("Repeats must be a positive integer")
    if not image or image.startswith("-") or any(c.isspace() for c in image):
        raise ValueError("Expected a Raypage image reference")
    profile = selected(profile, live)
    expected = profiles.health(profile)
    if image == APP:
        expected["version"] = BASELINE["version"]
    print("Verifying archive and reference data...", file=sys.stderr, flush=True)
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        manifest = (root / "manifest.json").read_bytes()
        digest = sha256(manifest).hexdigest()
        bundle = work / "input"
        spec = json.loads(manifest)
        generate(bundle, spec["seed"], suite=spec.get("suite", "pilot"))
        # Send only regenerated synthetic files, never arbitrary host files.
        if (bundle / "manifest.json").read_bytes() != manifest:
            raise ValueError("Corpus differs from the canonical generator output")
        for source in [bundle / "references.json", *(bundle / "archive").glob("*.pdf")]:
            if source.read_bytes() != (root / source.relative_to(bundle)).read_bytes():
                raise ValueError(f"Dataset file changed: {source.name}")
        labels = bundle / "references.json"
        pricing = None
        if live and profile["rates"]:
            pricing = estimate(spec, json.loads(labels.read_bytes()), profile["rates"], repeats)
        labels.unlink()
        # Only fields /api/health reports; the client compares them key by key.
        (bundle / "profile.json").write_text(serialize(expected))
        if live:
            print("\n".join(approval(spec, digest, profile, image, repeats, pricing)))
            if input("Type 'approve " + digest[:12] + "' to proceed: ") != "approve " + digest[:12]:
                raise SystemExit("Cancelled")
            for name, prompt in key_prompts(profile).items():
                token = getpass(prompt).strip()
                if not token:
                    raise SystemExit("Missing test key")
                key = work / name
                key.write_text(token)
                key.chmod(0o444)
        if trace:
            # Written by the recorder (uid 65534). The temporary parent stays private.
            (work / "trace").mkdir()
            (work / "trace").chmod(0o777)
        started = datetime.now(UTC)
        result = execute(work, live, profile, image, repeats, trace)
        fields = {
            "mode": "live" if live else "fixture",
            "manifest_sha256": digest,
            "image": image,
            "pricing": pricing,
            "reasoning_effort": profile["reasoning_effort"],
            **profiles.record(profile),
        }
        runs = records(result, started, repeats, fields)
        contents, issues = [None] * len(runs), []
        if trace:
            try:
                contents, issues = traced(work, result, runs, spec, strict=not live)
            except Exception as exc:  # noqa: BLE001 - a paid run must never be lost to its trace
                issues = [f"trace processing failed ({type(exc).__name__})"]
        outputs = []
        for record, content in zip(runs, contents, strict=True):
            stamp = datetime.fromisoformat(record["started"]).strftime(STAMP)
            output = root / f"{record['mode']}-{stamp}.json"
            if content is not None:
                record["trace_sha256"] = sha256(content).hexdigest()
            # The run file comes first. Its trace is optional.
            with output.open("x", encoding="utf-8") as file:
                file.write(serialize(record))
            outputs.append(output)
            if content is not None:
                target = traces.path_for(output)
                try:
                    with target.open("xb") as file:
                        file.write(content)
                except OSError as exc:
                    issues.append(f"cannot write {target.name} ({exc.strerror})")
            if not live:
                check_fixture(record, spec["turns"])
        if issues:
            message = "Trace incomplete: " + "; ".join(issues)
            if not live:
                raise RuntimeError(message)
            print(f"Warning: {message}. The run files are kept.", file=sys.stderr, flush=True)
        return outputs
