"""Attribute failed turns to retrieval, the model or Raypage's validator. Ids and counts only."""

import json
import re
from collections import Counter
from pathlib import Path

from . import traces
from .analysis import ANSWERABLE, SUCCESS
from .judgments import judge
from .rescore import compare
from .rubric import resolve
from .runs import live_path
from .scoring import REFUSAL, normalize

VALIDATOR = {"numbers", "sources", "both"}  # warning categories of discarded paragraphs
COARSE = (
    "technical_error",
    "refusal_validator",
    "refusal_unexplained",
    "shortened_by_validator",
    "answered",
)
PRECISE = (
    "technical_error",
    "no_model_call",
    "retrieval_miss",
    "model_insufficient",
    "validator_removed_correct",
    "validator_removed_other",
    "model_answer",
)
SPLIT = (
    "technical_error",
    "refusal_validator",
    "refusal_unexplained",
    "shortened_by_validator",
    "missing_value",
    "missing_page",
    "rejected_on_review",
)
LABELS = {
    "technical_error": "Technical error",
    "refusal_validator": "Refusal after the validator discarded every paragraph",
    "refusal_unexplained": "Refusal without a warning",
    "shortened_by_validator": "Answer shortened by the validator",
    "answered": "Answer not confirmed",
    "no_model_call": "No model call",
    "retrieval_miss": "Evidence not retrieved",
    "model_insufficient": "Model reported insufficient evidence",
    "validator_removed_correct": "Validator removed a correct answer",
    "validator_removed_other": "Validator removed paragraphs",
    "model_answer": "Model answer not confirmed",
}
GROUPS = {
    "original": lambda d: "dialogue" not in d and "variant_of" not in d,
    "variants": lambda d: "variant_of" in d,
    "dialogues": lambda d: "dialogue" in d,
}


def coarse(d):
    """Cause from the output alone. Refusals without a warning cannot be told apart."""
    if d["error"]:
        return "technical_error"
    validated = d["warning"]["category"] in VALIDATOR
    if d["refusal"]:
        return "refusal_validator" if validated else "refusal_unexplained"
    return "shortened_by_validator" if validated else "answered"


def uncovered(d):
    """Why a single or multi turn lacks strict coverage, from the output alone."""
    cause = coarse(d)
    if cause != "answered":
        return cause
    if d["missing"]:
        return "missing_value"
    # A human verdict can reject an answer whose values and pages were all found.
    return "missing_page" if d["all_pages"] is not True else "rejected_on_review"


def model_output(call):
    """(insufficient, paragraphs) as Raypage parses the chat response, or (None, None)."""
    try:
        raw = call["response"]["choices"][0]["message"]["content"]
        payload = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip()))
    except (KeyError, IndexError, TypeError, AttributeError, ValueError):
        return None, None
    paragraphs = payload.get("paragraphs", []) if isinstance(payload, dict) else None
    if not isinstance(paragraphs, list):
        return None, None
    return payload.get("insufficient") is True, paragraphs


def kept(answer):
    """Paragraphs of the final answer, counted as benchmark/validation.py does."""
    return 0 if normalize(answer) == normalize(REFUSAL) else len(answer.split("\n\n"))


def facts(d, turn, answer, ref):
    """Independent per-turn facts from the trace."""
    chat, search = turn["chat"], turn["embedding"]
    excerpts = []
    if chat:
        excerpts = (traces.chat_input(chat) or {}).get("source_excerpts", [])
    pairs = {(e.get("document"), e.get("page")) for e in excerpts if isinstance(e, dict)}
    missing = [[p for p in option if tuple(p) not in pairs] for option in d["options"]]
    insufficient, paragraphs = model_output(chat) if chat else (None, None)
    raw = None
    if paragraphs is not None:
        texts = [
            p["text"] for p in paragraphs if isinstance(p, dict) and type(p.get("text")) is str
        ]
        # Without the validator Raypage would have returned these texts, or its refusal.
        raw = REFUSAL if insufficient or not texts else "\n\n".join(texts)
    return {
        "model_call": chat is not None,
        "query": search["embedding"].get("input") if search else None,
        "excerpts": len(excerpts),
        "retrieved": ([] in missing) if chat and d["requires_evidence"] else None,
        "missing_pages": min(missing, key=len) if d["requires_evidence"] else [],
        "insufficient": insufficient,
        "produced": None if paragraphs is None else len(paragraphs),
        "kept": None if d["error"] or not chat else kept(answer),
        "raw_outcome": None if raw is None else judge(raw, ref)["outcome"],
    }


def precise(d, f):
    """First matching cause of a failed turn with a trace."""
    if d["error"]:
        return "technical_error"
    if not f["model_call"]:
        return "no_model_call"
    if f["retrieved"] is False:
        return "retrieval_miss"
    if f["insufficient"]:
        return "model_insufficient"
    if f["produced"] is not None and f["kept"] < f["produced"]:
        # Only a dropped paragraph can be the validator's doing.
        correct = f["raw_outcome"] in SUCCESS
        return "validator_removed_correct" if correct else "validator_removed_other"
    return "model_answer"


def counts(details, causes, names):
    result = {"all": tally(details, causes, names)}
    for group, member in GROUPS.items():
        result[group] = tally([d for d in details if member(d)], causes, names)
    return result


def tally(details, causes, names):
    found = Counter(causes[d["id"]] for d in details if d["id"] in causes)
    return {name: found[name] for name in names}


def analyze(path: Path):
    path = live_path(path)
    result, run, refs, _ = compare(path)
    return examine(path, result, run, refs)


def examine(path, result, run, refs):
    """Causes for one scored run, from its verified trace when it recorded one."""
    details = result["details"]
    failed = [d for d in details if d["success"] is not True]
    answerable = [d for d in details if d["kind"] in ANSWERABLE and not d["covered"]]
    trace, notice = traces.load(path, run)
    report = {
        "run": path.name,
        "mode": "output",
        "notice": notice,
        "turns": len(details),
        "failures": len(failed),
        "open": sum(d["success"] is None for d in failed),
        "coverage_split": tally(answerable, {d["id"]: uncovered(d) for d in answerable}, SPLIT),
    }
    if trace is None:
        causes = {d["id"]: coarse(d) for d in failed}
        report["causes"] = counts(details, causes, COARSE)
        report["details"] = [{"id": d["id"], "cause": c} for d in failed if (c := causes[d["id"]])]
        return report
    spec = json.loads((path.parent / "manifest.json").read_bytes())
    rules = resolve(spec, refs)
    observed = {
        d["id"]: facts(d, turn, row.get("answer", ""), rules[d["id"]])
        for d, turn, row in zip(details, trace["turns"], run["observations"], strict=True)
    }
    causes = {d["id"]: precise(d, observed[d["id"]]) for d in failed}
    needed = [d for d in details if d["requires_evidence"]]
    called = [f for f in observed.values() if f["produced"] is not None and f["kept"] is not None]
    report.update(
        mode="trace",
        causes=counts(details, causes, PRECISE),
        retrieval={
            "retrieved": sum(observed[d["id"]]["retrieved"] is True for d in needed),
            "requires_evidence": len(needed),
            "without_model_call": sum(not observed[d["id"]]["model_call"] for d in needed),
        },
        paragraphs={
            "produced": sum(f["produced"] for f in called),
            "kept": sum(f["kept"] for f in called),
        },
        validator_removed_correct=sum(c == "validator_removed_correct" for c in causes.values()),
        unmapped_calls=len(trace["unmapped"]),
        details=[{"id": d["id"], "cause": causes[d["id"]], **observed[d["id"]]} for d in failed],
    )
    return report


def render(report):
    lines = [
        (
            f"Diagnosis of {report['run']} · {report['failures']} of {report['turns']} turns are "
            f"not a content success, {report['open']} of them open for review"
        )
    ]
    if report["notice"]:
        lines.append(f"Notice: {report['notice']}. Causes come from the output alone.")
    groups = report["causes"]
    lines.append(f"{'Cause':<27}{'All':>5}" + "".join(f"{g.title():>11}" for g in GROUPS))
    for name, count in groups["all"].items():
        lines.append(f"{name:<27}{count:>5}" + "".join(f"{groups[g][name]:>11}" for g in GROUPS))
    split = ", ".join(f"{k} {v}" for k, v in report["coverage_split"].items() if v)
    lines.append(f"Single/multi turns not covered, from the output: {split or 'none'}")
    if report["mode"] == "trace":
        r, p = report["retrieval"], report["paragraphs"]
        lines += [
            (
                f"Retrieval recall {r['retrieved']}/{r['requires_evidence']} turns requiring"
                f" evidence ({r['without_model_call']} without a model call)"
            ),
            f"Paragraphs produced {p['produced']}, kept {p['kept']}",
            f"Validator removed a correct answer in {report['validator_removed_correct']} turns",
        ]
        if report["unmapped_calls"]:
            lines.append(f"Notice: {report['unmapped_calls']} recorded calls fit no turn")
    lines.append("")
    for d in report["details"]:
        line = f"{d['id']:<10}{d['cause']}"
        if report["mode"] == "trace":
            missing = " ".join(f"{doc}:{page}" for doc, page in d["missing_pages"])
            line += f"  paragraphs {d['produced']}->{d['kept']}  raw {d['raw_outcome']}" + (
                f"  missing {missing}" if missing and d["model_call"] else ""
            )
        lines.append(line)
    return "\n".join(lines)


def diagnose(path: Path, as_json=False):
    report = analyze(path)
    if as_json:
        return json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    return render(report)
