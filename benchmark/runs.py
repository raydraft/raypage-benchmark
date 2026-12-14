"""Locate and validate recorded live runs, apart from the hashed scoring rules."""

import json
import re
from hashlib import sha256
from pathlib import Path

PROFILE = ("chat_model", "embedding_model", "provider", "version")
ENDPOINT = ("base_url", "embedding_base_url", "json_mode")
SERIES = ("count", "id", "index")


def live_path(path: Path):
    if path.is_dir():
        latest = max(path.glob("live-*.json"), default=None)
        if latest is None:
            raise SystemExit(f"No live run found in {path}")
        return latest
    if not path.is_file() or path.suffix != ".json":
        raise SystemExit(f"Expected a live JSON file or run directory, got {path}")
    return path


def text(value):
    return type(value) is str and bool(value) and not any(c.isspace() for c in value)


def check_system(run):
    """Structural checks of the recorded configuration. Any well-formed profile is accepted."""
    profile = run.get("profile")
    if not isinstance(profile, dict) or sorted(profile) != list(PROFILE):
        raise ValueError("Invalid recorded profile")
    if not all(text(profile[k]) for k in PROFILE):
        raise ValueError("Invalid recorded profile")
    if not text(run.get("image")) or run["image"].startswith("-"):
        raise ValueError("Invalid recorded image")
    if type(run.get("reasoning_effort")) is not str:
        raise ValueError("Invalid recorded reasoning effort")
    if "profile_name" in run and not text(run["profile_name"]):
        raise ValueError("Invalid recorded profile name")
    if "endpoint" in run:
        endpoint = run["endpoint"]
        if (
            not isinstance(endpoint, dict)
            or sorted(endpoint) != list(ENDPOINT)
            or not all(text(endpoint[k]) for k in ENDPOINT[:2])
            or type(endpoint["json_mode"]) is not bool
        ):
            raise ValueError("Invalid recorded endpoint")
        # Raypage reports "mixed" exactly when chat and embedding URLs differ.
        if (profile["provider"] == "mixed") != (
            endpoint["base_url"] != endpoint["embedding_base_url"]
        ):
            raise ValueError("Invalid recorded endpoint")
    if "trace_sha256" in run and not (
        type(run["trace_sha256"]) is str and re.fullmatch(r"[0-9a-f]{64}", run["trace_sha256"])
    ):
        raise ValueError("Invalid recorded trace hash")
    if "series" in run:
        series = run["series"]
        if (
            not isinstance(series, dict)
            or sorted(series) != list(SERIES)
            or not text(series["id"])
            or type(series["index"]) is not int
            or type(series["count"]) is not int
            or not 1 <= series["index"] <= series["count"]
        ):
            raise ValueError("Invalid recorded series")


def load_run(root: Path, observations: Path):
    manifest = (root / "manifest.json").read_bytes()
    labels = (root / "references.json").read_bytes()
    run = json.loads(observations.read_bytes())
    spec = json.loads(manifest)
    if not isinstance(run, dict) or "mode" not in run:
        raise ValueError(f"{observations.name} is not a run file")
    if run["mode"] != "live":
        raise ValueError("Protocol fixtures do not measure quality")
    check_system(run)
    if (
        sha256(manifest).hexdigest() != run["manifest_sha256"]
        or sha256(labels).hexdigest() != spec["references_sha256"]
    ):
        raise ValueError("Mismatched dataset or references")
    refs = json.loads(labels)
    rows = run["observations"]
    if [r["id"] for r in rows] != [t["id"] for t in spec["turns"]]:
        raise ValueError("Incomplete or reordered turns")
    return run, refs, spec["turns"]
