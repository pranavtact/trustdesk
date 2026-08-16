from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from app.db import drafts, traces, database


def new_run_id(prefix: str = "run") -> str:
    return f"{prefix}_{uuid4().hex[:12]}"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def resolve_triage_final_status(guardrail_result: dict) -> str:
    if guardrail_result.get("status") != "safe":
        return str(guardrail_result.get("status", "unsafe"))
    if guardrail_result.get("should_escalate"):
        return "escalated"
    return "triaged"


def resolve_draft_final_status(guardrail_result: dict) -> str:
    if guardrail_result.get("status") == "safe":
        return "generated"
    return str(guardrail_result.get("status", "unsafe"))


async def store_trace_record(
    *,
    run_id: str,
    ticket_id: str,
    run_type: str,
    model: str,
    retrieved_doc_ids: list[str] | None,
    guardrail_result: str,
    recommended_actions: list[str] | None,
    final_status: str,
    requested_actions: list[str] | None = None,
    notes: dict | None = None,
) -> None:
    await database.execute(
        traces.insert().values(
            run_id=run_id,
            ticket_id=ticket_id,
            run_type=run_type,
            model=model,
            retrieved_doc_ids=retrieved_doc_ids or [],
            guardrail_result=guardrail_result,
            recommended_actions=recommended_actions or [],
            requested_actions=requested_actions or [],
            final_status=final_status,
            notes=notes or {},
        )
    )


async def store_draft_record(
    *,
    draft_id: str,
    ticket_id: str,
    body: str,
    citations: list[str],
    recommended_actions: list[str],
    run_id: str,
) -> None:
    existing = await database.fetch_one(drafts.select().where(drafts.c.draft_id == draft_id))
    values = {
        "ticket_id": ticket_id,
        "body": body,
        "citations": citations,
        "recommended_actions": recommended_actions,
        "run_id": run_id,
    }
    if existing:
        await database.execute(
            drafts.update().where(drafts.c.draft_id == draft_id).values(**values)
        )
        return

    await database.execute(
        drafts.insert().values(
            draft_id=draft_id,
            **values,
        )
    )


async def fetch_run(run_id: str) -> dict | None:
    trace_row = await database.fetch_one(traces.select().where(traces.c.run_id == run_id))
    if trace_row is None:
        return None

    draft_row = await database.fetch_one(drafts.select().where(drafts.c.run_id == run_id))
    result = {"trace": dict(trace_row)}
    if draft_row:
        result["draft"] = dict(draft_row)
    return result
