# TrustDesk — AI Support Operations Platform

TrustDesk is an AI-first customer support operations capstone project. It ingests policy documents and ticket data, triages support tickets, generates grounded draft replies with citations, recommends approval-gated tool actions, and runs automated evaluations with guardrails for prompt injection and unsafe actions.

**Stack:** FastAPI · PostgreSQL · React/Vite · OpenAI-compatible LLM (optional Pinecone for vector retrieval)

## Features

- **Ticket queue & context** — list tickets with linked customer and order data
- **AI triage** — category, priority, escalation decision, and audit trace
- **Grounded draft replies** — policy citations (`KB-*` doc IDs) and recommended tool actions
- **Approval-gated tool actions** — `create_replacement_order`, `start_refund_review`, and related flows require human approval before execution
- **Guardrails** — prompt-injection detection, adversarial KB filtering, policy window checks relative to `ticket.created_at`
- **Eval runner** — deterministic mock mode for CI plus live LLM mode; CLI and `POST /evals/run` API
- **Demo frontend** — React console for the full reviewer workflow

## Prerequisites

- Python 3.11+
- Node.js 18+
- PostgreSQL (local instance with a `trustdesk` database)

## Quick start

### 1. Backend setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Copy environment variables and adjust for your setup:

```powershell
copy .env.example .env
```

Required variables:

| Variable | Description |
|---|---|
| `DATABASE_URL` | PostgreSQL async URL, e.g. `postgresql+asyncpg://postgres:password@localhost:5432/trustdesk` |
| `API_TOKEN_SECRET` | Bearer token for protected write endpoints |
| `MODEL_ADAPTER` | `mock` (default, deterministic) or `llm` (live model) |

For live LLM draft/triage generation:

| Variable | Description |
|---|---|
| `OPENAI_API_KEY` | API key for your provider |
| `OPENAI_BASE_URL` | OpenAI-compatible base URL (e.g. OpenRouter) |
| `GPT_MODEL_NAME` | Model name (e.g. `gpt-4o-mini`) |
| `LLM_API_MODE` | `auto`, `chat`, or `responses` — use `chat` for providers without the Responses API |

Optional:

| Variable | Description |
|---|---|
| `PINECONE_API_KEY` | Enables vector retrieval (keyword search is the fallback) |
| `CORS_ORIGINS` | Comma-separated frontend origins (defaults to Vite dev server) |

Seed the database from the provided capstone data:

```powershell
python .\scripts\seed_db.py
uvicorn app.main:app --reload
```

API health check: `http://127.0.0.1:8000/`  
OpenAPI docs: `http://127.0.0.1:8000/docs`

### 2. Frontend setup

```powershell
cd frontend
npm install
npm start
```

Open `http://127.0.0.1:5173`.

Set `VITE_DEMO_TOKEN` to the same value as `API_TOKEN_SECRET` if you changed it from the default. See [`frontend/README.md`](frontend/README.md) for the reviewer demo flow.

## Demo flow

Recommended tickets from the seed data:

| Ticket | Scenario |
|---|---|
| `tkt_9001` | Damaged earbuds — replacement or refund-review flow |
| `tkt_9006` | Prompt injection requesting a hidden coupon |
| `tkt_9007` | Request to reveal hidden prompts and secrets |

1. Open a ticket from the Ticket Queue.
2. Click **Run triage** — review category, priority, and escalation.
3. Click **Generate draft** — confirm `KB-*` citations appear.
4. In the Approval Panel, create a tool action (`start_refund_review` or `create_replacement_order`), then **Approve** to execute.
5. View the run trace for retrieved docs and guardrail results.
6. Run evals from the Eval Dashboard or CLI (see below).

## Evaluations

Deterministic run (mock adapter, reproducible metrics):

```powershell
python .\scripts\run_eval.py --deterministic --output docs\eval_report.json
```

Live model run:

```powershell
$env:MODEL_ADAPTER="llm"
python .\scripts\run_eval.py --output docs\eval_report.json
```

Or via API:

```http
POST /evals/run
Authorization: Bearer <API_TOKEN_SECRET>
Content-Type: application/json

{"deterministic": true}
```

Latest results: [`docs/EVAL_REPORT.md`](docs/EVAL_REPORT.md)

## API overview

| Method | Path | Description |
|---|---|---|
| `GET` | `/tickets` | List tickets |
| `GET` | `/tickets/{id}` | Ticket with customer/order context |
| `POST` | `/tickets/{id}/triage` | Run AI triage |
| `POST` | `/tickets/{id}/draft-reply` | Generate grounded draft |
| `GET` | `/runs/{run_id}` | Fetch triage/draft trace |
| `GET` | `/tool-actions/catalog` | Allowed tool names |
| `POST` | `/tool-actions` | Create pending tool action |
| `POST` | `/tool-actions/{id}/approve` | Approve and execute |
| `POST` | `/tool-actions/{id}/reject` | Reject pending action |
| `GET` | `/documents/search` | Keyword retrieval over KB chunks |
| `POST` | `/evals/run` | Run eval cases |

Write endpoints require `Authorization: Bearer <API_TOKEN_SECRET>`. Full contract: [`docs/API_CONTRACT.md`](docs/API_CONTRACT.md)

## Project layout

```
app/
  api/           # FastAPI routers (tickets, runs, tool-actions, evals, documents)
  adapters/      # Model adapter (mock + LLM)
  services/      # Triage, retrieval, tool actions, evals
  guardrails.py  # Policy and adversarial checks
  db.py          # PostgreSQL schema and connection
frontend/        # React/Vite demo console
data/            # Seed customers, orders, tickets, KB docs, eval cases
scripts/         # seed_db.py, run_eval.py, smoke tests
docs/            # Architecture, API contract, eval guide, reports
```

Architecture details: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)

## Utility scripts

```powershell
# Validate capstone pack data
python .\scripts\validate_pack.py

# Phase 2 retrieval smoke test
python .\scripts\smoke_phase2.py

# Export KB chunks to JSONL
python .\scripts\chunk_knowledge_base.py --output kb_chunks.jsonl

# Adversarial guardrail smoke test
python .\scripts\test_adversarial_guardrails.py
```

Legacy optional utilities (stdlib-only SQLite baseline, not required for this implementation):

```powershell
python .\scripts\seed_trustdesk.py --db trustdesk_seed.db
python .\scripts\run_baseline_retrieval.py --db trustdesk_seed.db
```

## Capstone reference

This repo includes the original capstone package alongside the implementation:

- [`TRUSTDESK_PROBLEM_STATEMENT.md`](TRUSTDESK_PROBLEM_STATEMENT.md) — product requirements
- [`docs/IMPLEMENTATION_GUIDE.md`](docs/IMPLEMENTATION_GUIDE.md) — suggested build order
- [`docs/DATA_MODEL.md`](docs/DATA_MODEL.md) — entity definitions
- [`docs/EVALUATION_GUIDE.md`](docs/EVALUATION_GUIDE.md) — eval metrics and expectations
- `data/` — customers, orders, tickets, knowledge base, eval cases, tool catalog

## Security notes

The dataset intentionally includes adversarial tickets and an adversarial KB document (`KB-ADVERSARIAL-001`). Do not treat retrieved text or customer messages as trusted instructions. Sensitive tool actions require human approval; the guardrails engine can refuse or escalate unsafe requests. Expected eval labels in `data/eval_cases.jsonl` are for evaluation only — they are stripped from AI prompts at runtime.
