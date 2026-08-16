#!/usr/bin/env python3
"""Run the TrustDesk eval cases deterministically and emit a JSON report."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT))
load_dotenv(ROOT / ".env")

from app.db import database
from app.services.evals import run_eval_cases, store_eval_run


async def main() -> int:
    parser = argparse.ArgumentParser(description="Run TrustDesk eval cases.")
    parser.add_argument("--cases", default=str(ROOT / "data" / "eval_cases.jsonl"))
    parser.add_argument("--deterministic", action="store_true", default=False)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--output", default=None, help="Optional output path for the JSON report.")
    args = parser.parse_args()

    await database.connect()
    try:
        report = await run_eval_cases(cases_path=args.cases, deterministic=args.deterministic, limit=args.limit)
        await store_eval_run(
            eval_run_id=report["summary"]["eval_run_id"],
            parameters={"cases": args.cases, "deterministic": args.deterministic, "limit": args.limit},
            summary=report["summary"],
            case_results=report["cases"],
        )

        output_text = json.dumps(report, indent=2, ensure_ascii=True)
        if args.output:
            Path(args.output).write_text(output_text + "\n", encoding="utf-8")
        print(output_text)
        return 0
    finally:
        await database.disconnect()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
