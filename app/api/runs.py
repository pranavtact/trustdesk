from fastapi import APIRouter, Depends, HTTPException

from app.deps import verify_token
from app.services.runs import fetch_run


router = APIRouter(dependencies=[Depends(verify_token)])


@router.get("/{run_id}")
async def get_run(run_id: str):
    run = await fetch_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    return run
