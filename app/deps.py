import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Header, HTTPException


# Load repo-local .env when the app starts under uvicorn.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")


API_TOKEN = os.environ.get("API_TOKEN_SECRET", "change-me")


async def verify_token(authorization: str = Header(None)):
    """Simple token check. Accepts `Authorization: Bearer <token>` or header value directly."""
    if not authorization:
        raise HTTPException(status_code=401, detail="Missing Authorization header")
    token = authorization
    if authorization.startswith("Bearer "):
        token = authorization.split(" ", 1)[1]
    if token != API_TOKEN:
        raise HTTPException(status_code=403, detail="Invalid API token")
    return True
