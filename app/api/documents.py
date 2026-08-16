from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import List, Optional
from pathlib import Path

from app.db import database, documents, chunks, create_tables
from app.deps import verify_token
from app.services.chunking import chunk_text
from app.services.retrieval import retrieve_chunks

router = APIRouter()


class DocumentIn(BaseModel):
    doc_id: str
    title: Optional[str]
    content: str
    source_path: Optional[str]


@router.post("/ingest", dependencies=[Depends(verify_token)])
async def ingest_documents(payload: List[DocumentIn] = None):
    """Ingest provided documents or ingest all files under `data/knowledge_base` when payload is empty."""
    docs_to_ingest = []
    if not payload:
        # scan data/knowledge_base
        root = Path(__file__).resolve().parents[2]
        kb_dir = root / "data" / "knowledge_base"
        if not kb_dir.exists():
            raise HTTPException(status_code=400, detail="knowledge_base folder not found")
        for md in kb_dir.glob("*.md"):
            content = md.read_text(encoding="utf-8")
            doc_id = md.stem.upper().replace(" ", "-")
            docs_to_ingest.append({"doc_id": doc_id, "title": md.name, "content": content, "source_path": str(md)})
    else:
        for d in payload:
            docs_to_ingest.append(d.dict())

    # ensure tables exist
    create_tables()

    async with database.transaction():
        for d in docs_to_ingest:
            await database.execute(chunks.delete().where(chunks.c.doc_id == d["doc_id"]))
            await database.execute(documents.delete().where(documents.c.doc_id == d["doc_id"]))
            await database.execute(documents.insert().values(doc_id=d["doc_id"], title=d.get("title"), content=d["content"], source_path=d.get("source_path")))
            for i, p in enumerate(chunk_text(d["content"])):
                chunk_id = f"{d['doc_id']}-chunk-{i}"
                await database.execute(chunks.insert().values(chunk_id=chunk_id, doc_id=d["doc_id"], text=p))

    return {"ingested": len(docs_to_ingest), "document_ids": [d["doc_id"] for d in docs_to_ingest]}


@router.get("/search")
async def search_documents(q: str):
    if not q:
        raise HTTPException(status_code=400, detail="query param q is required")
    results = await retrieve_chunks(q, top_k=20)
    return {"query": q, "results": results}
