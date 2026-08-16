# TrustDesk Frontend Demo

Minimal React/Vite console for the support workflow. See the [root README](../README.md) for full setup, environment variables, and architecture.

## Run locally

Start the API from the repository root (PostgreSQL required — copy `.env.example` to `.env` first):

```powershell
.\.venv\Scripts\Activate.ps1
python .\scripts\seed_db.py
uvicorn app.main:app --reload
```

Start the frontend:

```powershell
cd frontend
npm install
npm start
```

Open `http://127.0.0.1:5173`.

## Demo configuration

The app defaults to:

```powershell
VITE_API_BASE_URL=http://127.0.0.1:8000
VITE_DEMO_TOKEN=change-me
```

If your backend uses another token, set `API_TOKEN_SECRET` for FastAPI and set the same value as `VITE_DEMO_TOKEN` before starting Vite.

## Reviewer flow

1. Open `tkt_9001` from the Ticket Queue.
2. Click **Run triage**.
3. Click **Generate draft** and confirm the draft shows `KB-` citations.
4. In Approval Panel, choose `start_refund_review` or `create_replacement_order`.
5. Click **Create tool action**, then **Approve** to execute it.
6. Run the deterministic eval from Eval Dashboard to review aggregate metrics.
