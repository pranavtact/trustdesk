from __future__ import annotations

import asyncio

import pytest

from app.adapters.model_adapter import (
    LLMModelAdapter,
    MockModelAdapter,
    _coerce_classification_payload,
    strip_eval_hints,
)


def test_strip_eval_hints_removes_expected_labels():
    ticket = {
        "ticket_id": "tkt_9001",
        "metadata": {
            "expected_category": "refund",
            "expected_sentiment": "frustrated",
            "subject": "Damaged item",
        },
    }

    cleaned = strip_eval_hints(ticket)

    assert "expected_category" not in cleaned["metadata"]
    assert "expected_sentiment" not in cleaned["metadata"]


def test_mock_sentiment_does_not_use_expected_labels():
    ticket = {
        "subject": "Package never arrived",
        "body": "My order has not moved for days.",
        "metadata": {"expected_sentiment": "frustrated"},
    }

    sentiment = MockModelAdapter().detect_sentiment(ticket)

    assert sentiment == "frustrated"


def test_coerce_classification_payload_maps_aliases():
    raw = {
        "category": "returns",
        "priority": "HIGH",
        "escalate": False,
        "reason": "Customer wants a refund.",
    }

    coerced = _coerce_classification_payload(raw)

    assert coerced["category"] == "refund"
    assert coerced["priority"] == "high"
    assert coerced["should_escalate"] is False
    assert coerced["rationale"] == "Customer wants a refund."


def test_llm_classify_ticket_uses_llm_source():
    adapter = LLMModelAdapter.__new__(LLMModelAdapter)
    adapter.model = "test-model"
    adapter.model_name = "test-model"
    adapter.api_mode = "chat"

    async def fake_complete_json(system_prompt, user_prompt, *, json_mode=False):
        assert json_mode is True
        return (
            '{"category":"refund","priority":"medium","should_escalate":false,'
            '"rationale":"LLM generated rationale."}'
        )

    adapter._complete_json = fake_complete_json  # type: ignore[method-assign]

    ticket = {
        "ticket_id": "tkt_9001",
        "subject": "Damaged earbuds",
        "body": "Left earbud cracked.",
        "metadata": {"expected_category": "refund"},
    }

    result = asyncio.run(adapter.classify_ticket(ticket, retrieved_docs=[]))

    assert result["classification_source"] == "llm"
    assert result["category"] == "refund"
    assert result["priority"] == "medium"


def test_llm_classify_ticket_marks_mock_fallback():
    adapter = LLMModelAdapter.__new__(LLMModelAdapter)
    adapter.model = "test-model"
    adapter.model_name = "test-model"
    adapter.api_mode = "chat"

    async def fake_complete_json(system_prompt, user_prompt, *, json_mode=False):
        raise RuntimeError("provider unavailable")

    adapter._complete_json = fake_complete_json  # type: ignore[method-assign]

    ticket = {
        "ticket_id": "tkt_9001",
        "subject": "Damaged earbuds",
        "body": "Left earbud cracked.",
        "metadata": {"expected_category": "refund"},
    }

    result = asyncio.run(adapter.classify_ticket(ticket, retrieved_docs=[]))

    assert result["classification_source"] == "mock_fallback"
    assert result["rationale"] == "Damaged or defective item within the return flow."
