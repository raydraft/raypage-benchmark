"""Resolve the scoring-2 overlay only against the original, validated case definitions."""

from hashlib import sha256
from pathlib import Path

from .corpus import cases, rows

HERE = Path(__file__).parent
OVERLAY = "rubric_v2.tsv"


def digest(name):
    return sha256((HERE / name).read_bytes()).hexdigest()


def location(seed, source, documents):
    key, _, page = source.partition(":")
    doc = sha256(f"{seed}/{key}".encode()).hexdigest()[:16]
    page = int(page or 1)
    if doc not in documents or not 1 <= page <= len(documents[doc]["pages"]):
        raise ValueError(f"Unknown evidence location {source}")
    return [doc, page]


def resolve(spec, refs):
    suite = spec.get("suite", "pilot")
    definitions = cases(suite)
    rules = {}
    for entry in rows(OVERLAY):
        for key in entry["cases"].split():
            if key in rules:
                raise ValueError(f"Duplicate scoring rule for {key}")
            rules[key] = {k: v or "" for k, v in entry.items()}

    if set(rules) != {case.id for case in cases("household") if not case.variant_of}:
        raise ValueError("Incomplete or unexpected scoring-2 overlay cases")

    def evidence(items):
        return [location(spec["seed"], item, refs["documents"]) for item in items]

    if set(refs["cases"]) != {case.id for case in definitions}:
        raise ValueError("Incompatible scoring-2 case set")
    result = {}
    for case, turn in zip(definitions, spec["turns"], strict=True):
        ref = refs["cases"][case.id]
        base = {
            "expected": list(case.expected),
            "kind": case.kind,
            "evidence": evidence(case.evidence),
        }
        if case.variant_of:
            base["variant_of"] = case.variant_of
        if case.criterion:
            base["criterion"] = case.criterion
        if (
            ref != base
            or case.id != turn["id"]
            or case.question != turn["question"]
            or case.dialogue != turn.get("dialogue", "")
        ):
            raise ValueError(f"Incompatible scoring-2 reference {case.id}")
        rule = rules[case.variant_of or case.id]
        facts = rule["facts"].split()
        calc = int(rule["calculation"] or 0)
        if len(facts) != len(case.expected) or not 0 <= calc <= len(facts):
            raise ValueError(f"Incorrect number of fact bindings for {case.id}")
        alternatives = [
            evidence(group.split()) for group in rule["alternatives"].split("|") if group
        ]
        result[case.id] = {
            **ref,
            "facts": facts,
            "calculation": calc,
            "boundary": rule["boundary"],
            "events": rule["events"].split(),
            "alternatives": alternatives,
            "states": rule["states"].split(),
        }
    for case in definitions:
        rule = rules[case.variant_of or case.id]
        if rule["anchor"]:
            if rule["anchor"] not in result or not result[rule["anchor"]]["expected"]:
                raise ValueError(f"Unknown or empty anchor for {case.id}")
            anchor = result[rule["anchor"]]
            result[case.id]["anchor"] = anchor
            result[case.id]["evidence"] = anchor["evidence"]
    return result


def provenance(path, spec, run):
    files = (
        "scoring.py",
        "values.py",
        "rubric.py",
        "judgments.py",
        "analysis.py",
        "rescore.py",
        "adjudication.py",
        "questions.tsv",
        "variants.tsv",
        "dialogues.tsv",
        "corpus.py",
    )
    hashes = "".join(digest(name) for name in files)
    return {
        "scoring_version": 2,
        "reference_version": 2,
        "run_sha256": sha256(path.read_bytes()).hexdigest(),
        "manifest_sha256": run["manifest_sha256"],
        "references_sha256": spec["references_sha256"],
        "overlay_sha256": digest(OVERLAY),
        "rules_sha256": sha256(hashes.encode()).hexdigest(),
    }
