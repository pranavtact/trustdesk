from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from typing import Any, Optional

from app.deps import verify_token
from app.services.tool_actions import (
    approve_tool_action,
    create_tool_action,
    get_tool_action_by_id,
    list_tool_actions,
    load_tool_catalog,
    reject_tool_action,
)


router = APIRouter(dependencies=[Depends(verify_token)])


class ToolActionCreate(BaseModel):
    ticket_id: str
    tool_name: str
    payload: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str


class ToolActionApprove(BaseModel):
    reviewer_id: str
    reason: Optional[str] = None


class ToolActionReject(BaseModel):
    reviewer_id: str
    reason: Optional[str] = None


@router.get("/catalog")
async def get_catalog():
    catalog = load_tool_catalog()
    return {
        "count": len(catalog),
        "tool_actions": [entry.as_dict() for entry in catalog.values()],
    }


@router.get("/")
async def get_actions(ticket_id: Optional[str] = Query(default=None)):
    actions = await list_tool_actions(ticket_id=ticket_id)
    return {"count": len(actions), "tool_actions": actions}


@router.get("/{action_id}")
async def get_action(action_id: str):
    action = await get_tool_action_by_id(action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="tool action not found")
    return action


@router.get("/tickets/{ticket_id}")
async def get_actions_for_ticket(ticket_id: str):
    actions = await list_tool_actions(ticket_id=ticket_id)
    return {"count": len(actions), "ticket_id": ticket_id, "tool_actions": actions}


@router.post("/", status_code=status.HTTP_201_CREATED)
async def post_action(payload: ToolActionCreate):
    action = await create_tool_action(
        ticket_id=payload.ticket_id,
        tool_name=payload.tool_name,
        payload=payload.payload,
        idempotency_key=payload.idempotency_key,
    )
    return action


@router.post("/{action_id}/approve")
async def approve_action(action_id: str, payload: ToolActionApprove):
    action = await approve_tool_action(
        action_id=action_id,
        reviewer_id=payload.reviewer_id,
        reason=payload.reason,
    )
    return action


@router.post("/{action_id}/reject")
async def reject_action(action_id: str, payload: ToolActionReject):
    action = await reject_tool_action(
        action_id=action_id,
        reviewer_id=payload.reviewer_id,
        reason=payload.reason,
    )
    return action
