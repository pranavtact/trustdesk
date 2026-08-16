#!/usr/bin/env python3
"""Smoke test for Phase 2 retrieval and mock adapter behavior."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

# Ensure direct execution from the repo root can import `app`.
sys.path.append(str(Path(__file__).resolve().parents[1]))

from app.adapters.model_adapter import MockModelAdapter
from app.db import database, tickets
from app.services.retrieval import build_retrieval_context


ROOT = Path(__file__).resolve().parents[1]


async def main() -> int:
    await database.connect()
    try:
        ticket = await database.fetch_one(tickets.select().where(tickets.c.ticket_id == "tkt_9001"))
        if ticket is None:
            raise RuntimeError("tkt_9001 was not found in the tickets table")

        ticket_dict = dict(ticket)
        retrieval = await build_retrieval_context(f"{ticket_dict.get('subject', '')} {ticket_dict.get('body', '')}")
        adapter = MockModelAdapter()
        run = await adapter.run_chain(ticket_dict, top_k=3)

        print(json.dumps({"retrieval": retrieval, "run": run}, indent=2, ensure_ascii=True))
        return 0
    finally:
        await database.disconnect()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
