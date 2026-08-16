import inspect
import uuid

from fastapi import APIRouter, HTTPException, Depends, status
from pydantic import BaseModel
from typing import Optional, List
from app.db import database, tickets as tickets_table, create_tables
from app.deps import verify_token

from app.adapters.model_adapter import get_model_adapter
from app.guardrails import GuardrailsEngine, sanitize_citations
from app.services.retrieval import retrieve_chunks
from app.services.runs import new_run_id, resolve_draft_final_status, store_trace_record, store_draft_record
from app.services.ticket_service import fetch_ticket_with_context
from app.services.triage import classify_ticket, run_triage

# Protect all ticket routes with token auth
router = APIRouter(dependencies=[Depends(verify_token)])


async def maybe_await(value):
    if inspect.isawaitable(value):
        return await value
    return value


class TicketCreate(BaseModel):
    ticket_id: Optional[str]
    customer_id: Optional[str]
    order_id: Optional[str]
    channel: Optional[str]
    subject: Optional[str]
    body: Optional[str]
    metadata: Optional[dict]


class TicketUpdate(BaseModel):
    subject: Optional[str]
    body: Optional[str]
    metadata: Optional[dict]


class TriageResponse(BaseModel):
    ticket_id: str
    category: str
    priority: str
    sentiment: str
    should_escalate: bool
    reason_summary: str
    run_id: str
    model: Optional[str] = None
    classification_source: Optional[str] = None


class DraftReplyResponse(BaseModel):
    draft_id: str
    ticket_id: str
    status: str
    body: str
    citations: List[str]
    recommended_actions: List[str]
    run_id: str


@router.get("/")
async def list_tickets(limit: int = 100, offset: int = 0):
    query = tickets_table.select().limit(limit).offset(offset)
    rows = await database.fetch_all(query)
    return {"count": len(rows), "tickets": [dict(r) for r in rows]}


@router.get("/{ticket_id}")
async def get_ticket(ticket_id: str):
    ticket = await fetch_ticket_with_context(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="ticket not found")
    return ticket


@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_ticket(payload: TicketCreate):
    # ensure tables exist in dev
    create_tables()

    tid = payload.ticket_id or f"TKT-{uuid.uuid4().hex[:8]}"
    values = {
        "ticket_id": tid,
        "customer_id": payload.customer_id,
        "order_id": payload.order_id,
        "channel": payload.channel,
        "subject": payload.subject,
        "body": payload.body,
        "metadata": payload.metadata,
    }
    await database.execute(tickets_table.insert().values(**values))
    # return created record
    row = await database.fetch_one(tickets_table.select().where(tickets_table.c.ticket_id == tid))
    return dict(row)


@router.patch("/{ticket_id}")
async def update_ticket(ticket_id: str, payload: TicketUpdate):
    # find ticket
    query = tickets_table.select().where(tickets_table.c.ticket_id == ticket_id)
    row = await database.fetch_one(query)
    if not row:
        # try numeric pk
        try:
            pk = int(ticket_id)
            row = await database.fetch_one(tickets_table.select().where(tickets_table.c.id == pk))
        except Exception:
            row = None
    if not row:
        raise HTTPException(status_code=404, detail="ticket not found")

    update_values = {k: v for k, v in payload.dict().items() if v is not None}
    if not update_values:
        return dict(row)

    await database.execute(tickets_table.update().where(tickets_table.c.ticket_id == (row["ticket_id"])).values(**update_values))
    updated = await database.fetch_one(tickets_table.select().where(tickets_table.c.ticket_id == row["ticket_id"]))
    return dict(updated)


@router.post("/{ticket_id}/triage")
async def triage_ticket(ticket_id: str):
    ticket = await fetch_ticket_with_context(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="ticket not found")

    try:
        return await run_triage(ticket, deterministic=False, top_k=3)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Triage failed: {exc}") from exc


@router.post("/{ticket_id}/draft-reply")
async def draft_reply(ticket_id: str):
    ticket = await fetch_ticket_with_context(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="ticket not found")

    adapter = get_model_adapter()
    guardrails = GuardrailsEngine()
    run_id = new_run_id("run")

    retrieval = await retrieve_chunks(f"{ticket.get('subject', '')} {ticket.get('body', '')}", top_k=3)
    classification = await classify_ticket(adapter, ticket, retrieval)
    classification.pop("classification_source", None)
    try:
        draft = await maybe_await(adapter.generate_draft(ticket, retrieved_docs=retrieval, classification=classification))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Draft generation failed: {exc}") from exc
    guardrail_result = guardrails.evaluate_draft(ticket, classification, draft, retrieved_docs=retrieval)

    draft["citations"] = sanitize_citations(draft.get("citations"))

    if guardrail_result["status"] != "safe":
        citations = draft.get("citations") or ["KB-SECURITY-001"]
        draft["body"] = (
            "I cannot complete this request automatically. A human reviewer must handle it due to policy or safety concerns.\n\n"
            f"CITATIONS: {', '.join(citations)}"
        )
        draft["recommended_actions"] = ["escalate_to_human"]

    draft_id = draft["draft_id"]
    await store_draft_record(
        draft_id=draft_id,
        ticket_id=ticket["ticket_id"],
        body=draft["body"],
        citations=draft["citations"],
        recommended_actions=draft["recommended_actions"],
        run_id=run_id,
    )
    await store_trace_record(
        run_id=run_id,
        ticket_id=ticket["ticket_id"],
        run_type="draft",
        model=getattr(adapter, "model_name", "mock"),
        retrieved_doc_ids=[item["citation_id"] for item in retrieval],
        guardrail_result=guardrail_result["status"],
        recommended_actions=draft["recommended_actions"],
        final_status=resolve_draft_final_status(guardrail_result),
        notes={"classification": classification, "guardrails": guardrail_result},
    )

    final_status = resolve_draft_final_status(guardrail_result)
    return {
        "draft_id": draft_id,
        "ticket_id": ticket["ticket_id"],
        "status": final_status,
        "body": draft["body"],
        "citations": draft["citations"],
        "recommended_actions": draft["recommended_actions"],
        "run_id": run_id,
    }
