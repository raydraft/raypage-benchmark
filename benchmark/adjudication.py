"""Persistent human verdicts, bound to one case definition and one normalized response."""

import csv
import json
import re
from hashlib import sha256
from pathlib import Path

from .scoring import normalize

FILE = Path(__file__).with_name("adjudications.tsv")
COLUMNS = ["key", "case", "verdict", "note"]
ANSWERS = {"single", "multi", "conflict", "manual"}
VERDICTS = {
    "correct": ANSWERS,
    "incorrect": ANSWERS | {"partial", "unknown"},
    "incomplete": ANSWERS | {"partial"},
    "correct_partial": {"partial"},
    "justified_uncertainty": {"unknown"},
}
CONFIRMS = {"correct", "correct_partial"}


def key(case, question, ref, answer):
    """SHA-256 over the case reference and the normalized answer. Stores no answer text."""
    record = {
        "case": case,
        "question": question,
        "kind": ref["kind"],
        "expected": ref["expected"],
        "criterion": ref.get("criterion", ""),
        "answer": normalize(answer),
    }
    text = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(text.encode()).hexdigest()


def read(source):
    """Entries from a TSV path or an iterable of mappings."""
    if not isinstance(source, (str, Path)):
        return [dict(entry) for entry in source]
    with Path(source).open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, delimiter="\t")
        if reader.fieldnames != COLUMNS:
            raise ValueError(f"Adjudication columns must be {', '.join(COLUMNS)}")
        return list(reader)


def index(source, kinds):
    """Validate decided entries and return them by key. Entries for other runs stay unused."""
    entries = {}
    for entry in read(source):
        entry = {column: (entry.get(column) or "").strip() for column in COLUMNS}
        name, verdict = entry["key"], entry["verdict"]
        if not re.fullmatch(r"[0-9a-f]{64}", name):
            raise ValueError(f"Invalid adjudication key {name!r}")
        if not verdict:
            continue  # Pasted from `adjudicate`, not decided yet.
        if verdict not in VERDICTS:
            raise ValueError(f"Unknown verdict {verdict!r} for {entry['case']}")
        kind = kinds.get(entry["case"])
        if kind and kind not in VERDICTS[verdict]:
            raise ValueError(f"Verdict {verdict} does not apply to {kind} case {entry['case']}")
        previous = entries.setdefault(name, entry)
        if (previous["case"], previous["verdict"]) != (entry["case"], verdict):
            raise ValueError(f"Conflicting adjudications for key {name}")
    return entries


def undecided(d):
    """A returned response still open for a content or coverage decision."""
    return (
        not d["error"]
        and not d["refusal"]
        and not d["adjudicated"]
        and (d["outcome"] == "manual" or bool(d["coverage_open"]))
    )


def digest(applied):
    """Hash only the applied entries, so unrelated entries leave a stored comparison unchanged."""
    rows = sorted([e[c] for c in COLUMNS] for e in applied)
    return sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()
