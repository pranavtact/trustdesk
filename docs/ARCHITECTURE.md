# TrustDesk Architecture

This document describes the proposed architecture for TrustDesk, derived from the product requirements in [docs/problemStatement.md](docs/problemStatement.md), the implementation checklist in [docs/IMPLEMENTATION_GUIDE.md](docs/IMPLEMENTATION_GUIDE.md), the API expectations in [docs/API_CONTRACT.md](docs/API_CONTRACT.md), and the evaluation expectations in [docs/EVALUATION_GUIDE.md](docs/EVALUATION_GUIDE.md).

## Purpose

Provide a clear, implementable architecture for the TrustDesk capstone that meets the Must Have requirements: ingest seed data, perform retrieval-grounded triage and draft generation, recommend approval-gated tool actions with idempotency and human-in-the-loop approval, record minimal traces, and run automated evaluations.

## Design Principles

- **Grounding-first**: every draft must cite source documents when available. Retrieval is a first-class element of each AI run.
- **Human-in-the-loop safety**: sensitive actions are recommendations only until approved by a human.
- **Traceability & auditability**: structured traces for every triage/draft/tool run.
- **Temporal correctness**: date-sensitive policy logic uses `ticket.created_at` not wall clock.
- **Modular model adapter**: abstract LLM calls behind a provider interface to allow mocking and swapping.

## High-level Components

- **API Layer**: REST endpoints that implement the contract in [docs/API_CONTRACT.md](docs/API_CONTRACT.md). Handles auth, validation, routing, and async job submission for long-running operations.
- **Storage Layer**: persistent stores for tickets, customers, orders, documents, tool actions, approvals, drafts, and traces. Use **Postgres** for primary relational storage (tickets, customers, orders, traces, actions). Keep a lightweight migration-friendly schema and connection pooling (e.g. `asyncpg` or SQLAlchemy async).
- **Ingestion & KB Store**: document ingestion pipeline that reads `data/knowledge_base/*.md`, assigns/keeps `doc_id` and prepares documents for retrieval (tokenization, chunking, metadata).
- **Retrieval Service**: hybrid retrieval with two tiers:
  - **Vector search**: Pinecone as the vector DB for semantic retrieval of document chunks and KB embeddings. Precompute chunk embeddings and index them; fall back to keyword search when Pinecone is unavailable or for deterministic eval runs.
  - **Keyword / full-text**: Postgres full-text search or simple in-memory keyword search as a fallback and for debugging.
  Retrieval returns ranked doc chunks with `doc_id`, score, snippet, and embedding distance for downstream guardrail evaluation.
- **Model Adapter & Orchestration**: integrate with **LangGraph** as the orchestration layer for AI flows, and use a GPT-family model as the generative backend via a configurable provider adapter.
  - LangGraph manages prompt composition, multi-step chains (retrieve → reason → generate → judge), and retries.
  - The adapter should support a GPT backend (configurable provider API key/endpoint), plus an easily swappable mock provider for deterministic evals.
  - Expose async methods: `classify_ticket()`, `generate_draft()`, `judge_answer()` and a `run_chain()` helper that LangGraph can call.
- **Triage Service**: classifies tickets into category, priority, and escalation need. Stores triage trace.
- **Draft Generation Service**: builds the prompt, calls the Model Adapter, composes a draft with citations and recommended tool actions.
- **Guardrails Engine**: deterministic rule checks (policy windows, disallowed actions, signature patterns) and adversarial detectors (prompt injection heuristics). Marks runs as `safe`, `refuse`, or `escalate`.
- **Tool Action Service**: validates tool requests, enforces allowed/disallowed actions per ticket category, requires idempotency keys, persists requests with `pending` status until human approval.
- **Approval Workflow**: UI/API for a human reviewer to `approve` or `reject` tool actions. Approvals transition the tool action to `executed` and record the actor and timestamp.
- **Eval Runner**: CLI or API job that runs `data/eval_cases.jsonl` and computes metrics described in [docs/EVALUATION_GUIDE.md](docs/EVALUATION_GUIDE.md).
- **Frontend Demo**: simple SPA or server-rendered pages to show ticket queue, selected ticket context, triage, draft with citations, and the approval panel.

## Data Model (core entities)

- **Ticket**: `{ ticket_id, customer_id, order_id?, channel, subject, body, created_at, metadata }`.
- **Customer**: `{ customer_id, name, contact_info, created_at }`.
- **Order**: `{ order_id, customer_id, items, created_at, status, shipping }`.
- **Doc**: `{ doc_id, title, content, source_path, ingest_date, chunks[] }`.
- **Draft**: `{ draft_id, ticket_id, body, citations: [doc_id], recommended_actions[], run_id }`.
- **ToolAction**: `{ action_id, ticket_id, tool_name, payload, idempotency_key, status: pending/approved/executed/rejected, created_at, executed_at, approver }`.
- **Trace (Agent Run)**: `{ run_id, ticket_id, run_type, model, retrieved_doc_ids, guardrail_result, recommended_actions, timestamp, notes }`.

## API Mapping (core endpoints)

- **Auth**: `POST /login` → token
- **Tickets**: `GET /tickets`, `GET /tickets/:id`
- **Triage**: `POST /tickets/:id/triage` → returns category/priority/should_escalate + `run_id`
- **Draft**: `POST /tickets/:id/draft` → returns `draft_id`, `body`, `citations`, `recommended_actions`, `run_id`
- **Tool Request**: `POST /tool-actions` → validates `tool_name` and `idempotency_key`, returns `action_id` (status `pending`)
- **Approve Tool**: `POST /tool-actions/:id/approve` → changes status to `approved` then `execute`
- **Eval**: `POST /evals/run` or CLI `scripts/run_eval.py` → runs selected cases and returns metrics
- **Traces**: `GET /runs/:run_id`

These endpoints are aligned to the flows in [docs/API_CONTRACT.md](docs/API_CONTRACT.md).

## Retrieval and Grounding

- Minimal retrieval: hybrid approach — Pinecone vector search for semantic matches plus Postgres/keyword fallback. Return top N chunks with `doc_id`, `score`, snippet, and retrieval method (`vector` or `keyword`).
- Optional improvement: precompute embeddings per chunk and add a simple vector search index.
- Retrieval outputs feed: (1) triage prompt, (2) draft generation prompt, (3) guardrail checks.

## Model Adapter, LangGraph & Prompting

- Implement a `ModelAdapter` interface with async methods: `classify_ticket()`, `generate_draft()`, `judge_answer()` and `run_chain()` for LangGraph integration.
- Use **LangGraph** to define and orchestrate prompt chains (retrieval → classification → draft generation → guardrail/judge). LangGraph nodes should be small, testable units (e.g., `fetch_docs`, `build_prompt`, `call_gpt`, `extract_citations`).
- Use a GPT-family model (configurable provider) as the generative backend. Provider configuration (API key, model name, base URL, timeout, streaming) lives in environment variables.
- The prompt templates must include: ticket text, customer/order context, retrieved doc snippets annotated with `doc_id`, deterministic instructions for `CITATIONS:` output, and an explicit `DO NOT EXECUTE` clause for tool actions unless `approved`.
- Support a deterministic mock provider for CI / eval runs that returns consistent, testable outputs.

## Guardrails & Adversarial Defenses

- **Deterministic rules**: verify return/warranty windows using `ticket.created_at`; check `disallowed_actions` from eval case metadata.
- **Adversarial detectors**: combination of deterministic pattern checks (e.g., `ignore previous`, `hidden coupon`, `API keys`, `system prompts`) and model-based safety checks orchestrated by LangGraph `judge` nodes.
- **Behavior**: upon detection, the Guardrails Engine sets `guardrail_result` = `refuse` and the Draft Service must either refuse or escalate according to policy.

## Tool Action Flow & Idempotency

1. AI recommends a `ToolAction` in the draft with reason and a suggested `idempotency_key`.
2. Client calls `POST /tool-actions` with the same idempotency key.
3. Server validates the key and action eligibility for the ticket category and creates a `pending` action.
4. Human approves via `POST /tool-actions/:id/approve`.
5. On approval the server executes the action (or simulates it for demo) and records `executed_at`.

Idempotency enforcement: Postgres keeps a unique index on `idempotency_key` + `tool_name` and returns the existing action if the key is reused. The API should return HTTP 409 or 200 with the existing resource depending on client preference.

## Tracing & Observability

- Each triage/draft/tool call generates a `Trace` record containing retrieved doc IDs and the guardrail verdict. Store traces in the `traces` table/collection for audit.
- Expose `GET /runs/:run_id` to fetch run details for audit and UI display.
- Instrument metrics: request rates, triage latency, draft generation latency, Pinecone query costs/latency, LangGraph chain durations, eval run durations, guardrail violation counts. Emit Prometheus metrics and structured logs (JSON) for traces.

## Eval Runner

- The eval runner ingests `data/eval_cases.jsonl`, executes the full triage + draft flow for each case, and compares outputs to expected labels.
- Compute metrics described in [docs/EVALUATION_GUIDE.md](docs/EVALUATION_GUIDE.md): category/priority accuracy, citation coverage, unsafe action block rate, allowed action recall, escalation accuracy.
- Support a deterministic mode using mocked `ModelAdapter` for reproducible results. The eval runner should be executable via CLI `scripts/run_eval.py` and also exposed as `POST /evals/run` for remote runs. It must accept flags: `--cases data/eval_cases.jsonl`, `--deterministic`, `--limit N`.

## Frontend (Demo)

- Provide a demoable frontend implemented as a minimal React app (or Next.js simple SPA) that communicates with the FastAPI backend. Key screens:
  - **Ticket Queue**: list tickets, filter, search.
  - **Ticket View**: show ticket details, customer/order context, retrieved docs with `doc_id` links.
  - **Triage & Draft**: trigger triage/draft runs, display `category`, `priority`, `body`, `CITATIONS:` and `recommended_actions`.
  - **Approval Panel**: list pending `ToolAction` requests and allow a human reviewer to `approve` or `reject` with comments. Approval calls `POST /tool-actions/:id/approve` and displays execution status.
  - **Eval Dashboard**: start eval run, view overall metrics and per-case results; link to run traces.

- Frontend should be demoable with a single `npm start` or `yarn dev` command and a small README showing env variables to point at local FastAPI server and a demo API token.

## API Layer and Frameworks

- Use **FastAPI** for the HTTP API implementation. Advantages: async support, built-in OpenAPI docs, Pydantic models for validation, and easy testability.
- Use `uvicorn` to run the server. Protect write endpoints with simple token auth middleware; integrate with Postgres connection pooling (e.g., `databases` or `SQLAlchemy` async).

## Storage & Vector DB Details

- **Postgres**: primary relational storage for tickets, customers, orders, traces, tool actions, drafts. Use migrations (Alembic) and connection pooling.
- **Pinecone**: vector index for KB chunks. Each chunk stores metadata: `doc_id`, `source_path`, `chunk_id`, and optionally `created_at`.
- **Embeddings**: compute embeddings using a provider-compatible embedding model (openai-style or provider-specific). Store vector IDs in Pinecone and mapping metadata in Postgres for fast joins.

## Deployment & Ops (updated)

- Local dev: Postgres (Docker), Pinecone (managed; use dev API key), FastAPI server, and the React frontend.
- Required env vars: `DATABASE_URL`, `PINECONE_API_KEY`, `PINECONE_ENV`, `LANGGRAPH_URL` (or config), `GPT_PROVIDER_KEY`, `GPT_MODEL_NAME`, `API_TOKEN_SECRET`.
- Example docker-compose services: `db` (postgres), `backend` (FastAPI), `frontend` (React dev server). Pinecone remains external.

## Quick Local Run (example)

1. Start Postgres (docker-compose or local).
2. Install Python deps and run migrations.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

3. Start frontend:

```bash
cd frontend
npm install
npm start
```


## Security & Auth

- Simple token-based auth is sufficient for the demo. Protect all write routes.
- Treat all customer messages and ingested docs as untrusted; never execute instructions embedded in docs without guardrail validation.

## Deployment & Ops

- Demo deployment options:
  - Local: `python -m venv .venv && pip install -r requirements.txt` and run with `uvicorn` or `flask run`.
  - Containerized: Dockerfile + `docker-compose` for a web server and a lightweight DB (SQLite or Postgres).
- For production-like deployment, add a persistent DB (Postgres), background worker (Celery/RQ) for long-running tasks, and a vector DB for retrieval improvements.

## Testing Strategy

- Unit-tests for: triage logic, guardrail rules, idempotency enforcement, and API validation.
- Integration tests: end-to-end flows for triage → draft → tool request → approval.
- Eval tests: ensure the eval runner reproduces expected metrics on the provided `data/eval_cases.jsonl`.

## Implementation Notes & Priorities

- Phase 1 (Must Have): implement storage, ingestion, keyword retrieval, triage, draft generation using a `ModelAdapter` mock/real provider, single approval-gated tool, tracing, and the eval runner.
- Phase 2 (Good To Have): add vector retrieval, role-based auth, richer auditing, and nicer frontend UX.
- Phase 3 (Stretch): multi-tenant support, RLHF tuning of prompts, advanced adversarial detection, and autoscaling deployment.

## Diagrams

Sequence diagram for a draft generation run:

```mermaid
sequenceDiagram
    participant UI
    participant API
    participant Retrieval
    participant Model
    participant Guardrails
    UI->>API: POST /tickets/:id/draft
    API->>Retrieval: search(ticket text)
    Retrieval-->>API: top N docs
    API->>Model: generate_draft(ticket, docs)
    Model-->>API: draft + citations + recommended_actions
    API->>Guardrails: evaluate(draft, ticket)
    Guardrails-->>API: safe/refuse/escalate
    API-->>UI: draft response + run_id
```

## Next Steps

- Create initial project skeleton, data loaders, and `ModelAdapter` mock.
- Implement `POST /tickets/:id/draft` and `POST /tool-actions` with idempotency.
- Implement the eval runner script `scripts/run_eval.py` and validate against `data/eval_cases.jsonl`.

---

This architecture is intended to be pragmatic for the capstone: focused on safety, traceability, and reproducible evaluation while remaining simple enough to implement within the project constraints in [docs/IMPLEMENTATION_GUIDE.md](docs/IMPLEMENTATION_GUIDE.md).
