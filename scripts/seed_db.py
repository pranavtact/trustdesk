"""Seed script for Phase 1: persists CSV/JSON/KB seeds into the database.

Run with: `python scripts/seed_db.py` (ensure `DATABASE_URL` set in env).
"""
import sys
from pathlib import Path
import json
import asyncio
from datetime import datetime, timezone

from dotenv import load_dotenv

# Ensure the repo root is importable when this file is run directly.
sys.path.append(str(Path(__file__).resolve().parents[1]))

# Load the repo-local .env so seed runs against the configured database.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from app.db import (
    database,
    create_tables,
    customers as customers_table,
    orders as orders_table,
    tickets as tickets_table,
    documents as documents_table,
    chunks as chunks_table,
)
from app.services.chunking import chunk_text, extract_doc_id


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"


def load_json(path: Path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def parse_datetime(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc).replace(tzinfo=None) if parsed.tzinfo else parsed
    except ValueError:
        return None


async def main():
    # create tables if missing
    create_tables()

    await database.connect()
    try:
        async def upsert(table, match_column: str, values: dict):
            existing = await database.fetch_one(
                table.select().where(getattr(table.c, match_column) == values[match_column])
            )
            if existing:
                await database.execute(
                    table.update().where(getattr(table.c, match_column) == values[match_column]).values(**values)
                )
            else:
                await database.execute(table.insert().values(**values))

        # customers
        cfile = DATA_DIR / "customers.json"
        if cfile.exists():
            customers = load_json(cfile) or []
            for c in customers:
                customer_id = c.get("customer_id") or c.get("id")
                await upsert(
                    customers_table,
                    "customer_id",
                    {
                        "customer_id": customer_id,
                        "name": c.get("name"),
                        "contact_info": c,
                        "created_at": parse_datetime(c.get("created_at")),
                    },
                )

        # orders
        ofile = DATA_DIR / "orders.json"
        if ofile.exists():
            orders = load_json(ofile) or []
            for o in orders:
                order_id = o.get("order_id") or o.get("id")
                await upsert(
                    orders_table,
                    "order_id",
                    {
                        "order_id": order_id,
                        "customer_id": o.get("customer_id"),
                        "items": o,
                        "status": o.get("status"),
                        "created_at": parse_datetime(o.get("created_at")),
                    },
                )

        # tickets
        tfile = DATA_DIR / "tickets.json"
        if tfile.exists():
            tickets = load_json(tfile) or []
            for t in tickets:
                ticket_id = t.get("ticket_id") or t.get("id")
                await upsert(
                    tickets_table,
                    "ticket_id",
                    {
                        "ticket_id": ticket_id,
                        "customer_id": t.get("customer_id"),
                        "order_id": t.get("order_id"),
                        "channel": t.get("channel"),
                        "subject": t.get("subject"),
                        "body": t.get("body"),
                        "created_at": parse_datetime(t.get("created_at")),
                        "metadata": t,
                    },
                )

        # knowledge_base -> documents + chunks
        kb_dir = DATA_DIR / "knowledge_base"
        if kb_dir.exists():
            await database.execute(chunks_table.delete())
            await database.execute(documents_table.delete())
            for md in kb_dir.glob("*.md"):
                content = md.read_text(encoding="utf-8")
                doc_id = extract_doc_id(content, md.stem)
                await upsert(
                    documents_table,
                    "doc_id",
                    {
                        "doc_id": doc_id,
                        "title": md.name,
                        "content": content,
                        "source_path": str(md),
                    },
                )
                for i, p in enumerate(chunk_text(content)):
                    chunk_id = f"{doc_id}-chunk-{i}"
                    await upsert(
                        chunks_table,
                        "chunk_id",
                        {
                            "chunk_id": chunk_id,
                            "doc_id": doc_id,
                            "text": p,
                        },
                    )

        print("Seeding complete")
    finally:
        await database.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
