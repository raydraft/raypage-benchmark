"""Map recorded model calls to benchmark turns. Traces are private local files."""

import json
from datetime import datetime
from hashlib import sha256
from pathlib import Path

VERSION = 1
SKIPPED = "previous_turn_failed"  # the client never sent this turn


def load_calls(path: Path):
    """Recorded calls in sequence order and the number of unreadable lines."""
    calls, broken = [], 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            call = json.loads(line)
        except ValueError:
            call = None
        if isinstance(call, dict) and type(call.get("seq")) is int:
            calls.append(call)
        else:
            broken += 1
    return sorted(calls, key=lambda c: c["seq"]), broken


def chat_input(call):
    """The JSON user message of a Raypage answer call, otherwise None."""
    try:
        content = json.loads(call["request"]["messages"][-1]["content"])
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    return content if isinstance(content, dict) else None


def slot(call, question):
    """Which part of a turn asking this question the call can be, if any."""
    if call.get("kind") == "embeddings":
        text = (call.get("embedding") or {}).get("input")
        # Raypage searches with the question, plus earlier questions or a year for some turns.
        if isinstance(text, str) and (
            text == question or text.startswith((question + "\n", question + " "))
        ):
            return "embedding"
    elif call.get("kind") == "chat" and (chat_input(call) or {}).get("question") == question:
        return "chat"
    return None


def assign(calls, questions):
    """Turn calls in order, then calls that fit no turn. A question of None was never sent."""
    turns = [{"embedding": None, "chat": None} for _ in questions]
    unmapped = []
    position = 0
    for call in calls:
        while position < len(questions):
            part = questions[position] and slot(call, questions[position])
            entry = turns[position]
            # A turn searches once, then answers once.
            if part and entry[part] is None and not (part == "embedding" and entry["chat"]):
                entry[part] = call
                break
            if not any(q and slot(call, q) for q in questions[position + 1 :]):
                unmapped.append(call)  # fits no later turn either: keep the position
                break
            position += 1  # this turn made no further call
        else:
            unmapped.append(call)
    return turns, unmapped


def windows(calls, starts):
    """Split calls by pass start times: calls before the first pass belong to the import."""
    bounds = [datetime.fromisoformat(s) for s in starts]
    groups = [[] for _ in bounds]
    imported = 0
    for call in calls:
        time = datetime.fromisoformat(call["time"])
        index = sum(time >= bound for bound in bounds) - 1
        if index < 0:
            imported += 1
        else:
            groups[index].append(call)
    return imported, groups


def build(calls, broken, starts, records, turns):
    """One trace per run record. Never raises: unmatched calls are kept as unmapped."""
    try:
        imported, groups = windows(calls, starts)
    except (KeyError, TypeError, ValueError):
        imported, groups = None, [calls] + [[] for _ in starts[1:]]
    traces = []
    for record, group in zip(records, groups, strict=True):
        try:
            questions = [
                None if row.get("error") == SKIPPED else turn["question"]
                for turn, row in zip(turns, record["observations"], strict=True)
            ]
            mapped, unmapped = assign(group, questions)
        except (AttributeError, KeyError, TypeError, ValueError):
            mapped, unmapped = [{"embedding": None, "chat": None} for _ in turns], group
        traces.append(
            {
                "trace_version": VERSION,
                "series": record.get("series"),
                "import_calls": imported,
                "unreadable_lines": broken,
                "turns": [{"id": t["id"], **m} for t, m in zip(turns, mapped, strict=True)],
                "unmapped": unmapped,
            }
        )
    return traces


def problems(trace, documents, every_turn=False):
    """Reasons a trace is incomplete or inconsistent with the uploaded documents."""
    issues = []
    if trace["unreadable_lines"]:
        issues.append(f"{trace['unreadable_lines']} unreadable lines")
    if trace["unmapped"]:
        issues.append(f"{len(trace['unmapped'])} unmapped calls")
    if trace["import_calls"] is None:
        issues.append("unreadable call times")
    missing = [t["id"] for t in trace["turns"] if not t["chat"]]
    if every_turn and missing:
        issues.append(f"no chat call for {len(missing)} turns, first {missing[0]}")
    titles = {
        excerpt.get("document")
        for t in trace["turns"]
        if t["chat"]
        for excerpt in (chat_input(t["chat"]) or {}).get("source_excerpts", [])
    }
    if titles - set(documents):
        issues.append("excerpt titles that are not document ids")
    return issues


def encode(trace):
    return (json.dumps(trace, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode()


def path_for(run: Path):
    return run.with_name("trace-" + run.name.partition("-")[2])


def load(run_path: Path, run):
    """The verified trace of a run, or (None, reason)."""
    if "trace_sha256" not in run:
        return None, "no trace recorded for this run"
    path = path_for(run_path)
    try:
        content = path.read_bytes()
    except OSError:
        return None, f"trace file {path.name} is missing or unreadable"
    if sha256(content).hexdigest() != run["trace_sha256"]:
        return None, f"trace file {path.name} does not match trace_sha256"
    trace = json.loads(content)
    ids = [row["id"] for row in run["observations"]]
    if trace.get("trace_version") != VERSION or [t["id"] for t in trace["turns"]] != ids:
        return None, f"trace file {path.name} does not fit this run"
    return trace, None
