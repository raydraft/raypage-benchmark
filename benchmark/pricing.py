"""Indicative Hetzner usage costs in EUR before VAT, caching and invoice rounding."""

from decimal import Decimal

# https://www.hetzner.com/ai/inference-api/ — GLM 5.3 Flash and BGE M3
RATES = {"as_of": "2026-12-14", "input": "0.10", "output": "0.40", "embedding": "0.01"}


def cost(rates, *, incoming, outgoing, embeddings=0):
    total = (
        incoming * Decimal(rates["input"])
        + outgoing * Decimal(rates["output"])
        + embeddings * Decimal(rates["embedding"])
    )
    return f"{total / 1_000_000:.6f}"


def estimate(spec, references):
    turns = spec["turns"]
    characters = sum(len(page) for doc in references["documents"].values() for page in doc["pages"])
    characters += sum(len(turn["question"]) for turn in turns)
    tokens = {
        "incoming": 8000 * len(turns),
        "outgoing": 400 * len(turns),
        "embeddings": (characters + 2) // 3,
    }
    return {
        "rates_eur_per_million": RATES,
        "estimated_tokens": tokens,
        "estimate_eur": cost(RATES, **tokens),
    }


def reported_chat_cost(rows, pricing):
    if not pricing:
        return None
    usage = [
        row["usage"]
        for row in rows
        if row.get("usage")
        and all(row["usage"].get(field) is not None for field in ("input_tokens", "output_tokens"))
    ]
    if not usage:
        return None
    value = cost(
        pricing["rates_eur_per_million"],
        incoming=sum(u["input_tokens"] for u in usage),
        outgoing=sum(u["output_tokens"] for u in usage),
    )
    return {"uncached_eur_excl_vat": value, "turns_with_usage": len(usage)}
