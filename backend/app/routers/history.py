import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request

from .. import main as app_main
from ..ai import generate_weekly_narrative
from ..models import InsightResponse, WeeklyNarrativeResponse
from ..repository import Repository

logger = logging.getLogger(__name__)
router = APIRouter()


def _db_dep(request: Request) -> Repository:
    override = request.app.dependency_overrides.get(app_main.get_db)
    if override is not None:
        return override()
    return app_main.get_db(request)


@router.get("/insight", response_model=InsightResponse)
async def get_insight(request: Request, db: Repository = Depends(_db_dep)):
    request_id = getattr(request.state, "request_id", "")
    try:
        stats = db.get_ai_insight()
    except Exception:
        logger.error("Insight retrieval failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Insight service temporarily unavailable")

    weekly_activity = db.get_weekly_activity()
    practice_stats = (
        db.get_practice_stats()
        if hasattr(db, "get_practice_stats")
        else {"practice_streak": 0, "days_practiced_this_week": 0}
    )
    profile = (
        db.get_user_profile()
        if hasattr(db, "get_user_profile")
        else {"values": [], "identity_statement": ""}
    )
    user_values = profile.get("values") or []
    identity_statement = profile.get("identity_statement") or None
    advanced_patterns = (
        db.get_advanced_patterns()
        if hasattr(db, "get_advanced_patterns")
        else {"peak_time_window": None, "pre_loop_signal": None}
    )

    if not stats:
        return {
            "message": "Welcome! Start journaling to track your resilience.",
            "success_rate": 0,
            "top_loop": "None",
            "trend": "unknown",
            "streak": 0,
            "missing_need": None,
            "trigger_count": 0,
            "weekly_activity": weekly_activity,
            "practice_streak": int(practice_stats.get("practice_streak", 0)),
            "days_practiced_this_week": int(practice_stats.get("days_practiced_this_week", 0)),
            "values_nudge": None,
            "identity_statement": identity_statement,
            "peak_time_window": advanced_patterns.get("peak_time_window"),
            "pre_loop_signal": advanced_patterns.get("pre_loop_signal"),
            "environment_audit_prompt": False,
        }

    loop_count = stats.get("count", 0)
    top_loop = stats.get("top_loop", "None")
    values_nudge = (
        f"This {top_loop} loop pulls you away from {user_values[0]} — reconnect with your anchor."
        if user_values and top_loop and top_loop != "None"
        else None
    )
    return {
        "message": stats.get(
            "coaching_message",
            f"You've disrupted {loop_count} patterns in your top loop. Keep going!",
        ),
        "success_rate": round(float(stats.get("success_rate", 0)), 2),
        "top_loop": top_loop,
        "trend": stats.get("trend", "unknown"),
        "streak": int(stats.get("streak", 0)),
        "missing_need": stats.get("missing_need"),
        "trigger_count": int(stats.get("trigger_count", 0)),
        "weekly_activity": weekly_activity,
        "practice_streak": int(practice_stats.get("practice_streak", 0)),
        "days_practiced_this_week": int(practice_stats.get("days_practiced_this_week", 0)),
        "values_nudge": values_nudge,
        "identity_statement": identity_statement,
        "peak_time_window": advanced_patterns.get("peak_time_window"),
        "pre_loop_signal": advanced_patterns.get("pre_loop_signal"),
        "environment_audit_prompt": bool(loop_count >= 5),
    }


@router.get("/loop-path")
async def get_loop_path(
    days: int = 30,
    request: Request = None,
    db: Repository = Depends(_db_dep),
):
    if not app_main.FEATURE_LOOP_PATH:
        raise HTTPException(status_code=404, detail="Loop path feature not enabled")
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        path = db.get_loop_path(days=days)
        analysis = db.analyze_loop_path(days=days)
        return {"path": path, "analysis": analysis}
    except Exception:
        logger.error("Loop path retrieval failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Loop path service unavailable")


@router.get("/history")
async def get_history(
    request: Request,
    db: Repository = Depends(_db_dep),
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 500,
):
    request_id = getattr(request.state, "request_id", "")
    try:
        return db.get_history(start_date=start_date, end_date=end_date, limit=limit)
    except Exception:
        logger.error("History retrieval failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="History service temporarily unavailable")


@router.get("/weekly-summary")
async def get_weekly_summary(
    week_start: str = Query(..., description="ISO 8601 date, e.g. 2026-04-29"),
    request: Request = None,
    db: Repository = Depends(_db_dep),
):
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        return db.get_weekly_summary(week_start=week_start)
    except Exception:
        logger.error("Weekly summary retrieval failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Weekly summary service unavailable")


@router.get("/stats")
async def get_stats(request: Request, db: Repository = Depends(_db_dep)):
    request_id = getattr(request.state, "request_id", "")
    try:
        return db.get_trend_stats()
    except Exception:
        logger.error("Stats retrieval failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Stats service temporarily unavailable")


@router.delete("/reset")
async def reset_database(x_confirm_reset: str = Header(None), db: Repository = Depends(_db_dep)):
    if x_confirm_reset != "CONFIRM":
        raise HTTPException(
            status_code=400,
            detail="Missing or invalid X-Confirm-Reset header. Send 'X-Confirm-Reset: CONFIRM' to proceed.",
        )
    if db.reset_all_data():
        return {"status": "Database reset successful"}
    raise HTTPException(status_code=503, detail="Database unavailable")


@router.get("/weekly-narrative", response_model=WeeklyNarrativeResponse)
async def get_weekly_narrative(
    request: Request = None,
    db: Repository = Depends(_db_dep),
):
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        stats = db.get_ai_insight() or {}
        practice_stats = (
            db.get_practice_stats()
            if hasattr(db, "get_practice_stats")
            else {"practice_streak": 0}
        )
        advanced = (
            db.get_advanced_patterns()
            if hasattr(db, "get_advanced_patterns")
            else {"peak_time_window": None, "pre_loop_signal": None}
        )
        summary = {
            "top_loop": stats.get("top_loop", "None"),
            "success_rate": stats.get("success_rate", 0),
            "practice_streak": practice_stats.get("practice_streak", 0),
            "peak_time_window": advanced.get("peak_time_window"),
            "pre_loop_signal": advanced.get("pre_loop_signal"),
        }
        narrative = generate_weekly_narrative(summary)
        return {
            "narrative": narrative,
            "peak_time_window": advanced.get("peak_time_window"),
            "pre_loop_signal": advanced.get("pre_loop_signal"),
        }
    except Exception:
        logger.error("Weekly narrative generation failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Weekly narrative service unavailable")


@router.get("/export")
async def export_journey(
    request: Request = None,
    db: Repository = Depends(_db_dep),
):
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "insight": db.get_ai_insight() or {},
            "history": db.get_history(limit=500),
            "thought_records": db.get_thought_records(limit=100),
            "practice_stats": (
                db.get_practice_stats(limit=50)
                if hasattr(db, "get_practice_stats")
                else {}
            ),
            "profile": (
                db.get_user_profile()
                if hasattr(db, "get_user_profile")
                else {}
            ),
            "environment_audit": (
                db.get_environment_audit()
                if hasattr(db, "get_environment_audit")
                else {}
            ),
        }
    except Exception:
        logger.error("Export failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Export service unavailable")
