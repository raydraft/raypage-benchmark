"""Local command line interface."""

import argparse
import json
import sys
from pathlib import Path

from . import profile as profiles
from .comparison import compare_runs
from .corpus import SEED, generate_version
from .diagnostics import diagnose
from .publish import publish
from .report import report as legacy_report
from .rescore import adjudicate, compare
from .rescore import rescore as report
from .scoring import live_path, score
from .stack import APP, run
from .validation import validate

EXPECTED = (ValueError, KeyError, TypeError, OSError)
FAILURES = {
    "score": "Cannot score run",
    "report": "Cannot build report",
    "rescore": "Cannot rescore run",
    "adjudicate": "Cannot list open turns",
    "publish": "Cannot export result",
    "compare": "Cannot compare runs",
    "diagnose": "Cannot diagnose run",
}


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def outcome(args):
    """Output of an offline command. Expected problems raise one of EXPECTED."""
    if args.command == "score":
        path = live_path(args.observations)
        result = score(path.parent, path) if args.scoring_version == 1 else compare(path)[0]
        return json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True)
    if args.command == "report" and args.scoring_version == 1:
        return legacy_report(args.path)
    if args.command in ("report", "rescore"):
        return report(args.path, replace=args.replace)
    if args.command == "adjudicate":
        return adjudicate(args.path)
    if args.command == "publish":
        return "\n".join(map(str, publish(args.path, replace=args.replace)))
    if args.command == "diagnose":
        return diagnose(args.path, as_json=args.json)
    return compare_runs(args.paths, as_json=args.json)


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate document AI on synthetic German records."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("generate", help="Create a new archive and reference data")
    build.add_argument(
        "parent",
        type=Path,
        nargs="?",
        default=Path("runs"),
        help="Parent directory for v1, v2, ... (default: runs)",
    )
    build.add_argument("--seed", type=int, default=SEED)
    build.add_argument(
        "--suite",
        choices=("extended", "pilot", "household"),
        default="household",
        help="Use 140 turns with 59 documents (household, default) or 40 (extended), or the original 80 turns (pilot)",
    )
    offline = commands.add_parser("check", help="Test Raypage with a local protocol fixture")
    offline.add_argument("directory", type=Path)
    test = commands.add_parser("validate", help="Replay answer validation cases in isolated Docker")
    test.add_argument(
        "--image", default=APP, help="Local Raypage image to test instead of the baseline"
    )
    live = commands.add_parser("live", help="Run Raypage with paid inference")
    live.add_argument("directory", type=Path)
    live.add_argument(
        "--profile",
        default=profiles.DEFAULT,
        help=f"Shipped model profile name or TOML path (default: {profiles.DEFAULT})",
    )
    for command in (offline, live):
        command.add_argument("--image", default=APP, help="Raypage image (default: pinned)")
        command.add_argument(
            "--repeats", type=positive, default=1, help="Question passes over one import"
        )
        command.add_argument(
            "--trace",
            action="store_true",
            help="Record model requests and responses in private trace-*.json files",
        )
    evaluate = commands.add_parser("score", help="Score an existing live observation file offline")
    evaluate.add_argument("observations", type=Path)
    view = commands.add_parser(
        "report", help="Summarize a live JSON file or the latest live run offline"
    )
    view.add_argument("path", type=Path)
    export = commands.add_parser(
        "publish", help="Export aggregate scoring 1 and 2 results and update the README table"
    )
    export.add_argument("path", type=Path, help="Live JSON file or dataset directory")
    replay = commands.add_parser(
        "rescore", help="Write an offline scoring 1 vs 2 comparison and report"
    )
    replay.add_argument("path", type=Path)
    judged = commands.add_parser(
        "adjudicate", help="Print TSV lines for open turns to add to benchmark/adjudications.tsv"
    )
    judged.add_argument("path", type=Path)
    stats = commands.add_parser(
        "compare", help="Compare live runs and configurations statistically, offline"
    )
    stats.add_argument("paths", type=Path, nargs="+", help="Live JSON files or dataset directories")
    stats.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    diagnosis = commands.add_parser(
        "diagnose", help="Attribute failed turns to retrieval, model or validator, offline"
    )
    diagnosis.add_argument("path", type=Path, help="Live JSON file or dataset directory")
    diagnosis.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    for command in (evaluate, view):
        command.add_argument("--scoring-version", type=int, choices=(1, 2), default=2)
    for command in (view, replay, export):
        command.add_argument(
            "--replace",
            action="store_true",
            help="Overwrite different stored scoring-2 files. The scoring-1 result is never replaced.",
        )
    args = parser.parse_args()
    if args.command == "generate":
        try:
            directory = generate_version(args.parent, args.seed, suite=args.suite)
        except ValueError as exc:
            parser.error(str(exc))
        print(directory / "manifest.json")
    elif args.command == "validate":
        raise SystemExit(validate(args.image))
    elif args.command in FAILURES:
        try:
            print(outcome(args))
        except EXPECTED as exc:
            parser.error(f"{FAILURES[args.command]}: {exc}")
    else:
        live = args.command == "live"
        try:
            profile = profiles.load(args.profile) if live else None
        except ValueError as exc:
            parser.error(str(exc))
        options = {"profile": profile, "image": args.image, "repeats": args.repeats}
        options["trace"] = args.trace
        try:
            outputs = run(args.directory, live=live, **options)
        except ValueError as exc:
            parser.error(str(exc))
        for output in outputs:
            print(output, flush=True)
            if live:
                print(report(output), file=sys.stderr)


if __name__ == "__main__":
    main()
