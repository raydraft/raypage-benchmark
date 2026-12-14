"""Local command line interface."""

import argparse
import json
import sys
from pathlib import Path

from .corpus import SEED, generate_version
from .publish import publish
from .report import report
from .scoring import score
from .stack import APP, run
from .validation import validate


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
    live = commands.add_parser("live", help="Run Raypage with paid Hetzner inference")
    live.add_argument("directory", type=Path)
    evaluate = commands.add_parser("score", help="Score an existing live observation file offline")
    evaluate.add_argument("observations", type=Path)
    view = commands.add_parser(
        "report", help="Summarize a live JSON file or the latest live run offline"
    )
    view.add_argument("path", type=Path)
    export = commands.add_parser(
        "publish", help="Export live metrics locally and update the README comparison"
    )
    export.add_argument("path", type=Path, help="Live JSON file or dataset directory")
    args = parser.parse_args()
    if args.command == "generate":
        try:
            directory = generate_version(args.parent, args.seed, suite=args.suite)
        except ValueError as exc:
            parser.error(str(exc))
        print(directory / "manifest.json")
    elif args.command == "validate":
        raise SystemExit(validate(args.image))
    elif args.command == "score":
        print(
            json.dumps(
                score(args.observations.parent, args.observations), ensure_ascii=False, indent=2
            )
        )
    elif args.command == "report":
        print(report(args.path))
    elif args.command == "publish":
        try:
            print(publish(args.path))
        except (ValueError, KeyError, TypeError, OSError) as exc:
            parser.error(f"Cannot export result: {exc}")
    else:
        output = run(args.directory, live=args.command == "live")
        print(output, flush=True)
        if args.command == "live":
            print(report(output), file=sys.stderr)


if __name__ == "__main__":
    main()
