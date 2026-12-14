"""Local, aggregate-only exports. Never serialize a raw observation or model response."""

import json
import math
import re
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .corpus import generate
from .report_v2 import ratio
from .rescore import compare, store
from .scoring import coverage, live_path, load_run, metrics

# Public dataset names are independent of local folder names and generation order.
DATASETS = {"pilot": "pilot", "extended": "extended", "household": "v1"}
START = "<!-- benchmark-results -->"
END = "<!-- /benchmark-results -->"
TOKEN_FIELDS = ("input_tokens", "output_tokens", "total_tokens")
SCHEMA = 3  # of the scoring-2 aggregate
LABELS = {
    "pilot": "Original questions",
    "variants": "Language variants",
    "dialogues": "Four-turn chats",
}
COLUMNS = (
    *("Dataset", "Raypage", "Provider", "Chat", "Embeddings", "Reasoning", "Questions"),
    *("Coverage", "Coverage scoring 1", "Content success", "False refusals", "Errors", "Chat cost"),
)
GROUP_COLUMNS = (
    *("Question group", "Questions", "Coverage", "Content success"),
    *("False refusals", "Correct refusals"),
)


def verify_dataset(spec, run):
    suite = spec.get("suite", "pilot")
    if suite not in DATASETS or type(spec["seed"]) is not int:
        raise ValueError("Invalid dataset configuration")
    if [r["id"] for r in run["imports"]] != [d["id"] for d in spec["documents"]]:
        raise ValueError("Incomplete document imports")
    pages = {f"{d['id']}:{i}" for d in spec["documents"] for i in range(1, d["pages"] + 1)}
    if set(run["pages"]) != pages:
        raise ValueError("Incomplete page data")
    # Verify the full synthetic dataset, including the hashes of its PDFs and labels.
    with TemporaryDirectory() as work:
        root = Path(work) / "dataset"
        generate(root, spec["seed"], suite=suite)
        if sha256((root / "manifest.json").read_bytes()).hexdigest() != run["manifest_sha256"]:
            raise ValueError("Dataset does not match the canonical generator")
    return {
        "version": DATASETS[suite],
        "suite": suite,
        "seed": spec["seed"],
        "manifest_sha256": run["manifest_sha256"],
        "documents": len(spec["documents"]),
        "pages": len(pages),
        "questions": len(spec["turns"]),
    }


def breakdown(details):
    return {
        **coverage(details),
        "values_found": sum(d["matched"] for d in details),
        "values_expected": sum(d["expected"] for d in details),
        "all_pages_cited": sum(d["all_pages"] is True for d in details),
        "questions_with_required_pages": sum(d["all_pages"] is not None for d in details),
        "invalid_quotes": sum(d["invalid_quotes"] for d in details),
    }


def public_result(path):
    run, refs, turns = load_run(path.parent, path)
    started = datetime.fromisoformat(run["started"])
    if started.tzinfo is None:
        raise ValueError("Missing UTC offset")
    for item in run["imports"] + run["observations"]:
        elapsed = item["seconds"]
        if type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed < 0:
            raise ValueError("Invalid duration")
    for row in run["observations"]:
        usage = row.get("usage")
        if usage is not None:
            row["usage"] = {k: usage[k] for k in TOKEN_FIELDS if usage.get(k) is not None}
            if any(type(n) is not int or n < 0 for n in row["usage"].values()):
                raise ValueError("Invalid token count")
    dataset = verify_dataset(json.loads((path.parent / "manifest.json").read_bytes()), run)
    result = metrics(run, refs, turns)
    details = result["details"]
    cost = result["reported_chat_cost"]
    return {
        "schema_version": 1,
        "scoring_version": 1,
        "started_utc": started.astimezone(UTC).isoformat(),
        "dataset": dataset,
        "system": {
            "raypage": run["profile"]["version"],
            "image": run["image"],
            "provider": run["profile"]["provider"],
            "chat_model": run["profile"]["chat_model"],
            "embedding_model": run["profile"]["embedding_model"],
            "reasoning_effort": run["reasoning_effort"],
        },
        "summary": {
            **breakdown(details),
            "responses": result["successful_turns"],
            "errors": result["errors"],
            "skipped": result["skipped"],
            "turns_with_warnings": result["turns_with_warnings"],
        },
        "by_group": result["groups"],
        "by_kind": {
            kind: breakdown([d for d in details if d["kind"] == kind])
            for kind in sorted({d["kind"] for d in details})
        },
        "extraction": result["extraction"],
        "timing_seconds": {
            name: round(result[key], 3) if result[key] is not None else None
            for name, key in (
                ("import", "import_seconds"),
                ("chat_median", "median_seconds"),
                ("chat_p95", "p95_seconds"),
            )
        },
        "chat": {
            **{k: result["chat_usage"].get(k) for k in TOKEN_FIELDS},
            "priced_turns": cost["turns_with_usage"] if cost else 0,
            "estimated_eur_excl_vat_uncached": cost["uncached_eur_excl_vat"] if cost else None,
        },
    }


def result_path(result):
    system = result["system"]
    model = system["chat_model"].split("/")[-1].lower()
    stamp = datetime.fromisoformat(result["started_utc"]).strftime("%Y%m%dT%H%M%S%fZ")
    name = f"{system['provider']}-{model}-{system['reasoning_effort']}-{stamp}.json"
    path = Path("results") / result["dataset"]["version"] / f"raypage-{system['raypage']}" / name
    if not re.fullmatch(r"results/[\w-]+/raypage-[\w.-]+/[\w.-]+\.json", path.as_posix()):
        raise ValueError("Invalid public result path")
    return path


def comparison_path(result):
    target = result_path(result)
    return target.parent / "scoring-2" / target.name


def serialize(data, **options):
    return json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False, **options) + "\n"


def aggregate(path, original):
    """Scoring-2 counts and rates beside the scoring-1 context, never answers or turn ids."""
    result, *_ = compare(path)
    summary = original["summary"]
    data = {
        "schema_version": SCHEMA,
        **{key: original[key] for key in ("started_utc", "dataset", "system")},
        "summary": {key: summary[key] for key in ("turns", "responses")},
        **{key: original[key] for key in ("timing_seconds", "chat")},
        **{
            key: result[key]
            for key in (
                "scoring_version",
                "reference_version",
                "overlay_sha256",
                "run_sha256",
                "rules_sha256",
                "references_sha256",
                "adjudications_sha256",
                "metrics",
                "by_group",
                "outcomes",
                "v1",
            )
        },
        "adjudications": {
            "applied": result["adjudications"]["applied"],
            "overrides": len(result["adjudications"]["overrides"]),
        },
        "coverage_changes": {k: len(v) for k, v in result["coverage_changes"].items()},
        "dialogues": {k: v for k, v in result["dialogues"].items() if k != "chats"},
    }
    for key in ("pairs_v1", "pairs"):
        paired = result[key]
        data[key] = {k: v for k, v in paired.items() if k != "weights"}
        data[key]["originals"] = len(paired["weights"])
    return data


def published(skip=()):
    """Every published run by scoring-1 path: [scoring-1 result, scoring-2 aggregate or None]."""
    runs = {}
    for pattern, locate, slot in (
        ("*/raypage-*/*.json", result_path, 0),
        ("*/raypage-*/scoring-2/*.json", comparison_path, 1),
    ):
        for existing in Path("results").glob(pattern):
            if existing in skip:
                continue
            record = json.loads(existing.read_bytes())
            if locate(record) != existing:
                raise ValueError(f"Unexpected result filename {existing}")
            if slot and record["schema_version"] < SCHEMA:
                raise ValueError(f"Outdated {existing}. Publish its run again with --replace.")
            runs.setdefault(result_path(record), [None, None])[slot] = record
    return runs


def row(cells):
    return "| " + " | ".join(map(str, cells)) + " |"


def heading(columns, text):
    """Header and alignment rows: the first `text` columns left, the rest right."""
    return [row(columns), "|" + "|".join(["---"] * text + ["---:"] * (len(columns) - text)) + "|"]


def share(m):
    """Scoring-2 rate with the percentage of its lower bound."""
    return f"{ratio(m)} ({m['numerator'] / m['denominator']:.1%})" if m["denominator"] else "—"


def success(m):
    return share(m) + (f" · {m['unassessed']} open" if m["unassessed"] else "")


def table_row(first, second):
    base = second or first
    system, chat, turns = base["system"], base["chat"], base["summary"]["turns"]
    old = first["summary"] if first else second["v1"]
    link = comparison_path(base) if second else result_path(base)
    cost = chat["estimated_eur_excl_vat_uncached"]
    priced = cost is not None and chat["priced_turns"] == turns
    m = second["metrics"] if second else None
    cells = [
        f"[{base['dataset']['version']}]({link.as_posix()})",
        system["raypage"],
        system["provider"],
        system["chat_model"],
        system["embedding_model"],
        system["reasoning_effort"],
        turns,
        share(m["coverage"]) if m else "—",
        share({"numerator": old["answerable_covered"], "denominator": old["answerable"]}),
        success(m["success"]) if m else "—",
        ratio(m["false_refusals"]) if m else "—",
        ratio(m["errors"]) if m else "—",
        f"€{float(cost):.4f}" if priced else "—",
    ]
    return row(cells)


def run_details(first, second):
    base = second or first
    dataset, timing = base["dataset"], base["timing_seconds"]
    started = datetime.fromisoformat(base["started_utc"])
    overview = (
        f"{dataset['documents']} documents · {dataset['pages']} pages · "
        f"{base['summary']['responses']}/{dataset['questions']} responses"
    )
    if timing["chat_median"] is not None:
        overview += (
            f" · Chat latency {timing['chat_median']:.2f} s median, {timing['chat_p95']:.2f} s p95"
        )
    lines = [
        f"### Latest run · {dataset['version']} · {started:%Y-%m-%d %H:%M} UTC",
        "",
        overview,
        "",
        *heading(GROUP_COLUMNS, 1),
    ]
    for group, label in LABELS.items():  # stored aggregates sort their keys
        if group not in base["by_group"]:
            continue
        stats = base["by_group"][group]
        if second:
            cells = [stats["errors"]["denominator"], share(stats["coverage"])]
            cells += [success(stats["success"]), ratio(stats["false_refusals"])]
            cells.append(ratio(stats["correct_refusals"]))
        else:
            cells = [stats["turns"], *["—"] * 4]
        lines.append(row([label, *cells]))
    return "\n".join(lines)


def results_table(runs):
    rows = [table_row(*runs[key]) for key in sorted(runs)]
    latest = max(runs.values(), key=lambda r: datetime.fromisoformat((r[1] or r[0])["started_utc"]))
    return "\n".join(
        [
            *heading(COLUMNS, 6),
            *rows,
            "",
            run_details(*latest),
        ]
    )


def publish(path: Path, replace=False):
    """Write the frozen scoring-1 result, the scoring-2 aggregate and the README table."""
    path = live_path(path)
    result = public_result(path)  # includes the canonical regeneration gate
    target = result_path(result)
    content = serialize(result)
    if target.exists() and target.read_text(encoding="utf-8") != content:
        raise ValueError(f"A different scoring-1 result exists at {target}. It is never replaced.")
    second = comparison_path(result)
    summary = aggregate(path, result)
    readme = Path("README.md")
    before, start, rest = readme.read_text(encoding="utf-8").partition(START)
    _, end, after = rest.partition(END)
    if not start or not end:
        raise ValueError("README results section missing")
    runs = published(skip={target, second})
    runs[target] = [result, summary]
    table = results_table(runs)
    store({second: serialize(summary, sort_keys=True)}, replace)
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("x", encoding="utf-8") as file:
            file.write(content)
    readme.write_text(f"{before}{START}\n{table}\n{END}{after}", encoding="utf-8")
    return target, second
