from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from typing import Optional

from app.deps import verify_token
from app.services.evals import run_eval_cases, store_eval_run


router = APIRouter(dependencies=[Depends(verify_token)])


class EvalRunRequest(BaseModel):
    deterministic: bool = True
    limit: Optional[int] = None


@router.post("/run")
async def run_evals(payload: EvalRunRequest):
    report = await run_eval_cases(deterministic=payload.deterministic, limit=payload.limit)
    await store_eval_run(
        eval_run_id=report["summary"]["eval_run_id"],
        parameters=payload.dict(),
        summary=report["summary"],
        case_results=report["cases"],
    )
    return report["summary"] | {"cases": report["cases"]}
