import logging
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from .. import main as app_main
from ..models import FeedbackRequest, JournalEntryResponse, JournalOutcomeRequest
from ..repository import Repository

logger = logging.getLogger(__name__)
router = APIRouter()


def _db_dep(request: Request) -> Repository:
    override = request.app.dependency_overrides.get(app_main.get_db)
    if override is not None:
        return override()
    return app_main.get_db(request)


@router.post("/feedback")
async def receive_feedback(
    body: FeedbackRequest, request: Request, db: Repository = Depends(_db_dep)
):
    request_id = getattr(request.state, "request_id", "")
    try:
        needs_payload = body.needs_check or body.halt_results
        try:
            db.resolve_intervention(body.success, needs_payload, outcome_type=body.outcome_type)
        except TypeError:
            db.resolve_intervention(body.success, needs_payload)
        return {"status": "recorded"}
    except Exception:
        logger.error("Feedback recording failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Feedback service temporarily unavailable")


@router.get("/journal-entries", response_model=List[JournalEntryResponse])
async def get_journal_entries(
    limit: int = Query(50, ge=1, le=500),
    request: Request = None,
    db: Repository = Depends(_db_dep),
):
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        return db.get_journal_entries(limit=limit)
    except Exception:
        logger.error("Journal entries fetch failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Journal unavailable")


@router.patch("/journal-entries/{entry_id}/outcome", status_code=200)
async def record_journal_outcome(
    entry_id: str,
    body: JournalOutcomeRequest,
    request: Request = None,
    db: Repository = Depends(_db_dep),
):
    request_id = getattr(request.state, "request_id", "") if request else ""
    if body.outcome not in ("helped", "didn't help", "neutral"):
        raise HTTPException(
            status_code=422,
            detail="outcome must be 'helped', 'didn't help', or 'neutral'",
        )
    try:
        success = db.record_journal_outcome(entry_id=entry_id, outcome=body.outcome, notes=body.notes)
        if not success:
            raise HTTPException(status_code=503, detail="Journal outcome service unavailable")
        return {"status": "recorded"}
    except HTTPException:
        raise
    except Exception:
        logger.error("Journal outcome failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Journal outcome service unavailable")
