from __future__ import annotations

import inspect

from app.adapters.model_adapter import get_model_adapter
from app.db import database, tickets
from app.guardrails import GuardrailsEngine
from app.services.retrieval import retrieve_chunks
from app.services.runs import new_run_id, now_iso, resolve_triage_final_status, store_trace_record


async def maybe_await(value):
    if inspect.isawaitable(value):
        return await value
    return value


async def classify_ticket(adapter, ticket: dict, retrieved_docs: list[dict]) -> dict:
    result = adapter.classify_ticket(ticket, retrieved_docs=retrieved_docs)
    return await maybe_await(result)


async def store_ticket_triage(ticket_id: str, triage_result: dict) -> None:
    row = await database.fetch_one(tickets.select().where(tickets.c.ticket_id == ticket_id))
    if row is None:
        return

    metadata = dict(row["metadata"] or {})
    metadata["triage"] = triage_result
    await database.execute(
        tickets.update().where(tickets.c.ticket_id == ticket_id).values(metadata=metadata)
    )


async def run_triage(ticket: dict, *, deterministic: bool = False, top_k: int = 3) -> dict:
    adapter = get_model_adapter(deterministic=deterministic)
    guardrails = GuardrailsEngine()
    run_id = new_run_id("run")

    query_text = f"{ticket.get('subject', '')} {ticket.get('body', '')}"
    retrieval = await retrieve_chunks(query_text, top_k=top_k)
    classification = await classify_ticket(adapter, ticket, retrieval)
    classification_source = classification.pop("classification_source", "unknown")
    guardrail_result = guardrails.evaluate_triage(ticket, classification, retrieved_docs=retrieval)
    sentiment = await maybe_await(adapter.detect_sentiment(ticket))
    reason_summary = (
        guardrail_result["reason_summary"]
        if guardrail_result["status"] != "safe"
        else classification["rationale"]
    )

    triage_record = {
        "category": classification["category"],
        "priority": classification["priority"],
        "sentiment": sentiment,
        "should_escalate": guardrail_result["should_escalate"],
        "reason_summary": reason_summary,
        "run_id": run_id,
        "triaged_at": now_iso(),
        "guardrail_status": guardrail_result["status"],
        "classification_source": classification_source,
        "model": getattr(adapter, "model_name", "mock"),
    }

    await store_ticket_triage(ticket["ticket_id"], triage_record)

    await store_trace_record(
        run_id=run_id,
        ticket_id=ticket["ticket_id"],
        run_type="triage",
        model=getattr(adapter, "model_name", "mock"),
        retrieved_doc_ids=[item["citation_id"] for item in retrieval],
        guardrail_result=guardrail_result["status"],
        recommended_actions=guardrail_result.get("allowed_actions", []),
        final_status=resolve_triage_final_status(guardrail_result),
        notes={
            "triage": triage_record,
            "classification": classification,
            "guardrails": guardrail_result,
            "retrieved_docs": retrieval,
        },
    )

    return {
        "ticket_id": ticket["ticket_id"],
        "category": classification["category"],
        "priority": classification["priority"],
        "sentiment": sentiment,
        "should_escalate": guardrail_result["should_escalate"],
        "reason_summary": reason_summary,
        "run_id": run_id,
        "model": getattr(adapter, "model_name", "mock"),
        "classification_source": classification_source,
    }
