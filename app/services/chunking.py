from __future__ import annotations

import re
from pathlib import Path
from textwrap import wrap
from typing import Iterable


DOC_ID_PATTERN = re.compile(r"^\s*Doc ID:\s*(KB-[A-Z0-9-]+)\s*$", re.IGNORECASE | re.MULTILINE)


def extract_doc_id(text: str, fallback_source_name: str | None = None) -> str:
    match = DOC_ID_PATTERN.search(text)
    if match:
        return match.group(1).strip().upper()
    if fallback_source_name:
        return normalize_doc_id(fallback_source_name)
    return normalize_doc_id("DOC")


def normalize_doc_id(source_name: str) -> str:
    """Convert a filename or raw identifier into the public KB citation form."""
    stem = Path(str(source_name)).stem
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", stem).strip("-").upper()
    if not cleaned:
        cleaned = "DOC"
    if not cleaned.startswith("KB-"):
        cleaned = f"KB-{cleaned}"
    return cleaned


def chunk_text(text: str, max_chars: int = 900) -> list[str]:
    """Chunk markdown/plaintext by paragraphs and wrap long paragraphs deterministically."""
    paragraphs = [paragraph.strip() for paragraph in text.split("\n\n") if paragraph.strip()]
    if not paragraphs:
        stripped = text.strip()
        return [stripped] if stripped else []

    chunks: list[str] = []
    current = ""

    def flush_current() -> None:
        nonlocal current
        if current.strip():
            chunks.append(current.strip())
        current = ""

    for paragraph in paragraphs:
        if len(paragraph) <= max_chars:
            candidate = paragraph if not current else f"{current}\n\n{paragraph}"
            if len(candidate) <= max_chars:
                current = candidate
                continue
            flush_current()
            current = paragraph
            continue

        flush_current()
        wrapped = wrap(
            paragraph,
            width=max_chars,
            break_long_words=False,
            break_on_hyphens=False,
        )
        if wrapped:
            chunks.extend(piece.strip() for piece in wrapped if piece.strip())

    flush_current()
    return chunks


def iter_knowledge_base_documents(root: Path) -> Iterable[dict]:
    """Yield normalized knowledge base document dictionaries from the repo tree."""
    kb_dir = root / "data" / "knowledge_base"
    if not kb_dir.exists():
        return []

    documents: list[dict] = []
    for markdown_path in sorted(kb_dir.glob("*.md")):
        content = markdown_path.read_text(encoding="utf-8")
        documents.append(
            {
                "doc_id": extract_doc_id(content, markdown_path.stem),
                "title": markdown_path.name,
                "content": content,
                "source_path": str(markdown_path),
                "chunks": chunk_text(content),
            }
        )
    return documents
