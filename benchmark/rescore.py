"""One validated live run, two scoring versions. Raw observations are read only."""

import json
from collections import Counter
from pathlib import Path

from .adjudication import CONFIRMS, FILE, digest, index, undecided
from .adjudication import key as answer_key
from .analysis import ANSWERABLE, SUCCESS, dialogues, measures, pairs, warnings
from .judgments import judge
from .rubric import provenance, resolve
from .scoring import live_path, load_run, metrics, normalize


def in_order(parts, body):
    remaining = normalize(body)
    for part in parts:
        if not part or part not in remaining:
            return False
        remaining = remaining.partition(part)[2]
    return True


def evidence(row, ref, pages, sources):
    quotes = []
    cited = set()
    referenced = set()
    ids = Counter(c["id"] for c in row.get("citations", []))
    for c in row.get("citations", []):
        doc, page = c["document"], c["page"]
        parts = [normalize(p) for p in c["quote"].split(" […] ")]
        blocks = pages.get(f"{doc}:{page}", [])
        originals = sources.get(doc, {}).get("pages", [])
        marked = ids[c["id"]] == 1 and f"[{c['id']}]" in row.get("answer", "")
        if marked and type(page) == int and 1 <= page <= len(originals):
            referenced.add((doc, page))
        if type(page) != int or not 1 <= page <= len(originals) or not blocks:
            issue = "unmapped_page"
        elif not marked:
            issue = "ambiguous_or_missing_marker"
        elif not all(p and p in normalize(" ".join(blocks)) for p in parts):
            issue = "extraction_mismatch"
        else:
            issue = None
            cited.add((doc, page))
        quotes.append(
            {
                "verified": issue is None,
                "issue": issue,
                "in_order": issue is None and in_order(parts, " ".join(blocks)),
                "original": issue is None
                and all(p in normalize(originals[page - 1]) for p in parts),
            }
        )
    options = [ref["evidence"], *ref.get("alternatives", [])]
    missing = [[p for p in option if tuple(p) not in cited] for option in options]
    docs = {doc for doc, _ in referenced}
    missing_docs = [sorted({doc for doc, _ in option} - docs) for option in options]
    return {
        "quotes": quotes,
        "requires_evidence": bool(ref["evidence"]),
        "all_documents": [] in missing_docs if ref["evidence"] else None,
        "referenced_pages": any(all(tuple(p) in referenced for p in option) for option in options)
        if ref["evidence"]
        else None,
        "all_pages": [] in missing if ref["evidence"] else None,
        "missing_pages": min(missing, key=len),
        "missing_documents": min(missing_docs, key=len),
        "options": options,
        "cited": [list(p) for p in sorted(cited)],
    }


def evaluate(row, ref, pages, sources, entry=None):
    """Judge one turn. An adjudication entry replaces the automatic content label."""
    answer = row.get("answer", "") if not row.get("error") else ""
    detail = judge(answer, ref)
    source = evidence(row, ref, pages, sources)
    if row.get("error"):
        detail["outcome"] = "unavailable"
    auto = detail["outcome"]
    values = ref["expected"]
    statuses = detail["statuses"]
    missing = [v for v, status in zip(values, statuses, strict=True) if status != "found"]
    answerable = ref["kind"] in ANSWERABLE
    verified = not row.get("error") and source["all_pages"] is True
    covered = verified and not missing
    # Only unresolved slots, none missing or contradicted: a human could still confirm them.
    reviewable = verified and "review" in statuses and set(statuses) <= {"found", "review"}
    if entry:
        if row.get("error") or detail["refusal"] or entry["case"] != row["id"]:
            raise ValueError(
                f"Adjudication {entry['key']} names {entry['case']} and cannot apply to "
                f"{row['id']}: technical errors and exact refusals are decided by the rules"
            )
        detail["outcome"] = entry["verdict"]
        # A confirming verdict vouches for every required fact. Pages stay a technical check.
        covered = verified and entry["verdict"] in CONFIRMS
    outcome = detail["outcome"]
    # A technical error is a failure for the user, not an unassessed turn.
    success = False if row.get("error") else None if outcome == "manual" else outcome in SUCCESS
    return {
        **detail,
        **source,
        "id": row["id"],
        "kind": ref["kind"],
        "error": row.get("error"),
        "missing": missing,
        "matched": len(values) - len(missing),
        "expected": len(values),
        "requires_calculation": bool(ref["calculation"]),
        "boundary": ref["boundary"],
        "events": ref["events"],
        "warning": warnings(row, detail["refusal"]),
        "success": success,
        "covered": covered if answerable else None,
        "covered_auto": (verified and not missing) if answerable else None,
        "coverage_open": answerable and not entry and not covered and reviewable,
        "auto_outcome": auto,
        "adjudicated": bool(entry),
        "note": entry["note"] if entry else None,
    }


def compare(path: Path, adjudications=FILE):
    """Score a run. Adjudications are a TSV path or an iterable of entry mappings."""
    path = live_path(path)
    run, refs, turns = load_run(path.parent, path)
    spec = json.loads((path.parent / "manifest.json").read_bytes())
    rules = resolve(spec, refs)
    verdicts = index(adjudications, {k: r["kind"] for k, r in rules.items()})
    old = metrics(run, refs, turns)
    details = []
    applied = []
    for row, turn, previous in zip(run["observations"], turns, old["details"], strict=True):
        ref = rules[row["id"]]
        name = (
            None
            if row.get("error")
            else answer_key(row["id"], turn["question"], ref, row.get("answer", ""))
        )
        entry = verdicts.get(name)
        d = evaluate(row, ref, run["pages"], refs["documents"], entry)
        d["key"] = name
        if entry:
            applied.append(entry)
        d["follow_up"] = turn["follow_up"]
        if "dialogue" in turn:
            d["dialogue"] = turn["dialogue"]
        if "variant_of" in ref:
            d["variant_of"] = ref["variant_of"]
        d["v1_covered"] = (
            (not previous["error"] and not previous["missing"] and previous["all_pages"] is True)
            if ref["kind"] in ANSWERABLE
            else None
        )
        d["v1_missing"] = previous["missing"]
        d["v1_pages"] = previous["all_pages"]
        details.append(d)
    by_id = {d["id"]: d for d in details}
    for d in details:
        if "variant_of" in d:
            base = by_id[d["variant_of"]]
            d["divergent"] = any(
                base[key] != d[key] for key in ("covered", "v1_covered", "outcome")
            )
    result = {
        **provenance(path, spec, run),
        "adjudications_sha256": digest(applied),
        "adjudications": {
            "applied": len(applied),
            # A human verdict that differs from a decided automatic label points to a judge defect.
            "overrides": [
                d["id"]
                for d in details
                if d["adjudicated"] and d["auto_outcome"] not in ("manual", d["outcome"])
            ],
        },
        "v1": {
            key: old[key]
            for key in (
                "answerable_covered",
                "answerable",
                "value_hits",
                "values",
                "groups",
                "correct_refusals",
                "false_refusals",
            )
        },
        "metrics": measures(details),
        "by_group": {
            name: measures(group)
            for name, group in (
                ("pilot", [d for d in details if "dialogue" not in d and "variant_of" not in d]),
                ("variants", [d for d in details if "variant_of" in d]),
                ("dialogues", [d for d in details if "dialogue" in d]),
            )
            if group
        },
        "outcomes": dict(Counter(d["outcome"] for d in details)),
        "pairs_v1": pairs(details, "v1_covered"),
        "pairs": pairs(details, "covered"),
        "dialogues": dialogues(details),
        "coverage_changes": {
            key: [
                d["id"] for d in details if d["covered"] is state and d["v1_covered"] is not state
            ]
            for key, state in (("gained", True), ("lost", False))
        },
        "details": details,
    }
    return result, run, refs, turns


def adjudicate(path):
    """Ready-to-paste TSV lines (key, case, empty verdict, empty note) for every open turn."""
    result, *_ = compare(path)
    return "\n".join(f"{d['key']}\t{d['id']}\t\t" for d in result["details"] if undecided(d))


def store(outputs, replace=False):
    """Write derived files. A different stored file is kept unless replacing is requested."""
    changed = [p for p, body in outputs.items() if p.exists() and p.read_text("utf-8") != body]
    if changed and not replace:
        raise ValueError(
            f"A different file exists at {changed[0]}. Pass --replace to overwrite it."
        )
    for output, body in outputs.items():
        if output in changed:
            output.write_text(body, encoding="utf-8")
        elif not output.exists():
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("x", encoding="utf-8") as stream:
                stream.write(body)


def rescore(path, replace=False):
    from .diagnostics import examine
    from .report_v2 import ratio, render

    path = live_path(path)
    result, run, refs, turns = compare(path)
    target = path.with_name(f"scoring-2-{path.stem}.json")
    content = (
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    html = render(path, result, run, refs, turns, examine(path, result, run, refs))
    store({target: content, target.with_suffix(".html"): html}, replace)
    return (
        f"Scoring 1 → 2 · strict coverage {result['v1']['answerable_covered']} → "
        f"{ratio(result['metrics']['coverage'])} · identical responses\n"
        f"Comparison  {target}\nReport  {target.with_suffix('.html')}"
    )
