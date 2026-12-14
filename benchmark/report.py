"""Offline terminal and HTML views of one validated live run."""

import re
from html import escape
from pathlib import Path
from string import Template

from .scoring import live_path, load_run, metrics


def source(doc, page, documents):
    if not (
        isinstance(doc, str)
        and re.fullmatch("[a-f0-9]{16}", doc)
        and doc in documents
        and type(page) is int
        and page > 0
    ):
        return "Unmapped page"
    item = documents[doc]
    title = f"{item['issuer']} · {item['subject']} · {item['date']} · p. {page}"
    return f'<a href="archive/{doc}.pdf#page={page}" target="_blank" rel="noopener">{escape(title)}</a>'


def question(turn, previous, row, detail, refs, originals):
    ref = refs["cases"][turn["id"]]
    docs = refs["documents"]
    flags = []
    if detail["error"]:
        flags.append("Skipped" if detail["error"] == "previous_turn_failed" else "Error")
    elif detail["refusal"]:
        if detail["kind"] in {"single", "multi"}:
            flags.append("False refusal")
        else:
            flags.append("Expected refusal" if detail["kind"] == "unknown" else "Refusal")
    elif detail["kind"] == "unknown":
        flags.append("Unexpected answer")
    else:
        if detail["missing"]:
            flags.append("Missing values")
        if detail["missing_pages"]:
            flags.append("Missing pages")
        if detail["extra_people"]:
            flags.append("Extra names")
    if row.get("warnings"):
        flags.append("Warning")
    if detail["invalid_quotes"]:
        flags.append("Invalid quote")
    if detail["source_text_differences"]:
        flags.append("Source text differs")
    flagged = any(f != "Expected refusal" for f in flags)
    tags = " ".join(f"<span>{label}</span>" for label in flags)
    context = ""
    if "variant_of" in ref:
        original, observation = originals[ref["variant_of"]]
        original_answer = observation.get("error") or observation.get("answer", "")
        context = f"""<div class="original"><b>Original · {escape(original["id"])}</b>
        <p lang="de">{escape(original["question"])}</p><div lang="de">{escape(original_answer)}</div></div>"""
    elif turn["follow_up"] and "dialogue" not in turn:
        context = f"<p>After {escape(previous['id'])} · {escape(previous['question'])}</p>"
    warnings = "".join(f'<p class="warn">{escape(w)}</p>' for w in row.get("warnings", []))
    values = "".join(
        f"<li>{'Missing' if v in detail['missing'] else 'Found'} · {escape(v)}</li>"
        for v in ref["expected"]
    )
    if detail["kind"] == "unknown":
        values = "<li>Insufficient evidence. Refusal expected.</li>"
    if ref.get("criterion"):
        values += f"<li>{escape(ref['criterion'])}</li>"
    if detail["extra_people"]:
        values += f"<li>Extra names · {escape(', '.join(detail['extra_people']))}</li>"
    pages = "".join(
        f"<li>{'Missing' if [doc, page] in detail['missing_pages'] else 'Cited'} · "
        f"{source(doc, page, docs)}</li>"
        for doc, page in ref["evidence"]
    )
    quotes = "".join(
        f"<blockquote>[{escape(str(c['id']))}] {source(c['document'], c['page'], docs)}"
        f'<p lang="de">{escape(c["quote"])}</p></blockquote>'
        for c in row.get("citations", [])
    )
    answer = escape(row.get("error") or row.get("answer", ""))
    evidence = f"<h3>Required pages</h3><ul>{pages}</ul>" if pages else ""
    if quotes:
        evidence += f"<h3>Returned citations</h3>{quotes}"
    if evidence and "dialogue" in turn:
        evidence = f"<details><summary>Inspect sources</summary>{evidence}</details>"
    return f"""
    <details class="turn {"flagged" if flagged else "plain"}" {"open" if "dialogue" in turn else ""}
        data-warning="{int(bool(warnings))}" data-refusal="{int(detail["refusal"])}"
        data-false-refusal="{int("False refusal" in flags)}">
      <summary><b>{escape(turn["id"])}</b> <span lang="de">{escape(turn["question"])}</span>
        <small>{tags}</small></summary>
      <section>
        <div class="meta">{escape(detail["kind"])} · {escape(turn["account"])} · {row["seconds"]:.2f}s</div>
        {context}
        <div class="pair">
          <div><h3>Raypage answer</h3><div lang="de">{answer}</div>{warnings}</div>
          <div><h3>Reference</h3><ul>{values}</ul></div>
        </div>
        {evidence}
      </section>
    </details>"""


def conversations(turns, rows, details, refs):
    originals = {turn["id"]: (turn, row) for turn, row in zip(turns, rows, strict=True)}
    previous = None
    for turn, row, detail in zip(turns, rows, details, strict=True):
        if not turn.get("dialogue") or not turn["follow_up"]:
            if previous:
                yield "</article>"
            if "dialogue" in turn:
                yield f'<article class="chat"><h3>Chat {escape(turn["dialogue"])}</h3>'
            elif "variant_of" in detail:
                yield '<article class="variant">'
            else:
                yield '<article class="pilot">'
        yield question(turn, previous, row, detail, refs, originals)
        previous = turn
    if previous:
        yield "</article>"


def report(path: Path):
    path = live_path(path)
    run, refs, turns = load_run(path.parent, path)
    result = metrics(run, refs, turns)
    cards = {
        "Responses": "{successful_turns}/{turns}",
        "All values and pages · answerable": "{answerable_covered}/{answerable}",
        "Refusals · answerable": "{false_refusals}/{answerable}",
        "Refusals · unanswerable": "{correct_refusals}/{unknown}",
        "Expected values found": "{value_hits}/{values}",
        "All required pages cited": "{full_page_coverage}/{with_required_pages}",
        "Responses with warnings": "{turns_with_warnings}/{turns}",
        "Invalid quotes": "{invalid_quotes}",
    }
    cards = {k: v.format_map(result) for k, v in cards.items()}
    notes = ["Errors {errors} · Skipped {skipped}".format_map(result)]
    if len(result["groups"]) > 1:
        for name, group in result["groups"].items():
            notes.append(
                f"{name.title()} · {group['turns']} turns · "
                f"{group['answerable_covered']}/{group['answerable']} with all values and pages"
            )
        notes.append(f"{result['manual_only']} qualitative questions require manual assessment.")
    if result["successful_turns"]:
        notes.append(
            "Chat time · median {median_seconds:.2f}s · p95 {p95_seconds:.2f}s".format_map(result)
        )
    for group, counts in result["extraction"].items():
        notes.append(
            f"Dates and quantities found in {group} PDFs · {counts['found']}/{counts['total']}"
        )
    cost = result["reported_chat_cost"]
    if cost:
        notes.append(
            f"Chat estimate · EUR {cost['uncached_eur_excl_vat']} for "
            f"{cost['turns_with_usage']}/{len(turns)} turns before VAT, discounts and "
            "rounding. Embeddings excluded."
        )
    else:
        notes.append("Chat estimate unavailable.")
    profile = run["profile"]
    title = f"Raypage {profile['version']} · {profile['provider']} · {profile['chat_model']} · {profile['embedding_model']} · reasoning {run['reasoning_effort']}"
    content = Template(Path(__file__).with_name("report.html").read_text(encoding="utf-8"))
    html = content.substitute(
        overview="<p>Value and page matches do not establish correctness. Check meaning, attribution and completeness.\nAnswerable counts exclude partial, conflicting, manual and unanswerable cases.\nQuotes are checked against extracted text. Differences from the original can include OCR or layout changes.</p>\n",
        legacy_filters='    <option value=".flagged">With flags</option>\n    <option value="[data-warning=\'1\']">With warnings</option>\n    <option value="[data-false-refusal=\'1\']">False refusals</option>\n    <option value="[data-refusal=\'1\']">Refusals</option>\n',
        filename=escape(path.name),
        profile=escape(title),
        cards="".join(
            f"<div><dt>{label}</dt><dd>{value}</dd></div>" for label, value in cards.items()
        ),
        notes="<br>".join(map(escape, notes)),
        categories=(
            '<option value=".variant .turn">Language variants</option>'
            '<option value=".chat .turn">Four-turn chats</option>'
            '<option value=".pilot .turn">Original pilot</option>'
            if len(result["groups"]) > 1
            else ""
        ),
        questions="\n".join(conversations(turns, run["observations"], result["details"], refs)),
    )
    output = path.with_suffix(".html")
    output.write_text(html, encoding="utf-8")
    return "\n".join(
        [
            str(path),
            *(f"{label}  {value}" for label, value in cards.items()),
            *notes,
            "Check meaning and attribution manually.",
            f"Report  {output}",
        ]
    )
