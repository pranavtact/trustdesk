import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api import tickets
from app.api import documents
from app.api import runs
from app.api import tool_actions
from app.api import evals
from app.db import database

app = FastAPI(title="TrustDesk API", version="0.1.0")

allowed_origins = [
    origin.strip()
    for origin in os.environ.get(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def startup():
    await database.connect()


@app.on_event("shutdown")
async def shutdown():
    await database.disconnect()


app.include_router(tickets.router, prefix="/tickets", tags=["tickets"])
app.include_router(documents.router, prefix="/documents", tags=["documents"])
app.include_router(runs.router, prefix="/runs", tags=["runs"])
app.include_router(tool_actions.router, prefix="/tool-actions", tags=["tool-actions"])
app.include_router(evals.router, prefix="/evals", tags=["evals"])


@app.get("/")
async def root():
    return {"status": "ok", "message": "TrustDesk API running"}
