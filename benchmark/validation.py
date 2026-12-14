"""Replay synthetic model paragraphs through the validator in the Raypage image."""

import json
import re
import subprocess
from collections import defaultdict
from datetime import UTC, datetime
from html import escape
from pathlib import Path

from .stack import APP, local_docker_env
from .validation_cases import cases

# Only this adapter runs in the image. Expected results stay on the host.
REPLAY = """
import json, sys
from backend import __version__, rag

results = []
for case in json.load(sys.stdin):
    rows = [
        dict(text=text, title="Auszug", document_id=f"doc-{i}", version_id=f"version-{i}",
             page=1, version=1, is_latest=True, boxes="[]")
        for i, text in enumerate(case["excerpts"], 1)
    ]
    raw = json.dumps({"paragraphs": case["paragraphs"]}, ensure_ascii=False)
    result = rag._parse_answer(raw, rows)
    results.append(dict(result, no_evidence=result["answer"] == rag.NO_EVIDENCE))
print(json.dumps({"version": __version__, "results": results}, ensure_ascii=False))
"""


def replay(inputs, image):
    if not image or image.startswith("-"):
        raise ValueError("Expected a Raypage image reference")
    command = [
        "docker",
        "run",
        "--rm",
        "-i",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--no-healthcheck",
        "--pull=missing" if image == APP else "--pull=never",
        "--entrypoint=python",
        image,
        "-B",
        "-c",
        REPLAY,
    ]
    process = subprocess.run(
        command,
        input=json.dumps(inputs),
        env=local_docker_env(),
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    return json.loads(process.stdout)


def compare(case, result):
    """Check statement survival, local markers and returned sources independently."""
    if result["no_evidence"]:
        if result["citations"]:
            return "Refusal leaked citations"
        return "All statements discarded" if case.expected else None
    if not case.expected:
        return "Unsupported statement accepted"
    paragraphs = result["answer"].split("\n\n")
    if len(paragraphs) != len(case.expected):
        return f"Retained {len(paragraphs)} of {len(case.expected)} expected paragraphs"
    for paragraph, (text, ids) in zip(paragraphs, case.expected, strict=True):
        if re.sub(r"\[\d+\]", "", paragraph).strip() != text.strip():
            return "Changed or unexpected statement"
        if tuple(map(int, re.findall(r"\[(\d+)\]", paragraph))) != ids:
            return "Wrong citation markers"
    required = {sid for _, ids in case.expected for sid in ids}
    citations = result["citations"]
    if {c["id"] for c in citations} != required or len(citations) != len(required):
        return "Missing or unexpected citation"
    for citation in citations:
        sid = citation["id"]
        if (
            citation["document_id"] != f"doc-{sid}"
            or citation["version_id"] != f"version-{sid}"
            or citation["page"] != 1
        ):
            return "Incorrect source attribution"
        quote = citation["quote"].strip()
        supplied = {s["quote"] for p in case.paragraphs for s in p["sources"] if s["id"] == sid}
        if not quote or (quote not in supplied and quote not in case.excerpts[sid - 1]):
            return "Unrecognized citation text"
    return None


def render_report(report):
    def block(label, text):
        return f"<h3>{label}</h3><pre>{escape(text)}</pre>"

    def visible(text):
        return text.replace("\n", r"\n").replace("\u00a0", r"\u00a0")

    out = [
        """<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Raypage validation</title>
    <style>
    body{font:16px/1.5 system-ui;color:#173341;background:#f3f6f7;max-width:980px;margin:auto;padding:2rem}
    details{background:white;border:1px solid #d6e0e5;border-radius:8px;margin:.45rem 0;padding:.8rem}
    h3{margin:.65rem 0 0;font-size:.95rem}summary{cursor:pointer}b{color:#08675c}
    .fail b{color:#ab3421}pre{white-space:pre-wrap;overflow-wrap:anywhere;margin:.2rem 0}
    input:checked ~ details.pass{display:none}code{overflow-wrap:anywhere}
    </style>""",
        f"<h1>Raypage {escape(report['version'])} · Answer validation</h1>",
        f"<code>{escape(report['image'])}</code>",
        "<p>Fixed model output and synthetic excerpts. Whitespace escapes in excerpts and quotes are shown literally.</p>",
        "<p>" + "<br>".join(report["summary"]) + "</p>",
        '<input type="checkbox" id="fails"><label for="fails"> Show failures only</label>',
    ]
    group = None
    for case in report["cases"]:
        if case["group"] != group:
            group = case["group"]
            out.append(f"<h2>{escape(group.title())}</h2>")
        status = "FAIL" if case["failure"] else "PASS"
        out.append(
            f'<details class="{status.lower()}"><summary><b>{status}</b> {escape(case["name"])} · {escape(case["failure"] or "As expected")}</summary>'
        )

        out.append(
            block(
                "Source excerpts",
                "\n".join(f"[{i}] {visible(s)}" for i, s in enumerate(case["excerpts"], 1)),
            )
        )
        for p in case["paragraphs"]:
            out.append(block("Model paragraph", p["text"]))
            out.append(
                block(
                    "Submitted quotes",
                    "\n".join(f"[{s['id']}] {visible(s['quote'])}" for s in p["sources"]),
                )
            )
        out.append(block("Expected", case["expected"]))
        actual = case["actual"]
        out.append(block("Returned", "NO_EVIDENCE" if actual["no_evidence"] else actual["answer"]))
        if actual["citations"]:
            out.append(
                block(
                    "Returned quotes",
                    "\n".join(f"[{c['id']}] {visible(c['quote'])}" for c in actual["citations"]),
                )
            )
        if actual["warnings"]:
            out.append(block("Warnings", "\n".join(actual["warnings"])))
        out.append("</details>")
    return "\n".join(out) + "</html>"


def validate(image=APP, directory=Path("runs/validation")):
    suite = cases()
    inputs = [{"excerpts": c.excerpts, "paragraphs": c.paragraphs} for c in suite]
    response = replay(inputs, image)
    groups = defaultdict(list)
    records = []
    for case, payload, result in zip(suite, inputs, response["results"], strict=True):
        failure = compare(case, result)
        groups[case.group].append(failure)
        expected = "\n\n".join(
            text + " " + " ".join(f"[{i}]" for i in ids) for text, ids in case.expected
        )
        records.append(
            dict(
                group=case.group,
                name=case.name,
                **payload,
                expected=expected or "NO_EVIDENCE",
                actual=result,
                failure=failure,
            )
        )
        if failure:
            print(f"FAIL  {case.group}/{case.name}  {failure}")
    failed = sum(bool(r["failure"]) for r in records)
    summary = [
        f"{group.title()} · {items.count(None)}/{len(items)} passed"
        for group, items in groups.items()
    ]
    summary.append(f"Total · {len(suite) - failed}/{len(suite)} passed · {failed} failed")
    report = {"image": image, "version": response["version"], "summary": summary, "cases": records}
    directory.mkdir(exist_ok=True, parents=True)
    path = directory / datetime.now(UTC).strftime("validation-%Y%m%dT%H%M%S%f")
    with path.with_suffix(".json").open("x", encoding="utf-8") as file:
        json.dump(report, file, ensure_ascii=False, indent=2)
    with path.with_suffix(".html").open("x", encoding="utf-8") as file:
        file.write(render_report(report))
    print(
        f"Raypage {response['version']}",
        *summary,
        path.with_suffix(".json"),
        path.with_suffix(".html"),
        sep="\n",
    )
    return int(bool(failed))
