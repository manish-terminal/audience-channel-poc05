"""CLI: `audience run` and `audience validate`. Exit codes: 0 ok, 1 failed, 2 invalid input."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from audience.pipeline import PipelineError, run_pipeline
from audience.schemas import Envelope


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="audience", description="POC 05 audience & channel research")
    sub = p.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="run the pipeline on an input file")
    run.add_argument("--input", required=True, type=Path)
    run.add_argument("--out", default=Path("outputs"), type=Path)
    run.add_argument("--adapters", default="manual,hn",
                     help="comma-separated: manual,hn,search,youtube")
    run.add_argument("--max-queries", type=int, default=20)
    run.add_argument("--max-requests", type=int, default=40)
    run.add_argument("--cache-dir", type=Path, default=Path(".cache/http"))

    val = sub.add_parser("validate", help="validate a report.json against the envelope contract")
    val.add_argument("report", type=Path)

    args = p.parse_args(argv)

    if args.cmd == "run":
        try:
            result = run_pipeline(
                input_path=args.input,
                out_root=args.out,
                adapters=[a.strip() for a in args.adapters.split(",") if a.strip()],
                max_queries=args.max_queries,
                max_requests=args.max_requests,
                cache_dir=args.cache_dir,
            )
        except PipelineError as e:
            print(f"error: {e}", file=sys.stderr)
            return e.exit_code
        for m in result.messages:
            print(m)
        return result.exit_code

    if args.cmd == "validate":
        try:
            Envelope.model_validate_json(args.report.read_text(encoding="utf-8"))
        except FileNotFoundError:
            print(f"error: not found: {args.report}", file=sys.stderr)
            return 2
        except (ValidationError, json.JSONDecodeError) as e:
            print(f"invalid: {e}", file=sys.stderr)
            return 1
        print("valid")
        return 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
