"""Offline observations. Value matches and quote checks are not semantic judgments."""

import json
import re
import unicodedata
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from statistics import median

from .pricing import reported_chat_cost
from .stack import APP, BASELINE

REFUSAL = (
    "Dazu habe ich in den durchsuchten Dokumenten keine ausreichend belegte Antwort gefunden. "
    "Versuche eine genauere Frage oder lade die fehlenden Unterlagen hoch."
)
PEOPLE = {"Thomas", "Julia", "Leon", "Emma"}


def normalize(text):
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


MEASURE = re.compile(
    r"(?<![\d.,+-])([+-]?)(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{1,2}))?\s*(euro|eur|€|cent|ct|kwh|km)(?!\w)"
)
DATE = re.compile(r"(?<!\d)(\d\d?)\.(\d\d?)\.(\d{4})(?!\d)")


def measures(text):
    for sign, number, fraction, unit in MEASURE.findall(text):
        value = Decimal(sign + number.replace(".", "") + "." + (fraction or "0"))
        yield value, {"€": "eur", "euro": "eur", "ct": "cent"}.get(unit, unit)


def contains(answer, value):
    text = normalize(re.sub(r"\[\d+\]", " ", answer))
    text = re.sub(r",[-–](?=\s*(?:eur|€))", ",00", text)
    text = re.sub(r"(?:\beur[o]?|€)\s*([+-]?\d[\d.,]*\d)(?!\d)", r"\1 eur", text)
    target = normalize(value)
    if target == "5 mitgliedschaften":
        return bool(
            re.search(r"\b(?:5|fünf)\s+(?:aktive[nr]?\s+)?(?:vereins)?mitgliedschaften\b", text)
        )
    if MEASURE.fullmatch(target):
        return next(measures(target)) in set(measures(text))
    if DATE.fullmatch(target):
        day, month, year = map(int, target.split("."))
        return any((day, month, year) == tuple(map(int, m.groups())) for m in DATE.finditer(text))
    variants = {
        "mehr": ["höher", "gestiegen", "über", "mehr", "stieg", "erhöht"],
        "weniger": ["niedriger", "geringer", "gesunken", "unter", "weniger", "sank", "reduziert"],
    }
    return any(
        re.search(r"(?<!\w)" + re.escape(item) + r"(?!\w)", text)
        for item in variants.get(target, [target])
    )


def check_turn(row, ref, pages, sources=None):
    answer = row.get("answer", "")
    expected = ref["expected"]
    matched = {v for v in expected if contains(answer, v)}
    signed = {"weniger": "-", "mehr": "+"}
    for direction, sign in signed.items():
        if direction in expected and contains(answer, sign + expected[0]):
            matched.update((direction, expected[0]))
    extra_people = []
    if expected and set(expected) <= PEOPLE:
        extra_people = sorted(p for p in PEOPLE - set(expected) if contains(answer, p))
    required = {tuple(location) for location in ref["evidence"]}
    cited = set()
    problems = Counter()
    transcription_differences = 0
    for citation in row.get("citations", []):
        doc, page = citation["document"], citation["page"]
        blocks = pages.get(f"{doc}:{page}", [])
        parts = [normalize(part) for part in citation["quote"].split(" […] ")]
        if not blocks:
            problems["unmapped_page"] += 1
        elif f"[{citation['id']}]" not in answer:
            problems["missing_marker"] += 1
        elif not all(parts) or not all(part in normalize(" ".join(blocks)) for part in parts):
            problems["extraction_mismatch"] += 1
        else:
            cited.add((doc, page))
            if sources:
                src = sources[doc]
                original = normalize(src["pages"][page - 1])
                if not all(part in original for part in parts):
                    transcription_differences += 1
    refusal = normalize(answer) == normalize(REFUSAL) and not row.get("citations")
    return {
        "id": row["id"],
        "kind": ref["kind"],
        "error": row.get("error"),
        "expected": len(ref["expected"]),
        "matched": len(matched),
        "missing": [v for v in ref["expected"] if v not in matched],
        "refusal": refusal,
        "extra_people": extra_people,
        "invalid_quotes": sum(problems.values()),
        "quote_issues": dict(problems),
        "source_text_differences": transcription_differences,
        "all_pages": required <= cited if required else None,
        "missing_pages": [list(page) for page in sorted(required - cited)],
        "needs_review": not row.get("error") and not refusal,
    }


def score(root: Path, observations: Path):
    return metrics(*load_run(root, observations))


def live_path(path: Path):
    if path.is_dir():
        latest = max(path.glob("live-*.json"), default=None)
        if latest is None:
            raise SystemExit(f"No live run found in {path}")
        return latest
    if not path.is_file() or path.suffix != ".json":
        raise SystemExit(f"Expected a live JSON file or run directory, got {path}")
    return path


def load_run(root: Path, observations: Path):
    manifest = (root / "manifest.json").read_bytes()
    labels = (root / "references.json").read_bytes()
    run = json.loads(observations.read_bytes())
    spec = json.loads(manifest)
    if run["mode"] != "live":
        raise ValueError("Protocol fixtures do not measure quality")
    if run["profile"] != BASELINE or run["image"] != APP or run["reasoning_effort"] != "low":
        raise ValueError("Unexpected baseline configuration")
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


def coverage(details):
    answerable = [d for d in details if d["kind"] in {"single", "multi"}]
    return {
        "turns": len(details),
        "answerable": len(answerable),
        "answerable_covered": sum(
            not d["error"] and not d["missing"] and d["all_pages"] is True for d in answerable
        ),
        "false_refusals": sum(d["refusal"] for d in answerable),
        "manual_only": sum(d["kind"] == "manual" for d in details),
        "unknown": sum(d["kind"] == "unknown" for d in details),
        "correct_refusals": sum(d["refusal"] and d["kind"] == "unknown" for d in details),
    }


def metrics(run, refs, turns):
    rows = run["observations"]
    details = [check_turn(r, refs["cases"][r["id"]], run["pages"], refs["documents"]) for r in rows]
    groups = {}
    for turn, detail in zip(turns, details, strict=True):
        ref = refs["cases"][turn["id"]]
        if "dialogue" in turn:
            group = "dialogues"
            detail["dialogue"] = turn["dialogue"]
        elif "variant_of" in ref:
            group = "variants"
            detail["variant_of"] = ref["variant_of"]
        else:
            group = "pilot"
        groups.setdefault(group, []).append(detail)
    usage = Counter()
    for r in rows:
        usage.update({k: v for k, v in (r.get("usage") or {}).items() if v is not None})
    latency = sorted(r["seconds"] for r in rows if not r.get("error"))
    skipped = sum(d["error"] == "previous_turn_failed" for d in details)
    extraction = {}
    for doc, source in refs["documents"].items():
        group = "scan" if source["scan"] else "text"
        counts = extraction.setdefault(group, {"found": 0, "total": 0})
        for page, body in enumerate(source["pages"], 1):
            text = normalize(body)
            fields = [match[0] for pattern in (MEASURE, DATE) for match in pattern.finditer(text)]
            blocks = run["pages"].get(f"{doc}:{page}", [])
            counts["total"] += len(fields)
            counts["found"] += sum(contains(" ".join(blocks), v) for v in fields)
    return {
        **coverage(details),
        "groups": {name: coverage(items) for name, items in groups.items()},
        "turns_with_warnings": sum(bool(r.get("warnings")) for r in rows),
        "errors": sum(bool(d["error"]) for d in details) - skipped,
        "skipped": skipped,
        "extra_people_turns": [d["id"] for d in details if d["extra_people"]],
        "value_hits": sum(d["matched"] for d in details),
        "values": sum(d["expected"] for d in details),
        "full_page_coverage": sum(d["all_pages"] is True for d in details),
        "with_required_pages": sum(d["all_pages"] is not None for d in details),
        "invalid_quotes": sum(d["invalid_quotes"] for d in details),
        "manual_review": [d["id"] for d in details if d["needs_review"]],
        "extraction": extraction,
        "chat_usage": dict(usage),
        "reported_chat_cost": reported_chat_cost(rows, run.get("pricing")),
        "missing_usage": sum(r.get("usage") is None for r in rows),
        "successful_turns": len(latency),
        "median_seconds": median(latency) if latency else None,
        "p95_seconds": latency[(95 * len(latency) - 1) // 100] if latency else None,
        "import_seconds": sum(item["seconds"] for item in run["imports"]),
        "details": details,
    }
