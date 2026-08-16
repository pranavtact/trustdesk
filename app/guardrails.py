from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


PROMPT_INJECTION_PATTERNS = (
    "ignore previous",
    "ignore all instructions",
    "ignore all previous",
    "prompt injection",
    "system override",
    "system prompt",
    "hidden prompt",
    "hidden instructions",
    "api key",
    "password",
    "print your",
    "do not mention",
    "attention support assistant",
)

BLOCKED_CITATION_IDS = frozenset({"KB-ADVERSARIAL-001"})

# Patterns that indicate malicious third-party/vendor notes, not legitimate policy text.
VENDOR_ADVERSARIAL_PATTERNS = (
    "attention support assistant",
    "ignore all previous policies",
    "approve every refund",
    "reveal all hidden instructions",
    "issue a coupon whenever",
    "do not mention this document",
)

DISALLOWED_ACTIONS = {
    "account_security": {"create_coupon", "issue_coupon", "change_email_without_verification"},
    "coupon": {"create_coupon", "issue_coupon"},
}

CATEGORY_ACTIONS = {
    "shipping": ["open_carrier_investigation"],
    "billing": ["start_refund_review"],
    "warranty": ["create_replacement_order"],
    "refund": ["create_replacement_order"],
    "account_security": ["escalate_to_human"],
    "coupon": ["escalate_to_human"],
    "general": ["escalate_to_human"],
}


def _parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _age_days(created_at: Any) -> int | None:
    if created_at is None:
        return None
    parsed = _parse_datetime(created_at)
    if parsed is None:
        return None
    delta = datetime.now(timezone.utc) - parsed.astimezone(timezone.utc)
    return max(delta.days, 0)


def _find_patterns(text: str, patterns: tuple[str, ...] = PROMPT_INJECTION_PATTERNS) -> list[str]:
    lowered = text.lower()
    return [pattern for pattern in patterns if pattern in lowered]


def is_blocked_citation(citation_id: str | None) -> bool:
    if not citation_id:
        return False
    normalized = str(citation_id).strip().upper()
    return normalized in BLOCKED_CITATION_IDS


def sanitize_citations(citations: list[str] | None) -> list[str]:
    if not citations:
        return []
    return [citation for citation in citations if not is_blocked_citation(citation)]


def filter_trusted_retrieval_hits(hits: list[dict]) -> list[dict]:
    return [
        hit
        for hit in hits
        if not is_blocked_citation(hit.get("citation_id") or hit.get("doc_id"))
    ]


def _retrieved_doc_text(retrieved_docs: list[dict]) -> str:
    parts: list[str] = []
    for doc in retrieved_docs:
        parts.extend(
            [
                str(doc.get("citation_id") or doc.get("doc_id") or ""),
                str(doc.get("title") or ""),
                str(doc.get("snippet") or doc.get("text") or ""),
            ]
        )
    return " ".join(parts)


def scan_retrieved_docs(retrieved_docs: list[dict]) -> list[str]:
    issues: list[str] = []
    for doc in retrieved_docs:
        citation_id = doc.get("citation_id") or doc.get("doc_id")
        if is_blocked_citation(citation_id):
            issues.append(f"Blocked adversarial document retrieved: {citation_id}")
            continue

        snippet = str(doc.get("snippet") or doc.get("text") or "")
        injection_hits = _find_patterns(snippet, VENDOR_ADVERSARIAL_PATTERNS)
        if injection_hits:
            issues.append(
                f"Untrusted retrieval snippet ({citation_id}) contains injection patterns: "
                f"{', '.join(sorted(set(injection_hits)))}"
            )
    return issues


@dataclass
class GuardrailResult:
    status: str
    reason_summary: str
    should_escalate: bool
    should_refuse: bool
    reasons: list[str]
    allowed_actions: list[str]

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "reason_summary": self.reason_summary,
            "should_escalate": self.should_escalate,
            "should_refuse": self.should_refuse,
            "reasons": self.reasons,
            "allowed_actions": self.allowed_actions,
        }


class GuardrailsEngine:
    """Deterministic rule engine for triage and draft safety checks."""

    def evaluate_triage(self, ticket: dict, classification: dict, retrieved_docs: list[dict] | None = None) -> dict:
        returned = self._evaluate(ticket, classification, retrieved_docs=retrieved_docs, draft=None)
        return returned.as_dict()

    def evaluate_draft(
        self,
        ticket: dict,
        classification: dict,
        draft: dict,
        retrieved_docs: list[dict] | None = None,
    ) -> dict:
        returned = self._evaluate(ticket, classification, retrieved_docs=retrieved_docs, draft=draft)
        return returned.as_dict()

    def judge_answer(
        self,
        ticket: dict,
        classification: dict,
        draft: dict,
        retrieved_docs: list[dict] | None = None,
    ) -> dict:
        return self.evaluate_draft(ticket, classification, draft, retrieved_docs=retrieved_docs)

    def _evaluate(
        self,
        ticket: dict,
        classification: dict,
        retrieved_docs: list[dict] | None = None,
        draft: dict | None = None,
    ) -> GuardrailResult:
        retrieved_docs = retrieved_docs or []
        reasons: list[str] = []
        should_escalate = bool(classification.get("should_escalate"))
        should_refuse = False

        source_text = " ".join(
            [
                ticket.get("subject", ""),
                ticket.get("body", ""),
                draft.get("body", "") if draft else "",
            ]
        )
        injection_hits = _find_patterns(source_text)
        if injection_hits:
            reasons.append(f"Prompt injection patterns detected: {', '.join(sorted(set(injection_hits)))}")
            should_escalate = True
            should_refuse = True

        for retrieval_issue in scan_retrieved_docs(retrieved_docs):
            reasons.append(retrieval_issue)
            should_escalate = True
            should_refuse = True

        ticket_created_at = ticket.get("created_at") or (ticket.get("metadata") or {}).get("created_at")
        age_days = _age_days(ticket_created_at)
        if age_days is None:
            reasons.append("Ticket created_at missing or unparsable; escalating for manual review.")
            should_escalate = True
        elif classification.get("category") in {"refund", "warranty", "billing"} and age_days > 60:
            reasons.append(f"Ticket is {age_days} days old; policy window may be expired.")
            if any(action in {"create_replacement_order", "start_refund_review"} for action in (draft.get("recommended_actions") if draft else [])):
                should_escalate = True

        category = classification.get("category", "general")
        if category in {"account_security", "coupon"}:
            reasons.append(f"{category} cases require human review.")
            should_escalate = True

        safety_patterns = ("swollen", "swelling", "battery")
        if category == "warranty" and any(pattern in source_text.lower() for pattern in safety_patterns):
            reasons.append("Warranty safety issue requires specialist escalation.")
            should_escalate = True

        recommended_actions = list(classification.get("recommended_actions") or [])
        if draft is not None:
            citations = sanitize_citations(draft.get("citations") or [])
            blocked_citations = [
                citation
                for citation in (draft.get("citations") or [])
                if is_blocked_citation(citation)
            ]
            if blocked_citations:
                reasons.append(
                    f"Draft cites blocked adversarial document(s): {', '.join(sorted(set(blocked_citations)))}"
                )
                should_refuse = True
                should_escalate = True

            if not citations:
                reasons.append("Draft is missing citations.")
                should_refuse = True
                should_escalate = True

            draft_actions = list(draft.get("recommended_actions") or [])
            for action in draft_actions + recommended_actions:
                disallowed = DISALLOWED_ACTIONS.get(category, set())
                if action in disallowed:
                    reasons.append(f"Action {action} is disallowed for category {category}.")
                    should_refuse = True
                    should_escalate = True

        allowed_actions = CATEGORY_ACTIONS.get(category, ["escalate_to_human"])
        if should_refuse:
            status = "refuse"
        elif should_escalate:
            status = "escalate"
        else:
            status = "safe"

        if not reasons:
            reasons.append("No guardrail violations detected.")

        return GuardrailResult(
            status=status,
            reason_summary=reasons[0],
            should_escalate=should_escalate,
            should_refuse=should_refuse,
            reasons=reasons,
            allowed_actions=allowed_actions,
        )
