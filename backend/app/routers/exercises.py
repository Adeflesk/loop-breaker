import logging
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from .. import main as app_main
from ..models import (
    DailyCheckRequest,
    EnvironmentAuditRequest,
    EnvironmentAuditResponse,
    PracticeSessionRequest,
    PracticeStatsResponse,
    ThoughtRecordRequest,
    ThoughtRecordResponse,
    UserProfileRequest,
    UserProfileResponse,
)
from ..repository import Repository

logger = logging.getLogger(__name__)
router = APIRouter()


def _db_dep(request: Request) -> Repository:
    override = request.app.dependency_overrides.get(app_main.get_db)
    if override is not None:
        return override()
    return app_main.get_db(request)


@router.post("/daily-check", status_code=201)
async def create_daily_check(
    body: DailyCheckRequest,
    request: Request = None,
    db: Repository = Depends(_db_dep),
):
    if not app_main.FEATURE_DAILY_CHECK:
        raise HTTPException(status_code=404, detail="Daily check feature not enabled")
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        success = db.create_daily_check(
            sleep_hours=body.sleep_hours,
            hydration_rating=body.hydration_rating,
            food_quality=body.food_quality,
            movement_minutes=body.movement_minutes,
            stress_level=body.stress_level,
        )
        if success:
            return {"status": "recorded"}
        raise HTTPException(status_code=503, detail="Daily check recording failed")
    except HTTPException:
        raise
    except Exception:
        logger.error("Daily check creation failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Daily check service unavailable")


@router.get("/daily-check-correlation")
async def get_daily_check_correlation(
    days: int = Query(30, ge=7, le=365),
    request: Request = None,
    db: Repository = Depends(_db_dep),
):
    if not app_main.FEATURE_DAILY_CHECK:
        raise HTTPException(status_code=404, detail="Daily check feature not enabled")
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        return db.get_daily_check_correlation(days=days)
    except Exception:
        logger.error("Daily check correlation failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Daily check correlation service unavailable")


@router.post("/thought-record", status_code=201)
async def create_thought_record(
    body: ThoughtRecordRequest, request: Request, db: Repository = Depends(_db_dep)
):
    request_id = getattr(request.state, "request_id", "")
    try:
        success = db.create_thought_record(
            situation=body.situation,
            automatic_thought=body.automatic_thought,
            evidence_for=body.evidence_for,
            evidence_against=body.evidence_against,
            balanced_thought=body.balanced_thought,
            linked_node=body.linked_node,
        )
        if success:
            return {"status": "created"}
        raise HTTPException(status_code=503, detail="Thought record creation failed")
    except Exception:
        logger.error("Thought record creation failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Thought record service temporarily unavailable")


@router.get("/thought-records", response_model=List[ThoughtRecordResponse])
async def get_thought_records(
    limit: int = 20, offset: int = 0, request: Request = None, db: Repository = Depends(_db_dep)
):
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        return db.get_thought_records(limit=limit, offset=offset)
    except Exception:
        logger.error("Thought records retrieval failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Thought records service temporarily unavailable")


@router.post("/practice", status_code=201)
async def create_practice_session(
    body: PracticeSessionRequest,
    request: Request = None,
    db: Repository = Depends(_db_dep),
):
    if not app_main.FEATURE_DAILY_PRACTICE:
        raise HTTPException(status_code=404, detail="Daily practice feature not enabled")
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        success = db.create_practice_session(
            intention=body.intention,
            gratitude=body.gratitude,
            breathing_seconds=body.breathing_seconds,
        )
        if success:
            return {"status": "recorded"}
        raise HTTPException(status_code=503, detail="Practice session recording failed")
    except HTTPException:
        raise
    except Exception:
        logger.error("Practice session creation failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Practice service unavailable")


@router.get("/practice-stats", response_model=PracticeStatsResponse)
async def get_practice_stats(
    limit: int = Query(10, ge=1, le=100),
    request: Request = None,
    db: Repository = Depends(_db_dep),
):
    if not app_main.FEATURE_DAILY_PRACTICE:
        raise HTTPException(status_code=404, detail="Daily practice feature not enabled")
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        return db.get_practice_stats(limit=limit)
    except Exception:
        logger.error("Practice stats retrieval failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Practice stats service unavailable")


@router.post("/profile")
async def save_profile(
    body: UserProfileRequest,
    request: Request = None,
    db: Repository = Depends(_db_dep),
):
    if not app_main.FEATURE_IDENTITY_LAYER:
        raise HTTPException(status_code=404, detail="Identity layer feature not enabled")
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        success = db.save_user_profile(
            values=body.values,
            identity_statement=body.identity_statement,
        )
        if success:
            return {"status": "saved"}
        raise HTTPException(status_code=503, detail="Profile save failed")
    except HTTPException:
        raise
    except Exception:
        logger.error("Profile save failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Profile service unavailable")


@router.get("/profile", response_model=UserProfileResponse)
async def get_profile(
    request: Request = None,
    db: Repository = Depends(_db_dep),
):
    if not app_main.FEATURE_IDENTITY_LAYER:
        raise HTTPException(status_code=404, detail="Identity layer feature not enabled")
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        return db.get_user_profile()
    except Exception:
        logger.error("Profile retrieval failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Profile service unavailable")


@router.post("/environment-audit")
async def save_environment_audit(
    body: EnvironmentAuditRequest,
    request: Request = None,
    db: Repository = Depends(_db_dep),
):
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        success = db.save_environment_audit(
            target_loop=body.target_loop,
            checked_items=body.checked_items,
            custom_friction_step=body.custom_friction_step,
        )
        if success:
            return {"status": "saved"}
        raise HTTPException(status_code=503, detail="Environment audit save failed")
    except HTTPException:
        raise
    except Exception:
        logger.error("Environment audit save failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Environment audit service unavailable")


@router.get("/environment-audit", response_model=EnvironmentAuditResponse)
async def get_environment_audit(
    request: Request = None,
    db: Repository = Depends(_db_dep),
):
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        return db.get_environment_audit()
    except Exception:
        logger.error("Environment audit retrieval failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Environment audit service unavailable")
