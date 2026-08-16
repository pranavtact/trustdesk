from __future__ import annotations

from typing import Any

from app.db import customers, database, orders, tickets


def attach_triage_fields(ticket: dict) -> dict:
    metadata = ticket.get("metadata") or {}
    triage = metadata.get("triage")
    if triage:
        ticket["triage"] = triage
    return ticket


async def fetch_ticket_with_context(ticket_id: str) -> dict | None:
    row = await _fetch_ticket_row(ticket_id)
    if row is None:
        return None

    ticket = dict(row)
    customer = None
    order = None

    if ticket.get("customer_id"):
        customer_row = await database.fetch_one(
            customers.select().where(customers.c.customer_id == ticket["customer_id"])
        )
        if customer_row:
            customer = dict(customer_row)

    if ticket.get("order_id"):
        order_row = await database.fetch_one(
            orders.select().where(orders.c.order_id == ticket["order_id"])
        )
        if order_row:
            order = dict(order_row)

    ticket["customer"] = customer
    ticket["order"] = order
    return attach_triage_fields(ticket)


async def _fetch_ticket_row(ticket_id: str):
    row = await database.fetch_one(tickets.select().where(tickets.c.ticket_id == ticket_id))
    if row:
        return row

    try:
        pk = int(ticket_id)
    except Exception:
        return None

    return await database.fetch_one(tickets.select().where(tickets.c.id == pk))

