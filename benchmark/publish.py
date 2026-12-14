"""Local, aggregate-only exports. Never serialize a raw observation or model response."""

import json
import math
import re
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .corpus import generate
from .scoring import coverage, live_path, load_run, metrics
from .stack import APP, BASELINE

# Public dataset names are independent of local folder names and generation order.
DATASETS = {"pilot": "pilot", "extended": "extended", "household": "v1"}
START = "<!-- benchmark-results -->"
END = "<!-- /benchmark-results -->"
TOKEN_FIELDS = ("input_tokens", "output_tokens", "total_tokens")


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
            "raypage": BASELINE["version"],
            "image": APP,
            "provider": BASELINE["provider"],
            "chat_model": BASELINE["chat_model"],
            "embedding_model": BASELINE["embedding_model"],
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


def ratio(found, total):
    return f"{found}/{total} ({found / total:.1%})" if total else "—"


def table_row(result):
    system, summary, chat = result["system"], result["summary"], result["chat"]
    dataset = result["dataset"]
    found, total = summary["answerable_covered"], summary["answerable"]
    cost = chat["estimated_eur_excl_vat_uncached"]
    cost_label = (
        f"€{float(cost):.4f}"
        if cost is not None and chat["priced_turns"] == summary["turns"]
        else "—"
    )
    return (
        f"| [{dataset['version']}]({result_path(result).as_posix()}) | {system['raypage']} | "
        f"{system['provider']} | {system['chat_model']} | {system['embedding_model']} | "
        f"{system['reasoning_effort']} | {summary['turns']} | {ratio(found, total)} | {cost_label} |"
    )


def run_details(result):
    dataset, timing = result["dataset"], result["timing_seconds"]
    started = datetime.fromisoformat(result["started_utc"])
    overview = (
        f"{dataset['documents']} documents · {dataset['pages']} pages · "
        f"{result['summary']['responses']}/{dataset['questions']} responses"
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
        "| Question group | Questions | Coverage | False refusals | Correct refusals |",
        "|---|---:|---:|---:|---:|",
    ]
    labels = {
        "pilot": "Original questions",
        "variants": "Language variants",
        "dialogues": "Four-turn chats",
    }
    for group, stats in result["by_group"].items():
        lines.append(
            f"| {labels[group]} | {stats['turns']} | "
            f"{ratio(stats['answerable_covered'], stats['answerable'])} | "
            f"{stats['false_refusals']}/{stats['answerable']} | "
            f"{stats['correct_refusals']}/{stats['unknown']} |"
        )
    return "\n".join(lines)


def publish(path: Path):
    result = public_result(live_path(path))
    target = result_path(result)
    content = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if target.exists() and target.read_text(encoding="utf-8") != content:
        raise ValueError("A different result already exists for this run")
    readme = Path("README.md")
    before, start, rest = readme.read_text(encoding="utf-8").partition(START)
    _, end, after = rest.partition(END)
    if not start or not end:
        raise ValueError("README results section missing")
    results = {target: result}
    for existing in Path("results").glob("*/raypage-*/*.json"):
        if existing != target:
            record = json.loads(existing.read_bytes())
            if result_path(record) != existing:
                raise ValueError("Unexpected result filename")
            results[existing] = record
    table = "\n".join(
        [
            "| Dataset | Raypage | Provider | Chat | Embeddings | Reasoning | Questions | Coverage | Chat cost |",
            "|---|---|---|---|---|---|---:|---:|---:|",
            *(table_row(results[key]) for key in sorted(results)),
            "",
            run_details(
                max(results.values(), key=lambda r: datetime.fromisoformat(r["started_utc"]))
            ),
        ]
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        with target.open("x", encoding="utf-8") as file:
            file.write(content)
    readme.write_text(f"{before}{START}\n{table}\n{END}{after}", encoding="utf-8")
    return target
