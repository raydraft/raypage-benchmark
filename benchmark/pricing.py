"""Indicative usage costs in EUR before VAT, caching and invoice rounding."""

from decimal import Decimal


def cost(rates, *, incoming, outgoing, embeddings=0):
    total = (
        incoming * Decimal(rates["input"])
        + outgoing * Decimal(rates["output"])
        + embeddings * Decimal(rates["embedding"])
    )
    return f"{total / 1_000_000:.6f}"


def estimate(spec, references, rates, repeats=1):
    """Documents are embedded once; questions are embedded and answered once per pass."""
    turns = spec["turns"]
    characters = sum(len(page) for doc in references["documents"].values() for page in doc["pages"])
    characters += repeats * sum(len(turn["question"]) for turn in turns)
    tokens = {
        "incoming": 8000 * len(turns) * repeats,
        "outgoing": 400 * len(turns) * repeats,
        "embeddings": (characters + 2) // 3,
    }
    return {
        "rates_eur_per_million": rates,
        "estimated_tokens": tokens,
        "estimate_eur": cost(rates, **tokens),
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
