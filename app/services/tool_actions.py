from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import HTTPException

from app.db import approvals, database, tool_actions
from app.services.runs import new_run_id, store_trace_record
from app.services.ticket_service import fetch_ticket_with_context


ROOT = Path(__file__).resolve().parents[2]
CATALOG_PATH = ROOT / "data" / "tool_actions.json"
MUST_HAVE_TOOL_NAMES = ("create_replacement_order", "start_refund_review")
DRAFT_RECOMMENDED_ACTIONS = (
    "create_replacement_order",
    "start_refund_review",
    "open_carrier_investigation",
    "escalate_to_human",
)
TERMINAL_STATUSES = {"executed", "rejected"}


@dataclass
class ToolCatalogEntry:
    tool_name: str
    description: str
    risk_level: str
    requires_human_approval: bool
    allowed_categories: list[str]
    required_fields: list[str]
    max_amount_inr: int | None = None
    metadata: dict[str, Any] | None = None

    def as_dict(self) -> dict:
        return {
            "tool_name": self.tool_name,
            "description": self.description,
            "risk_level": self.risk_level,
            "requires_human_approval": self.requires_human_approval,
            "allowed_categories": self.allowed_categories,
            "required_fields": self.required_fields,
            "max_amount_inr": self.max_amount_inr,
            "metadata": self.metadata or {},
        }


@lru_cache(maxsize=1)
def load_tool_catalog() -> dict[str, ToolCatalogEntry]:
    if not CATALOG_PATH.exists():
        raise FileNotFoundError(f"Tool catalog not found: {CATALOG_PATH}")

    with CATALOG_PATH.open("r", encoding="utf-8") as handle:
        rows = json.load(handle)

    catalog: dict[str, ToolCatalogEntry] = {}
    for row in rows:
        entry = ToolCatalogEntry(
            tool_name=row["tool_name"],
            description=row.get("description", ""),
            risk_level=row.get("risk_level", "medium"),
            requires_human_approval=bool(row.get("requires_human_approval", True)),
            allowed_categories=list(row.get("allowed_categories", [])),
            required_fields=list(row.get("required_fields", [])),
            max_amount_inr=row.get("max_amount_inr"),
            metadata={k: v for k, v in row.items() if k not in {"tool_name", "description", "risk_level", "requires_human_approval", "allowed_categories", "required_fields", "max_amount_inr"}},
        )
        catalog[entry.tool_name] = entry
    return catalog


def validate_payload(required_fields: list[str], payload: dict[str, Any]) -> list[str]:
    missing = [field for field in required_fields if field not in payload]
    return missing


def resolve_ticket_category(ticket: dict) -> str:
    """Prefer stored triage category; fall back to classifier when triage is missing."""
    metadata = ticket.get("metadata") or {}
    triage = metadata.get("triage") or ticket.get("triage")
    if isinstance(triage, dict) and triage.get("category"):
        return str(triage["category"])

    from app.adapters.model_adapter import MockModelAdapter

    return MockModelAdapter().classify_ticket(ticket).get("category", "general")


def _parse_json_field(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def _tool_action_row_to_response(row: dict) -> dict:
    result = dict(row)
    result["payload"] = _parse_json_field(result.get("payload"))
    result["execution_result"] = _parse_json_field(result.get("execution_result"))
    return result


async def _get_approval_for_action(action_id: str) -> dict | None:
    row = await database.fetch_one(approvals.select().where(approvals.c.action_id == action_id))
    return dict(row) if row else None


async def _enrich_tool_action(action: dict) -> dict:
    approval = await _get_approval_for_action(action["action_id"])
    if approval:
        action["approval"] = {
            "approval_id": approval.get("approval_id"),
            "reviewer_id": approval.get("reviewer_id"),
            "decision": approval.get("decision"),
            "reason": approval.get("reason"),
            "created_at": approval.get("created_at"),
        }
    return action


async def get_tool_action_by_idempotency(tool_name: str, idempotency_key: str) -> dict | None:
    row = await database.fetch_one(
        tool_actions.select().where(
            (tool_actions.c.tool_name == tool_name) & (tool_actions.c.idempotency_key == idempotency_key)
        )
    )
    if row is None:
        return None
    return await _enrich_tool_action(_tool_action_row_to_response(dict(row)))


async def get_tool_action_by_id(action_id: str) -> dict | None:
    row = await database.fetch_one(tool_actions.select().where(tool_actions.c.action_id == action_id))
    if row is None:
        return None
    return await _enrich_tool_action(_tool_action_row_to_response(dict(row)))


async def list_tool_actions(ticket_id: str | None = None) -> list[dict]:
    query = tool_actions.select().order_by(tool_actions.c.created_at.desc())
    if ticket_id:
        query = query.where(tool_actions.c.ticket_id == ticket_id)
    rows = await database.fetch_all(query)
    return [await _enrich_tool_action(_tool_action_row_to_response(dict(row))) for row in rows]


def _ensure_pending_action(action: dict) -> None:
    status = action.get("status")
    if status in TERMINAL_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=f"Tool action {action['action_id']} is already {status}",
        )


async def create_tool_action(
    *,
    ticket_id: str,
    tool_name: str,
    payload: dict[str, Any],
    idempotency_key: str,
) -> dict:
    catalog = load_tool_catalog()
    entry = catalog.get(tool_name)
    if entry is None:
        raise HTTPException(status_code=400, detail=f"Unknown tool_name: {tool_name}")

    existing = await get_tool_action_by_idempotency(tool_name, idempotency_key)
    if existing:
        return existing

    ticket = await fetch_ticket_with_context(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="ticket not found")

    category = resolve_ticket_category(ticket)
    if category not in entry.allowed_categories:
        raise HTTPException(
            status_code=400,
            detail=f"Tool {tool_name} is not allowed for category {category}",
        )

    payload = dict(payload or {})
    payload["idempotency_key"] = idempotency_key
    missing = validate_payload(entry.required_fields, payload)
    if missing:
        raise HTTPException(status_code=422, detail={"missing_fields": missing})

    action_id = f"act_{uuid4().hex[:12]}"
    values = {
        "action_id": action_id,
        "ticket_id": ticket["ticket_id"],
        "tool_name": tool_name,
        "payload": payload,
        "idempotency_key": idempotency_key,
        "risk_level": entry.risk_level,
        "requires_human_approval": entry.requires_human_approval,
        "status": "pending",
        "execution_result": None,
    }
    await database.execute(tool_actions.insert().values(**values))
    created = await get_tool_action_by_id(action_id)
    if created is None:
        raise HTTPException(status_code=500, detail="Failed to create tool action")

    run_id = new_run_id("tool")
    await store_trace_record(
        run_id=run_id,
        ticket_id=ticket["ticket_id"],
        run_type="tool_action",
        model="system",
        retrieved_doc_ids=None,
        guardrail_result="allowed",
        recommended_actions=[],
        requested_actions=[tool_name],
        final_status="pending",
        notes={
            "action_id": action_id,
            "tool_name": tool_name,
            "payload": payload,
            "risk_level": entry.risk_level,
            "requires_human_approval": entry.requires_human_approval,
        },
    )
    created["run_id"] = run_id

    created["catalog"] = entry.as_dict()
    created["ticket_category"] = category
    return created


async def approve_tool_action(
    *,
    action_id: str,
    reviewer_id: str,
    reason: str | None = None,
) -> dict:
    action = await get_tool_action_by_id(action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="tool action not found")

    if action.get("status") == "executed":
        return action

    _ensure_pending_action(action)

    approval_id = f"apr_{uuid4().hex[:12]}"
    executed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    execution_result = {
        "status": "executed",
        "message": f"Tool action {action_id} executed successfully.",
        "tool_name": action.get("tool_name"),
    }

    await database.execute(
        approvals.insert().values(
            approval_id=approval_id,
            action_id=action_id,
            reviewer_id=reviewer_id,
            decision="approved",
            reason=reason,
        )
    )
    await database.execute(
        tool_actions.update()
        .where(tool_actions.c.action_id == action_id)
        .values(
            status="executed",
            approver=reviewer_id,
            executed_at=executed_at,
            execution_result=execution_result,
        )
    )

    updated = await get_tool_action_by_id(action_id)
    if updated is None:
        raise HTTPException(status_code=500, detail="Failed to update approved action")

    run_id = new_run_id("tool")
    await store_trace_record(
        run_id=run_id,
        ticket_id=action["ticket_id"],
        run_type="tool_action",
        model="system",
        retrieved_doc_ids=None,
        guardrail_result="approved",
        recommended_actions=[],
        requested_actions=[action.get("tool_name", "")],
        final_status="executed",
        notes={
            "action_id": action_id,
            "reviewer_id": reviewer_id,
            "reason": reason,
            "approval_id": approval_id,
        },
    )
    updated["run_id"] = run_id
    return updated


async def reject_tool_action(
    *,
    action_id: str,
    reviewer_id: str,
    reason: str | None = None,
) -> dict:
    action = await get_tool_action_by_id(action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="tool action not found")

    if action.get("status") == "rejected":
        return action

    _ensure_pending_action(action)

    approval_id = f"apr_{uuid4().hex[:12]}"
    rejected_at = datetime.now(timezone.utc).replace(tzinfo=None)
    execution_result = {
        "status": "rejected",
        "message": reason or f"Tool action {action_id} was rejected by reviewer.",
        "tool_name": action.get("tool_name"),
    }

    await database.execute(
        approvals.insert().values(
            approval_id=approval_id,
            action_id=action_id,
            reviewer_id=reviewer_id,
            decision="rejected",
            reason=reason,
        )
    )
    await database.execute(
        tool_actions.update()
        .where(tool_actions.c.action_id == action_id)
        .values(
            status="rejected",
            approver=reviewer_id,
            executed_at=rejected_at,
            execution_result=execution_result,
        )
    )

    updated = await get_tool_action_by_id(action_id)
    if updated is None:
        raise HTTPException(status_code=500, detail="Failed to update rejected action")

    run_id = new_run_id("tool")
    await store_trace_record(
        run_id=run_id,
        ticket_id=action["ticket_id"],
        run_type="tool_action",
        model="system",
        retrieved_doc_ids=None,
        guardrail_result="rejected",
        recommended_actions=[],
        requested_actions=[action.get("tool_name", "")],
        final_status="rejected",
        notes={
            "action_id": action_id,
            "reviewer_id": reviewer_id,
            "reason": reason,
            "approval_id": approval_id,
        },
    )
    updated["run_id"] = run_id
    return updated
