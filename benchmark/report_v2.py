"""Offline comparison report using the existing report's layout and local PDF links."""

from datetime import UTC, datetime
from html import escape
from pathlib import Path
from string import Template

from .adjudication import undecided
from .diagnostics import LABELS as CAUSES
from .report import source

LABELS = {
    "correct": "Correct required facts",
    "incorrect": "Content error",
    "manual": "Manual review",
    "incomplete": "Incomplete",
    "false_refusal": "False refusal",
    "correct_refusal": "Correct refusal",
    "correct_partial": "Correct partial answer",
    "justified_uncertainty": "Justified uncertainty",
    "unavailable": "Unavailable",
}
FILTERS = {
    "false_refusal": "False refusals",
    "incorrect": "Content errors",
    "values": "Missing, incorrect or unresolved values",
    "sources": "Missing sources",
    "source_gap": "Correct answer with incomplete sources",
    "warning": "Validation warnings",
    "manual": "Manual content review",
    "divergent": "Variants with different results",
    "failed": "Failed dialogues",
    "changed": "Coverage changed since scoring 1",
    "covered_error": "Coverage with a content error",
    "partial": "Correct partial answers",
    "uncertain": "Justified uncertainty",
    "unavailable": "Unavailable",
    "adjudicated": "Adjudicated turns",
    "open": "Open for adjudication",
}


def started(run):
    """Start of a run in UTC, or None for records without a time zone or start."""
    try:
        moment = datetime.fromisoformat(run["started"])
    except (KeyError, TypeError, ValueError):
        return None
    return moment.astimezone(UTC) if moment.tzinfo else None


def run_date(run):
    """UTC day a run started. Raypage puts the current date into its prompt."""
    moment = started(run)
    return moment.date().isoformat() if moment else None


def run_time(run):
    moment = started(run)
    return f"{moment:%Y-%m-%d %H:%M} UTC" if moment else "date unknown"


def decision(value):
    return {True: "yes", False: "no", None: "—"}[value]


def ratio(m):
    """Numerator over denominator. Open turns that review could still decide widen it to a range."""
    if not m["denominator"]:
        return "—"
    upper = f"–{m['numerator'] + m['open']}" if m.get("open") else ""
    return f"{m['numerator']}{upper}/{m['denominator']}"


def table(metrics):
    rows = "".join(
        f"<tr><th>{escape(k.replace('_', ' ').title())}</th><td>{ratio(m)}</td>"
        f"<td>{m['unassessed']}</td><td>{escape(m['definition'])}</td></tr>"
        for k, m in metrics.items()
    )
    return f"<table><tr><th>Measure</th><th>Result</th><th>Open</th><th>Definition</th></tr>{rows}</table>"


def causes(diagnosis):
    """Failure causes by question group, from the trace when the run recorded one."""
    if not diagnosis:
        return ""
    groups = diagnosis["causes"]
    head = "".join(f"<th>{escape(name.title())}</th>" for name in groups)
    rows = "".join(
        f"<tr><th>{escape(CAUSES[cause])}</th>"
        + "".join(f"<td>{groups[name][cause]}</td>" for name in groups)
        + "</tr>"
        for cause in groups["all"]
    )
    text = (
        f"{diagnosis['failures']} of {diagnosis['turns']} turns are not a content success, "
        f"{diagnosis['open']} of them open for review. "
    )
    if diagnosis["mode"] == "trace":
        r, p = diagnosis["retrieval"], diagnosis["paragraphs"]
        text += (
            f"Evidence was fully retrieved for {r['retrieved']}/{r['requires_evidence']} turns. "
            f"The model produced {p['produced']} paragraphs and {p['kept']} passed validation."
        )
        source = "recorded trace"
    else:
        text += (
            "Without a trace a refusal without a warning cannot be attributed to retrieval or "
            "the model. Record one with --trace."
        )
        source = "output alone"
    return (
        f"<details><summary>Failure causes · from the {source}</summary><section>{text}"
        f"<table><tr><th>Cause</th>{head}</tr>{rows}</table></section></details>"
    )


def cause_line(item):
    """Cause of one turn, with the trace facts behind it when they were recorded."""
    if not item:
        return ""
    text = CAUSES[item["cause"]]
    if item.get("produced") is not None:
        text += f" · paragraphs {item['produced']} → {item['kept']}"
    if item.get("raw_outcome"):
        text += f" · before validation {LABELS[item['raw_outcome']]}"
    if item.get("retrieved") is False:
        text += " · evidence not retrieved"
    if item.get("query"):
        text += f" · search “{item['query']}”"
    return f'<p class="meta">Cause · {escape(text)}</p>'


def overview(result, diagnosis=None):
    metrics = result["metrics"]
    old = result["v1"]
    changes = result["coverage_changes"]
    outcomes = " · ".join(
        f"{label} {result['outcomes'].get(key, 0)}" for key, label in LABELS.items()
    )
    text = f"""<details><summary>Scoring 1 → 2 · identical responses</summary><section>
    Strict coverage {old["answerable_covered"]}/{old["answerable"]} → {ratio(metrics["coverage"])}.
    Added {", ".join(changes["gained"]) or "none"}. Lost {", ".join(changes["lost"]) or "none"}.
    <p>Value hits {old["value_hits"]}/{old["values"]} → {ratio(metrics["value_hits_all"])}. Assessed recall {ratio(metrics["value_recall"])} with
    {metrics["value_recall"]["unassessed"]} open. Scoring changes measure no product improvement.</p>
    <p>{outcomes}</p>{adjudications(result)}</section></details>
    <details><summary>Definitions, open cases and validation warnings</summary><section>
    Open cases are excluded from the denominator. Technical errors count as failures
    where a measure asks what the user received and are excluded from measures of response behavior. A dash means no assessed cases.
    Full refusals without warnings and omitted statements describe visible output only.
    Neither warnings nor tokens identify who refused.
    {table(metrics)}</section></details>"""
    text += "<details><summary>Groups · scoring 2</summary><section>"
    for name, group in result["by_group"].items():
        text += f"<h3>{name.title()}</h3>" + table(
            {
                k: group[k]
                for k in (
                    "coverage",
                    "success",
                    "errors",
                    "value_recall",
                    "false_refusals",
                    "manual",
                )
            }
        )
    text += "</section></details>"
    for version, key in enumerate(("pairs_v1", "pairs"), 1):
        row = result[key]
        text += f"<details><summary>Paired variants · scoring {version}</summary><section>{row['weighting']} "
        text += " · ".join(f"{k.replace('_', ' ')} {v}" for k, v in row["counts"].items())
        text += (
            "<p>Repeated originals "
            + (", ".join(f"{k} × {v}" for k, v in row["weights"].items() if v > 1) or "none")
            + "</p>"
        )
        text += (
            table({k: v for k, v in row.items() if isinstance(v, dict) and "definition" in v})
            + "</section></details>"
        )
    chats = result["dialogues"]
    text += f"""<details><summary>Dialogues · rounds and context</summary><section>{chats["definition"]}
        {table({"complete": chats["complete"], **{"round " + k: v for k, v in chats["by_round"].items()}})}
        <h3>Errors by context</h3>{table(chats["errors"])}</section></details>"""
    hashes = "".join(
        f"<p>{key} · {value}</p>" for key, value in result.items() if key.endswith("sha256")
    )
    return (
        text
        + causes(diagnosis)
        + f"<details><summary>Provenance · reference overlay 2</summary><section>{hashes}</section></details>"
    )


def adjudications(result):
    info = result["adjudications"]
    overrides = ", ".join(info["overrides"]) or "none"
    return (
        f"<p>Adjudications applied {info['applied']}. Overrides of a decided automatic label "
        f"{overrides}. Each override points to a judge defect.</p>"
    )


def flags(d):
    missing = d["all_pages"] is False
    return " ".join(
        k
        for k, selected in {
            d["outcome"]: True,
            "values": bool(d["missing"]),
            "sources": missing,
            "source_gap": missing and d["success"],
            "warning": d["warning"]["category"] != "none",
            "divergent": d.get("divergent"),
            "failed": d.get("failed_dialogue"),
            "changed": d["covered"] != d["v1_covered"],
            "covered_error": d["covered"] and d["outcome"] == "incorrect",
            "partial": d["outcome"] == "correct_partial",
            "uncertain": d["outcome"] == "justified_uncertainty",
            "adjudicated": d["adjudicated"],
            "open": undecided(d),
        }.items()
        if selected
    )


def response(turn, row, d, title):
    return f"""<div><h3>{title} · {escape(turn["id"])}</h3>
    <p lang="de">{escape(turn["question"])}</p>
    <div lang="de">{escape(row.get("error") or row.get("answer", ""))}</div>
    <p class="meta">{LABELS[d["outcome"]]} · Coverage 1 → 2
    {decision(d["v1_covered"])} → {decision(d["covered"])}</p></div>"""


def question(turn, row, d, index, refs, cause=None):
    key = turn["id"]
    ref = refs["cases"][key]
    docs = refs["documents"]
    tags = flags(d) + (f" cause-{cause['cause']}" if cause else "")
    badge = LABELS[d["outcome"]]
    if d["wrong_year"]:
        badge += " · Wrong year"
    if d["requires_calculation"] and d["calculation_correct"] is not None:
        badge += " · Calculation " + decision(d["calculation_correct"])
    if "source_gap" in tags:
        badge += " · Source gap"
    if row.get("warnings"):
        badge += " · Warning"
    if d["adjudicated"]:
        badge += " · Adjudicated"
    if "variant_of" in d:
        answer = (
            '<div class="pair">'
            + response(*index[d["variant_of"]], "Original")
            + response(turn, row, d, "Variant")
            + "</div>"
        )
        answer += f"<p>Pair 1 → 2 · {d['v1_covered_pair']} → {d['covered_pair']}</p>"
    else:
        answer = response(turn, row, d, "Answer")
    warnings = "".join(f'<p class="warn">{escape(msg)}</p>' for msg in row.get("warnings", []))
    facts = "".join(
        f"<li>{f['state']} · {escape(f['value'])} · {escape(f['role'])}</li>" for f in d["facts"]
    )
    criterion = escape(ref.get("criterion", ""))
    if d["extra_people"]:
        criterion += " · Additional names " + escape(", ".join(d["extra_people"]))
    if d["invalid_equation"]:
        criterion += " · Inconsistent equation"
    if d["boundary"]:
        criterion += (
            f" · Knowledge boundary {d['boundary']} · communicated {decision(d['uncertainty'])}"
        )
    if d["adjudicated"]:
        criterion += (
            f'<p class="meta">Adjudicated {LABELS[d["outcome"]]} · automatic '
            f"{LABELS[d['auto_outcome']]} · {escape(d['note'] or 'no note')}</p>"
        )
    elif undecided(d):
        criterion += f'<p class="meta">Adjudication key <code>{d["key"]}</code></p>'
    calc = (
        f" · Calculation {decision(d['calculation_correct'])}" if d["requires_calculation"] else ""
    )
    evidence = ""
    if d["requires_evidence"]:
        evidence = f"<h3>Documents {decision(d['all_documents'])} · Pages {decision(d['referenced_pages'])} · Verified pages {decision(d['all_pages'])}</h3>"
        for n, option in enumerate(d["options"]):
            evidence += "<b>" + ("Alternative" if n else "Required") + "</b><ul>"
            for doc, page in option:
                label = "Verified" if [doc, page] in d["cited"] else "Missing"
                evidence += f"<li>{label} · {source(doc, page, docs)}</li>"
            evidence += "</ul>"
    for c, q in zip(row.get("citations", []), d["quotes"], strict=True):
        evidence += f"""<blockquote>[{escape(str(c["id"]))}] {source(c["document"], c["page"], docs)}
        · {q["issue"] or "verified"} · original {decision(q["original"])} · in order {decision(q["in_order"])}
        <p lang="de">{escape(c["quote"])}</p></blockquote>"""
    if evidence:
        evidence = f"<details><summary>Inspect sources · {len(d['quotes'])} citations</summary>{evidence}</details>"
    return f"""<details class="turn {tags} {"flagged" if not d["success"] else ""}" {"open" if "dialogue" in turn else ""}>
    <summary><b>{escape(key)}</b> {escape(turn["question"])} <small><span>{badge}</span></small></summary>
    <section><div class="meta">{d["kind"]} · {escape(turn["account"])} · {row["seconds"]:.2f}s · {" ".join(d["events"])}</div>
    {answer}{warnings}{cause_line(cause)}<h3>Required facts · complete {decision(d["complete"])}{calc}</h3>
    <ul>{facts}</ul>{criterion}<p class="meta">Scoring 1 missing values · {escape(", ".join(d["v1_missing"]) or "—")}
    · All pages {decision(d["v1_pages"])}</p>{evidence}</section></details>"""


def render(path, result, run, refs, turns, diagnosis=None):
    found = {item["id"]: item for item in diagnosis["details"]} if diagnosis else {}
    index = {
        t["id"]: (t, row, d)
        for t, row, d in zip(turns, run["observations"], result["details"], strict=True)
    }
    questions = []
    for position, (t, row, d) in enumerate(index.values()):
        if "dialogue" in t:
            if not t["follow_up"]:
                name = t["dialogue"]
                info = result["dialogues"]["chats"][name]
                questions.append(f"""<article class="chat"><h3>Chat {escape(name)} · Success {decision(info["success"])}</h3>
                First observed failure {info["first_failure"] or "—"} · Later failures {info["possible_follow_on"]} · Open {info["unassessed_rounds"]}""")
        else:
            questions.append(
                '<article class="variant">' if "variant_of" in d else '<article class="pilot">'
            )
        questions.append(question(t, row, d, index, refs, found.get(t["id"])))
        if (
            "dialogue" not in t
            or position + 1 == len(turns)
            or not turns[position + 1]["follow_up"]
        ):
            questions.append("</article>")
    metrics = result["metrics"]
    cards = "".join(
        f"<div><dt>{label}</dt><dd>{ratio(metrics[k])}</dd></div>"
        for k, label in (
            ("coverage", "Strict coverage"),
            ("success", "Content success"),
            ("false_refusals", "False refusals"),
            ("errors", "Technical errors"),
            ("manual", "Open manual turns"),
        )
    )
    categories = "".join(
        f'<option value=".{key}">{label}</option>' for key, label in FILTERS.items()
    )
    for cause, count in (diagnosis["causes"]["all"] if diagnosis else {}).items():
        if count:
            label = escape(f"Cause · {CAUSES[cause]} ({count})")
            categories += f'<option value=".cause-{cause}">{label}</option>'
    categories += '<option value=".variant .turn">All variants</option><option value=".chat .turn">All dialogues</option>'
    title = (
        f"Raypage {run['profile']['version']} · {run['profile']['chat_model']} · scoring 2 · "
        f"run {run_time(run)}"
    )
    return Template(Path(__file__).with_name("report.html").read_text(encoding="utf-8")).substitute(
        filename=escape(path.name),
        profile=escape(title),
        cards=cards,
        notes="Coverage is a technical check. A range adds turns that manual review could still cover. Technical errors count as failures. Content labels assess only the specified facts. The benchmark does not assess whether the cited sources support the claims.",
        categories=categories,
        questions="\n".join(questions),
        overview=overview(result, diagnosis),
        legacy_filters="",
    )
