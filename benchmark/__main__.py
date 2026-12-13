"""Local command line interface."""

import argparse
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .corpus import SEED, generate
from .scoring import score
from .stack import run


def positive_amount(value):
    try:
        price = Decimal(value)
    except InvalidOperation as exc:
        raise argparse.ArgumentTypeError("Expected a decimal amount") from exc
    if not price.is_finite() or price <= 0:
        raise argparse.ArgumentTypeError("Expected a positive amount")
    return str(price)


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate document AI on synthetic German records."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("generate", help="Create a new archive and reference data")
    build.add_argument("directory", type=Path)
    build.add_argument("--seed", type=int, default=SEED)
    offline = commands.add_parser("check", help="Test Raypage with a local protocol fixture")
    offline.add_argument("directory", type=Path)
    live = commands.add_parser("live", help="Run Raypage with paid Hetzner inference")
    live.add_argument("directory", type=Path)
    live.add_argument(
        "--estimate-eur",
        type=positive_amount,
        required=True,
        help="Estimated total at current rates including embeddings",
    )
    evaluate = commands.add_parser("score", help="Score an existing live observation file offline")
    evaluate.add_argument("observations", type=Path)
    args = parser.parse_args()
    if args.command == "generate":
        generate(args.directory, args.seed)
        print(args.directory / "manifest.json")
    elif args.command == "score":
        print(
            json.dumps(
                score(args.observations.parent, args.observations), ensure_ascii=False, indent=2
            )
        )
    else:
        print(run(args.directory, estimate_eur=getattr(args, "estimate_eur", None)))


if __name__ == "__main__":
    main()
