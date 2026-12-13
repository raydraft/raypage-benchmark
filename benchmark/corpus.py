"""Build a portable archive, a turn schedule and isolated reference records."""

import csv
import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from .archive import documents
from .render import render

SEED = 20261213
FOLLOW_UPS = {"C06", "C13", "T02", "W12", "E02", "E04", "E06", "E14"}


@dataclass(frozen=True)
class Case:
    id: str
    kind: str
    evidence: tuple[str, ...]
    expected: tuple[str, ...]
    question: str


def cases():
    with Path(__file__).with_name("questions.tsv").open(encoding="utf-8", newline="") as stream:
        return [
            Case(
                row["id"],
                row["kind"],
                tuple(row["evidence"].split()),
                tuple(filter(None, row["expected"].split("|"))),
                row["question"],
            )
            for row in csv.DictReader(stream, delimiter="\t")
        ]


def serialize(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"


def generate(root: Path, seed: int = SEED):
    docs = documents()
    archive = root / "archive"
    root.mkdir(parents=True, exist_ok=False)
    archive.mkdir()
    schedule = []
    references = {}
    entries = []
    mapping = {}
    sources = {}
    for key, doc in docs.items():
        identity = f"{seed}/{key}"
        name = sha256(identity.encode()).hexdigest()[:16]
        mapping[key] = name
        content, transcript, profile = render(doc, identity)
        sources[name] = {
            "issuer": doc.issuer,
            "date": doc.date,
            "subject": doc.subject,
            "scan": doc.scan,
            "pages": transcript,
            "profile": profile,
        }
        (archive / f"{name}.pdf").write_bytes(content)
        entries.append({"id": name, "sha256": sha256(content).hexdigest(), "pages": len(doc.pages)})
    entries.sort(key=lambda d: d["id"])
    for case in cases():
        turn = {
            "id": case.id,
            "question": case.question,
            "account": "member" if case.id == "C02" else "owner",
            "follow_up": case.id in FOLLOW_UPS,
        }
        schedule.append(turn)
        refs = []
        for item in case.evidence:
            key, _, page = item.partition(":")
            refs.append([mapping[key], int(page or 1)])
        references[case.id] = {"expected": case.expected, "kind": case.kind, "evidence": refs}
    reference = {"cases": references, "documents": sources}
    labels = serialize(reference)
    (root / "references.json").write_text(labels, encoding="utf-8", newline="\n")
    manifest = {
        "version": 3,
        "seed": seed,
        "documents": entries,
        "turns": schedule,
        "references_sha256": sha256(labels.encode()).hexdigest(),
    }
    (root / "manifest.json").write_text(serialize(manifest), encoding="utf-8", newline="\n")
    (root / "LICENSE.txt").write_text(
        "Bergmann synthetic archive by raydraft, CC BY 4.0\nhttps://creativecommons.org/licenses/by/4.0/\n",
        encoding="utf-8",
    )
