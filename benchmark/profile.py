"""Model profiles: provider endpoints, models and rates for live runs. Never credentials."""

import re
import tomllib
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlsplit

PROFILES = Path(__file__).resolve().parent / "profiles"
DEFAULT = "hetzner-glm-5.3-flash"
HETZNER_URL = "https://inference.hetzner.com/v1"
PROVIDERS = {"hetzner", "openai"}
LOCAL = {"ollama", "lmstudio"}
REQUIRED = {"provider", "base_url", "chat_model", "embedding_model"}
OPTIONAL = {"embedding_base_url", "reasoning_effort", "json_mode", "rates"}
RATES = {"as_of", "input", "output", "embedding"}
SECRET = re.compile(r"key|token|secret|password|credential|auth", re.IGNORECASE)
NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")


def shipped():
    return sorted(path.stem for path in PROFILES.glob("*.toml"))


def load(reference: str):
    """Load a shipped profile by name or a TOML file by path."""
    if NAME.fullmatch(reference) and not reference.endswith(".toml"):
        path = PROFILES / f"{reference}.toml"
        if not path.is_file():
            raise ValueError(f"Unknown profile {reference!r}. Shipped: {', '.join(shipped())}")
    else:
        path = Path(reference)
    if not NAME.fullmatch(path.stem):
        raise ValueError(f"Profile file name must match {NAME.pattern}: {path.name}")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"Cannot read profile {path}: {exc.strerror}") from None
    except (tomllib.TOMLDecodeError, UnicodeError) as exc:
        raise ValueError(f"Invalid TOML in profile {path}: {exc}") from None
    return validate(data, path.stem)


def validate(data, name):
    def fail(message):
        raise ValueError(f"Profile {name}: {message}")

    nested = data.get("rates") if isinstance(data.get("rates"), dict) else {}
    if secret := sorted(k for k in [*data, *nested] if SECRET.search(k)):
        fail(f"must not contain credentials ({', '.join(secret)}); the key is prompted at run time")
    if unknown := sorted(set(data) - REQUIRED - OPTIONAL):
        fail(f"unknown fields {', '.join(unknown)}")
    if missing := sorted(REQUIRED - set(data)):
        fail(f"missing fields {', '.join(missing)}")
    provider = data["provider"]
    if provider in LOCAL:
        fail(f"local provider {provider} is not supported yet; use hetzner or openai over HTTPS")
    if provider not in PROVIDERS:
        fail(f"provider must be one of {', '.join(sorted(PROVIDERS))}")
    base = endpoint(data["base_url"], "base_url", fail)
    embedding = endpoint(data.get("embedding_base_url", base), "embedding_base_url", fail)
    models = {key: data[key] for key in ("chat_model", "embedding_model")}
    for key, value in models.items():
        if type(value) is not str or not re.fullmatch(r"[\x21-\x7e]{1,200}", value):
            fail(f"{key} must be a non-empty model identifier without spaces")
    effort = data.get("reasoning_effort", "")
    if type(effort) is not str or not re.fullmatch(r"[a-z_-]{0,32}", effort):
        fail("reasoning_effort must be a lowercase word or empty (not sent)")
    if not effort and provider == "hetzner" and base == HETZNER_URL:
        fail("Raypage sends reasoning_effort=low for this endpoint unless it is set")
    if type(data.get("json_mode", True)) is not bool:
        fail("json_mode must be true or false")
    return {
        "name": name,
        "provider": provider,
        "base_url": base,
        "embedding_base_url": embedding,
        **models,
        "reasoning_effort": effort,
        "json_mode": data.get("json_mode", True),
        "rates": rates(data["rates"], fail) if "rates" in data else None,
    }


def endpoint(value, field, fail):
    if type(value) is not str or not value or any(c.isspace() for c in value):
        fail(f"{field} must be an absolute HTTPS URL")
    try:
        parsed = urlsplit(value)
        parsed.port  # noqa: B018 - raises on an invalid port
    except ValueError:
        fail(f"{field} is not a valid URL")
    if parsed.scheme == "http":
        fail(f"{field} uses HTTP; only HTTPS endpoints are supported (local providers come later)")
    if parsed.scheme != "https" or not parsed.hostname:
        fail(f"{field} must be an absolute HTTPS URL")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        fail(f"{field} must not contain credentials")
    if parsed.query or parsed.fragment or "?" in value or "#" in value:
        fail(f"{field} must not contain a query or fragment")
    # Raypage compares endpoints after the same normalization.
    return value.rstrip("/")


def rates(table, fail):
    if not isinstance(table, dict) or set(table) != RATES:
        fail(f"rates must contain exactly {', '.join(sorted(RATES))}")
    as_of = table["as_of"]
    as_of = as_of.isoformat() if type(as_of) is date else as_of
    try:
        date.fromisoformat(as_of)
    except (TypeError, ValueError):
        fail("rates.as_of must be a date such as 2026-12-14")
    result = {"as_of": as_of}
    for key in ("input", "output", "embedding"):
        try:
            value = Decimal(table[key]) if type(table[key]) is str else None
        except InvalidOperation:
            value = None
        if value is None or not value.is_finite() or value < 0:
            fail(f'rates.{key} must be a non-negative decimal string such as "0.10"')
        result[key] = table[key]
    return result


def mixed(profile):
    return profile["base_url"] != profile["embedding_base_url"]


def health(profile):
    """Fields /api/health reports for this profile, apart from the version."""
    return {
        "provider": "mixed" if mixed(profile) else profile["provider"],
        "chat_model": profile["chat_model"],
        "embedding_model": profile["embedding_model"],
    }


def environment(profile):
    return {
        "AI_PROVIDER": profile["provider"],
        "AI_BASE_URL": profile["base_url"],
        "AI_EMBEDDING_BASE_URL": profile["embedding_base_url"],
        "AI_CHAT_MODEL": profile["chat_model"],
        "AI_EMBEDDING_MODEL": profile["embedding_model"],
        "AI_REASONING_EFFORT": profile["reasoning_effort"],
        "AI_JSON_MODE": "true" if profile["json_mode"] else "false",
    }


def allowlist(profile):
    """CONNECT targets (host:port) the egress proxy may open."""
    targets = set()
    for url in (profile["base_url"], profile["embedding_base_url"]):
        parsed = urlsplit(url)
        host = f"[{parsed.hostname}]" if ":" in parsed.hostname else parsed.hostname
        targets.add(f"{host}:{parsed.port or 443}")
    return sorted(targets)


def hosts(profile):
    return sorted(
        {urlsplit(u).netloc for u in (profile["base_url"], profile["embedding_base_url"])}
    )


def record(profile):
    """Run-record fields describing the endpoint. Contains no credentials."""
    return {
        "profile_name": profile["name"],
        "endpoint": {
            "base_url": profile["base_url"],
            "embedding_base_url": profile["embedding_base_url"],
            "json_mode": profile["json_mode"],
        },
    }
