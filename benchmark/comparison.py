"""Repeat statistics and paired comparisons of live runs. Aggregate output only, no answers."""

import json
from math import comb
from pathlib import Path
from random import Random
from statistics import fmean, quantiles, stdev

from .profile import HETZNER_URL
from .report_v2 import run_date
from .rescore import compare

SEED = 20261214
RESAMPLES = 10_000
METRICS = {"coverage": "Strict coverage", "success": "Content success"}
DATE_NOTICE = (
    "Notice: the compared runs fall on different dates. Raypage puts the current date into "
    "its prompt and adds last year to searches for 'letztes Jahr' or 'Vorjahr', so answers "
    "can differ by date alone."
)


def live_files(arguments):
    found = {}
    for path in arguments:
        items = sorted(path.glob("live-*.json")) if path.is_dir() else [path]
        if not items:
            raise ValueError(f"No live run found in {path}")
        for item in items:
            if not item.is_file() or item.suffix != ".json":
                raise ValueError(f"Expected a live JSON file or directory, got {item}")
            found.setdefault(item.resolve(), item)
    return list(found.values())


def configuration(run):
    """Fields that define a configuration. Runs before profiles used one endpoint and JSON mode."""
    legacy = {"base_url": HETZNER_URL, "embedding_base_url": HETZNER_URL, "json_mode": True}
    return {
        "manifest_sha256": run["manifest_sha256"],
        "profile": run["profile"],
        "image": run["image"],
        "reasoning_effort": run["reasoning_effort"],
        **run.get("endpoint", legacy),
    }


def cluster(detail):
    """Dialogue turns and language variants are not independent of their siblings."""
    if detail.get("dialogue"):
        return f"dialogue:{detail['dialogue']}"
    return f"question:{detail.get('variant_of') or detail['id']}"


def outcomes(details):
    """Per-turn pass/fail for each metric. A technical error always counts as a failure."""
    result = {metric: {} for metric in METRICS}
    for d in details:
        error = bool(d["error"])
        if d["covered"] is not None:
            result["coverage"][d["id"]] = d["covered"] is True and not error
        if d["success"] is not None or (error and d["kind"] != "manual"):
            result["success"][d["id"]] = d["success"] is True and not error
    return result


def interval(values, clusters):
    """Percentile 95 % interval of the mean from a cluster bootstrap with a fixed seed."""
    groups = {}
    for key, value in values.items():
        groups.setdefault(clusters[key], []).append(value)
    sums = [(sum(items), len(items)) for items in groups.values()]
    if not sums:
        return None
    rng = Random(SEED)
    estimates = []
    for _ in range(RESAMPLES):
        sample = rng.choices(sums, k=len(sums))
        estimates.append(sum(s for s, _ in sample) / sum(n for _, n in sample))
    cuts = quantiles(estimates, n=40, method="inclusive")
    return [round(cuts[0], 4), round(cuts[-1], 4)]


def summarize(runs, metric, clusters):
    per_run = [values[metric] for values in runs]
    rates = [fmean(map(float, v.values())) for v in per_run if v]
    observed = {}
    for values in per_run:
        for key, value in values.items():
            observed.setdefault(key, []).append(value)
    scores = {key: fmean(map(float, items)) for key, items in observed.items()}
    return {
        "runs": [
            {"passed": sum(v.values()), "total": len(v), "rate": round(fmean(v.values()), 4)}
            if v
            else {"passed": 0, "total": 0, "rate": None}
            for v in per_run
        ],
        "mean": round(fmean(rates), 4) if rates else None,
        "min": round(min(rates), 4) if rates else None,
        "max": round(max(rates), 4) if rates else None,
        "sd": round(stdev(rates), 4) if len(rates) > 1 else None,
        "questions": len(scores),
        "clusters": len({clusters[key] for key in scores}),
        "estimate": round(fmean(scores.values()), 4) if scores else None,
        "ci95": interval(scores, clusters),
        "unstable": sorted(key for key, items in observed.items() if len(set(items)) > 1),
        "scores": scores,
    }


def mcnemar(b, c):
    """Exact two-sided McNemar test: binomial test on the discordant pairs."""
    n = b + c
    if not n:
        return 1.0
    tail = sum(comb(n, i) for i in range(min(b, c) + 1)) / 2**n
    return min(1.0, 2 * tail)


def paired(a, b, clusters, single):
    common = [key for key in a["scores"] if key in b["scores"]]
    differences = {key: a["scores"][key] - b["scores"][key] for key in common}
    higher_a = sum(d > 0 for d in differences.values())
    higher_b = sum(d < 0 for d in differences.values())
    ci = interval(differences, clusters)
    verdict = (
        "not distinguishable at 95 %"
        if ci is None or ci[0] <= 0 <= ci[1]
        else "A better"
        if ci[0] > 0
        else "B better"
    )
    return {
        "questions": len(common),
        "difference": round(fmean(differences.values()), 4) if common else None,
        "ci95": ci,
        "only_a": higher_a,
        "only_b": higher_b,
        "mcnemar_p": round(mcnemar(higher_a, higher_b), 4) if single else None,
        "verdict": verdict,
    }


def analyze(paths):
    files = live_files(paths)
    records = [json.loads(path.read_bytes()) for path in files]
    datasets = {record.get("manifest_sha256") for record in records}
    if len(datasets) != 1:
        raise ValueError("Runs use different datasets (manifest_sha256); compare like with like")
    groups = {}
    clusters = {}
    for path in files:
        scored, run, *_ = compare(path)
        details = scored["details"]
        clusters.update({d["id"]: cluster(d) for d in details})
        config = configuration(run)
        group = groups.setdefault(
            json.dumps(config, sort_keys=True), {**config, "files": [], "dates": [], "runs": []}
        )
        group["files"].append(str(path))
        group["dates"].append(run_date(run))
        group["runs"].append(outcomes(details))
        group.setdefault("profile_name", run.get("profile_name"))
    if len(groups) > 26:
        raise ValueError("Too many configurations")
    configurations = []
    for label, group in zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", groups.values(), strict=False):
        runs = group.pop("runs")
        known = sorted(filter(None, group.pop("dates")))
        group["run_dates"] = {"first": known[0], "last": known[-1]} if known else None
        metrics = {metric: summarize(runs, metric, clusters) for metric in METRICS}
        configurations.append({"label": label, **group, "metrics": metrics})
    days = {d for c in configurations if c["run_dates"] for d in c["run_dates"].values()}
    result = {
        "manifest_sha256": datasets.pop(),
        "bootstrap": {"resamples": RESAMPLES, "seed": SEED, "unit": "question cluster"},
        "configurations": configurations,
        # Raypage dates its prompt and adds last year to searches for "letztes Jahr" or "Vorjahr".
        "different_dates": len(configurations) > 1 and len(days) > 1,
    }
    if len(configurations) == 2:
        a, b = configurations
        single = len(a["files"]) == len(b["files"]) == 1
        result["comparison"] = {
            metric: paired(a["metrics"][metric], b["metrics"][metric], clusters, single)
            for metric in METRICS
        }
    for config in configurations:
        for summary in config["metrics"].values():
            del summary["scores"]
    return result


def percent(value):
    return "—" if value is None else f"{100 * value:.1f} %"


def dates(span):
    if not span:
        return "unknown"
    return span["first"] if span["first"] == span["last"] else f"{span['first']} to {span['last']}"


def text(result):
    count = len(result["configurations"])
    lines = [
        f"Dataset {result['manifest_sha256'][:12]} · {count} configuration(s) · "
        + f"95 % cluster bootstrap, {RESAMPLES:,} resamples, seed {SEED}"
    ]
    for config in result["configurations"]:
        profile = config["profile"]
        effort = config["reasoning_effort"] or "not sent"
        lines += [
            "",
            (
                f"{config['label']}  {config['profile_name'] or 'unnamed profile'} · "
                f"{profile['provider']} · {profile['chat_model']} · {profile['embedding_model']} · "
                f"Raypage {profile['version']} · reasoning {effort} · "
                f"JSON mode {'on' if config['json_mode'] else 'off'}"
            ),
            f"   image {config['image']}",
            f"   runs  {', '.join(Path(f).name for f in config['files'])}",
            f"   dates {dates(config['run_dates'])}",
        ]
        for metric, name in METRICS.items():
            s = config["metrics"][metric]
            ci = s["ci95"] and f"[{percent(s['ci95'][0])}, {percent(s['ci95'][1])}]"
            lines.append(
                f"   {name:<16} {percent(s['estimate'])} {ci or ''} over {s['questions']} "
                f"questions in {s['clusters']} clusters"
            )
            if len(s["runs"]) > 1:
                lines.append(
                    f"   {'':<16} runs {' '.join(percent(r['rate']) for r in s['runs'])} · "
                    f"mean {percent(s['mean'])} · min {percent(s['min'])} · "
                    f"max {percent(s['max'])} · sd {percent(s['sd'])}"
                )
                unstable = ", ".join(s["unstable"]) or "none"
                lines.append(f"   {'':<16} unstable ({len(s['unstable'])}): {unstable}")
    if result["different_dates"]:
        lines += ["", DATE_NOTICE]
    if "comparison" not in result:
        return "\n".join(lines)
    lines += ["", "A − B on the same questions"]
    for metric, name in METRICS.items():
        c = result["comparison"][metric]
        ci = c["ci95"] and f"[{100 * c['ci95'][0]:+.1f}, {100 * c['ci95'][1]:+.1f}]"
        test = "" if c["mcnemar_p"] is None else f" · exact McNemar p = {c['mcnemar_p']:.4f}"
        difference = "—" if c["difference"] is None else f"{100 * c['difference']:+.1f}"
        lines.append(
            f"   {name:<16} {difference} points {ci or ''} over {c['questions']} questions · "
            f"A higher on {c['only_a']}, B higher on {c['only_b']}{test}"
        )
    lines += ["", "Verdict"]
    lines += [f"   {name}: {result['comparison'][m]['verdict']}" for m, name in METRICS.items()]
    return "\n".join(lines)


def compare_runs(paths, *, as_json=False):
    result = analyze(paths)
    if as_json:
        return json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
    return text(result)
