#!/usr/bin/env python3
"""Chunk the knowledge base documents for retrieval development.

This script prints a JSONL stream of chunked KB documents to stdout or writes it to --output.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Ensure direct execution from the repo root can import `app`.
sys.path.append(str(Path(__file__).resolve().parents[1]))

from app.services.chunking import iter_knowledge_base_documents


ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description="Chunk the knowledge base into JSONL records.")
    parser.add_argument("--output", help="Optional output path for JSONL chunks.")
    args = parser.parse_args()

    documents = list(iter_knowledge_base_documents(ROOT))
    lines: list[str] = []
    for document in documents:
        for index, chunk in enumerate(document["chunks"]):
            lines.append(
                json.dumps(
                    {
                        "doc_id": document["doc_id"],
                        "title": document["title"],
                        "chunk_index": index,
                        "chunk_text": chunk,
                        "source_path": document["source_path"],
                    },
                    ensure_ascii=True,
                )
            )

    output = "\n".join(lines)
    if args.output:
        Path(args.output).write_text(output + ("\n" if output else ""), encoding="utf-8")
    else:
        print(output)

    print(f"Chunked {len(documents)} documents into {len(lines)} chunks.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
