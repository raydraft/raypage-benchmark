"""Short-lived Compose projects for the Raypage adapter."""

import json
import os
import secrets
import subprocess
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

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
HERE = Path(__file__).resolve().parent


def configuration(work: Path, live: bool):
    password = secrets.token_hex(24)
    profile = BASELINE if live else FIXTURE
    endpoint = "https://inference.hetzner.com/v1" if live else "http://fixture:8080/v1"
    env = {
        "DATABASE_URL": f"postgresql://postgres:{password}@db/raypage",
        "APP_ORIGIN": "http://raypage:8000",
        "RAYPAGE_UPDATE_CHECKS": "false",
        "AI_PROVIDER": profile["provider"],
        "AI_BASE_URL": endpoint,
        "AI_EMBEDDING_BASE_URL": endpoint,
        "AI_CHAT_MODEL": profile["chat_model"],
        "AI_EMBEDDING_MODEL": profile["embedding_model"],
        "AI_REASONING_EFFORT": "low",
        "AI_JSON_MODE": "true",
        "HTTP_PROXY": "",
        "HTTPS_PROXY": "",
        "ALL_PROXY": "",
        "NO_PROXY": "*",
    }

    def script(name):
        return {
            "image": PYTHON,
            "user": "65534:65534",
            "command": ["python", "-B", f"/{name}.py"],
            "volumes": [f"{HERE / name}.py:/{name}.py:ro"],
            "cap_drop": ["ALL"],
            "healthcheck": {"disable": True},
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
            "image": APP,
            "networks": ["database", "client", "models"],
            "volumes": ["archive:/app/data"],
            "environment": env,
            "depends_on": {"db": {"condition": "service_healthy"}},
            "healthcheck": {"interval": "3s", "timeout": "5s", "retries": 30},
        },
        "client": {**script("raypage"), "networks": ["client"], "profiles": ["client"]},
    }
    services["client"]["volumes"].append(f"{work / 'input'}:/input:ro")
    networks = {n: {"internal": True} for n in ("database", "client", "models")}
    if live:
        networks["outbound"] = {}
        services["proxy"] = {**script("proxy"), "networks": ["models", "outbound"]}
        env.update(
            HTTPS_PROXY="http://proxy:8080",
            NO_PROXY="localhost,127.0.0.1",
            AI_API_KEY_FILE="/run/secrets/provider",
        )
        services["raypage"]["volumes"].append(f"{work / 'provider'}:/run/secrets/provider:ro")
    else:
        services["fixture"] = {**script("fixture"), "networks": ["models"]}
    services["proxy" if live else "fixture"]["healthcheck"] = {
        "test": [
            "CMD",
            "python",
            "-c",
            "import socket; socket.create_connection(('127.0.0.1',8080),2).close()",
        ],
        "interval": "2s",
    }
    return {"services": services, "networks": networks, "volumes": {"database": {}, "archive": {}}}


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


def execute(work: Path, live: bool):
    project = "rpb-" + secrets.token_hex(8)
    config = work / "compose.json"
    config.write_text(serialize(configuration(work, live)))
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


def run(root: Path, *, live: bool = False):
    from getpass import getpass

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
        pricing = estimate(spec, json.loads(labels.read_bytes())) if live else None
        labels.unlink()
        (bundle / "profile.json").write_text(serialize(BASELINE if live else FIXTURE))
        if live:
            print(
                f"Paid Hetzner run for {digest}: {len(spec['documents'])} imports, "
                f"document and query embeddings, {len(spec['turns'])} turns."
            )
            print(
                f"Models: {BASELINE['embedding_model']}, {BASELINE['chat_model']}, reasoning low."
            )
            print(
                f"Approx. EUR {float(pricing['estimate_eur']):.2f} before VAT, cache discounts and rounding "
                f"(rates as of {pricing['rates_eur_per_million']['as_of']}). No spending cap."
            )
            print(
                "Assumes 8,000 input and 400 output tokens per turn and 3 characters per embedding token."
            )
            if input("Type 'approve " + digest[:12] + "' to proceed: ") != "approve " + digest[:12]:
                raise SystemExit("Cancelled")
            token = getpass("Dedicated test API key: ").strip()
            if not token:
                raise SystemExit("Missing test key")
            key = work / "provider"
            key.write_text(token)
            key.chmod(0o444)
        started = datetime.now(UTC)
        record = execute(work, live)
        record.update(
            mode="live" if live else "fixture",
            manifest_sha256=digest,
            image=APP,
            pricing=pricing,
            reasoning_effort="low",
            started=started.isoformat(),
        )
        output = root / (record["mode"] + "-" + started.strftime("%Y%m%dT%H%M%S%f") + ".json")
        with output.open("x", encoding="utf-8") as file:
            file.write(serialize(record))
        if not live:
            check_fixture(record, spec["turns"])
        return output
