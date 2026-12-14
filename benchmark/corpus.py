"""Build a portable archive, a turn schedule and isolated reference records."""

import csv
import json
import re
from dataclasses import dataclass, replace
from errno import EEXIST, ENOTEMPTY
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .archive import documents
from .household import household_documents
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
    variant_of: str = ""
    criterion: str = ""
    dialogue: str = ""


def rows(filename):
    with Path(__file__).with_name(filename).open(encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream, delimiter="\t")


def read_case(row, dialogue=""):
    return Case(
        row["id"],
        row["kind"],
        tuple(row["evidence"].split()),
        tuple(filter(None, row["expected"].split("|"))),
        row["question"],
        criterion=row.get("criterion", ""),
        dialogue=dialogue,
    )


def cases(suite="pilot"):
    pilot = {r["id"]: read_case(r) for r in rows("questions.tsv")}
    result = list(pilot.values())
    if suite in ("extended", "household"):
        for row in rows("variants.tsv"):
            original = pilot[row["variant_of"]]
            result.append(
                replace(original, id=row["id"], question=row["question"], variant_of=original.id)
            )
        for row in rows("dialogues.tsv"):
            result.append(read_case(row, dialogue=row["id"].split(".")[0]))
    elif suite != "pilot":
        raise ValueError(f"Unknown suite {suite}")
    return result


def serialize(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"


def generate_version(parent: Path, seed: int = SEED, *, suite="household") -> Path:
    """Publish a complete dataset under the next local version number."""
    if (parent / "manifest.json").is_file():
        raise ValueError(f"{parent} is a dataset. Use its parent directory for new versions.")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as work:
        staged = Path(work) / "dataset"
        generate(staged, seed, suite=suite)
        while True:
            numbers = (
                int(p.name[1:]) for p in parent.iterdir() if re.fullmatch(r"v[1-9][0-9]*", p.name)
            )
            target = parent / f"v{max(numbers, default=0) + 1}"
            try:
                staged.rename(target)
            except OSError as exc:
                # Another generator may have published this version first.
                if exc.errno not in (EEXIST, ENOTEMPTY):
                    raise
            else:
                return target


def generate(root: Path, seed: int = SEED, *, suite="pilot"):
    docs = documents()
    if suite == "household":
        docs.update(household_documents())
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
    for case in cases(suite):
        turn = {
            "id": case.id,
            "question": case.question,
            "account": "member" if case.id == "C02" else "owner",
            "follow_up": case.id in FOLLOW_UPS,
        }
        if case.dialogue:
            turn["dialogue"] = case.dialogue
            turn["follow_up"] = bool(schedule and schedule[-1].get("dialogue") == case.dialogue)
        schedule.append(turn)
        refs = []
        for item in case.evidence:
            key, _, page = item.partition(":")
            refs.append([mapping[key], int(page or 1)])
        references[case.id] = {"expected": case.expected, "kind": case.kind, "evidence": refs}
        if case.variant_of:
            references[case.id]["variant_of"] = case.variant_of
        if case.criterion:
            references[case.id]["criterion"] = case.criterion
    reference = {"cases": references, "documents": sources}
    labels = serialize(reference)
    (root / "references.json").write_text(labels, encoding="utf-8", newline="\n")
    manifest = {
        "version": 3 if suite == "pilot" else 4,
        "seed": seed,
        "documents": entries,
        "turns": schedule,
        "references_sha256": sha256(labels.encode()).hexdigest(),
    }
    if suite != "pilot":
        manifest["suite"] = suite
    (root / "manifest.json").write_text(serialize(manifest), encoding="utf-8", newline="\n")
    (root / "LICENSE.txt").write_text(
        "Bergmann synthetic archive by raydraft, CC BY 4.0\nhttps://creativecommons.org/licenses/by/4.0/\n",
        encoding="utf-8",
    )
