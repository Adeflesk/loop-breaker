import hmac
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # pragma: no cover
    pass

try:
    import sentry_sdk
except ImportError:
    sentry_sdk = None
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .ai import DEFAULT_GEMINI_MODEL, generate_weekly_narrative, query_local_ai  # noqa: F401
from .crisis import CrisisSafetyService
from .db import BehavioralStateManager, create_db_manager
from .domain import (
    build_crisis_response as _build_crisis_response,
    compute_arc_position,
    get_alternatives,
    personalize_education_text,
    rank_interventions_by_effectiveness,
)
from .interventions import INTERVENTIONS
from .models import (
    AlternativeIntervention,
    AnalysisRequest,
    AnalysisResponse,
    InterventionStats,
    PersonalLoopContext,
)
from .routers import exercises as exercises_router
from .routers import history as history_router
from .routers import journal as journal_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.db = create_db_manager()
    app.state.crisis_service = CrisisSafetyService()

    sentry_dsn = os.getenv("SENTRY_DSN", "")
    if sentry_dsn and sentry_sdk:
        sentry_sdk.init(dsn=sentry_dsn, traces_sample_rate=0.1)

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key:
        gemini_model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
        logger.info("AI Ready: Gemini API configured (model '%s').", gemini_model)
    else:
        try:
            url = os.getenv("OLLAMA_URL", "http://localhost:11434")
            async with httpx.AsyncClient() as client:
                response = await client.get(f"{url}/api/tags")
            models = [m["name"] for m in response.json().get("models", [])]

            target = os.getenv("OLLAMA_MODEL", "llama3.2:1b")
            if any(target in m for m in models):
                logger.info("AI Ready: Model '%s' is loaded.", target)
            else:
                logger.warning("AI: Model '%s' not found. Run 'ollama pull %s'", target, target)
        except Exception:
            logger.warning("AI: Ollama service not detected")

    yield

    app.state.db.close()


ALLOWED_ORIGINS = os.getenv(
    "ALLOWED_ORIGINS",
    "http://localhost:3000,http://localhost:8080,http://localhost:5173,"
    "http://127.0.0.1:3000,http://127.0.0.1:8080,http://127.0.0.1:5173",
).split(",")

# Phase 5 Feature Flags
FEATURE_SUBLABEL_ROUTING = os.getenv("FEATURE_SUBLABEL_ROUTING", "true").lower() == "true"
FEATURE_THOUGHT_RECORDS = os.getenv("FEATURE_THOUGHT_RECORDS", "false").lower() == "true"
FEATURE_SHAME_PROTOCOL = os.getenv("FEATURE_SHAME_PROTOCOL", "false").lower() == "true"
FEATURE_MOVEMENT_PROTOCOLS = os.getenv("FEATURE_MOVEMENT_PROTOCOLS", "false").lower() == "true"

# Crisis Safety Feature
FEATURE_CRISIS_SAFETY = os.getenv("FEATURE_CRISIS_SAFETY", "true").lower() == "true"

# Phase 6 Feature Flags
FEATURE_PROGRESSIVE_EDUCATION = os.getenv("FEATURE_PROGRESSIVE_EDUCATION", "true").lower() == "true"
FEATURE_LOOP_PATH = os.getenv("FEATURE_LOOP_PATH", "true").lower() == "true"
FEATURE_WEEKLY_TRACKING = os.getenv("FEATURE_WEEKLY_TRACKING", "true").lower() == "true"
FEATURE_DAILY_CHECK = os.getenv("FEATURE_DAILY_CHECK", "true").lower() == "true"

# Phase 7 Feature Flags
FEATURE_DAILY_PRACTICE = os.getenv("FEATURE_DAILY_PRACTICE", "true").lower() == "true"
FEATURE_IDENTITY_LAYER = os.getenv("FEATURE_IDENTITY_LAYER", "true").lower() == "true"

app = FastAPI(title="LoopBreaker AI Analysis Engine", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


_PROTECTED_API_PREFIXES = (
    "/analyze",
    "/insight",
    "/loop-path",
    "/history",
    "/weekly-summary",
    "/daily-check",
    "/daily-check-correlation",
    "/feedback",
    "/journal-entries",
    "/stats",
    "/reset",
    "/thought-record",
    "/thought-records",
    "/practice",
    "/practice-stats",
    "/profile",
    "/environment-audit",
    "/weekly-narrative",
    "/export",
)


@app.middleware("http")
async def passcode_auth_middleware(request: Request, call_next):
    configured_passcode = os.getenv("APP_PASSCODE", "").strip()
    if (
        configured_passcode
        and request.method != "OPTIONS"
        and request.url.path.startswith(_PROTECTED_API_PREFIXES)
    ):
        provided = request.headers.get("X-App-Passcode", "")
        if not hmac.compare_digest(provided, configured_passcode):
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or missing app passcode"},
            )
    return await call_next(request)


@app.get("/health")
async def health_check(
    db_ping: bool = Query(False, alias="db"),
    request: Request = None,
):
    if db_ping and request is not None:
        db = getattr(request.app.state, "db", None)
        if db is not None and hasattr(db, "ping"):
            return {"status": "ok", "db_available": bool(db.ping())}
        return {"status": "ok", "db_available": bool(getattr(db, "is_available", False))}
    return {"status": "ok"}


@app.get("/auth/status")
async def auth_status():
    return {"auth_required": bool(os.getenv("APP_PASSCODE", "").strip())}


_AUTH_MAX_ATTEMPTS = 5
_AUTH_WINDOW_SECONDS = 60
_auth_failures: dict[str, list[float]] = {}


def _get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").strip()
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


@app.post("/auth/verify")
async def auth_verify(payload: dict, request: Request):
    configured_passcode = os.getenv("APP_PASSCODE", "").strip()
    if not configured_passcode:
        return {"authenticated": True}

    client_ip = _get_client_ip(request)
    now = time.monotonic()
    recent = [
        ts for ts in _auth_failures.get(client_ip, []) if now - ts < _AUTH_WINDOW_SECONDS
    ]
    _auth_failures[client_ip] = recent
    if len(recent) >= _AUTH_MAX_ATTEMPTS:
        retry_after = max(1, int(_AUTH_WINDOW_SECONDS - (now - recent[0])))
        raise HTTPException(
            status_code=429,
            detail="Too many failed passcode attempts. Please wait and try again.",
            headers={"Retry-After": str(retry_after)},
        )

    provided = str(payload.get("passcode", ""))
    if hmac.compare_digest(provided, configured_passcode):
        _auth_failures.pop(client_ip, None)
        return {"authenticated": True}

    recent.append(now)
    _auth_failures[client_ip] = recent
    raise HTTPException(status_code=401, detail="Invalid passcode")


_NO_CACHE_WEB_PATHS = {
    "/",
    "/index.html",
    "/flutter_service_worker.js",
    "/flutter_bootstrap.js",
    "/main.dart.js",
    "/version.json",
    "/manifest.json",
}


@app.middleware("http")
async def log_requests(request: Request, call_next):
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id
    logger.info(
        "request.start",
        extra={
            "event": "request_start",
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
        },
    )
    start_time = time.perf_counter()
    response = await call_next(request)
    latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
    response.headers["X-Request-ID"] = request_id
    if request.url.path in _NO_CACHE_WEB_PATHS:
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    logger.info(
        "request.complete",
        extra={
            "event": "request_complete",
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "latency_ms": latency_ms,
        },
    )
    return response


def get_db(request: Request) -> BehavioralStateManager:
    return request.app.state.db


@app.post("/analyze", response_model=AnalysisResponse)
async def analyze_behavior(body: AnalysisRequest, request: Request, db: BehavioralStateManager = Depends(get_db)):
    request_id = getattr(request.state, "request_id", "")

    if FEATURE_CRISIS_SAFETY:
        is_crisis, keywords = app.state.crisis_service.detect_crisis(body.user_text)

        if is_crisis:
            crisis_audit_id = db.log_crisis_event(
                user_id=None,
                keywords=keywords,
                detected_state=None,
                ip_address=None,
            )

            entry_id = str(uuid.uuid4())
            db.save_journal_entry(
                entry_id=entry_id,
                raw_text=body.user_text,
                detected_state="Crisis",
                sublabel="",
                confidence=1.0,
                reasoning="Crisis keywords detected",
                risk_level="high",
                intervention_title="Crisis Resources",
                intervention_type="crisis",
                crisis_audit_id=crisis_audit_id,
            )

            logger.warning(
                "Crisis detected in journal entry",
                extra={
                    "event": "crisis_detected",
                    "keywords": keywords,
                    "crisis_audit_id": crisis_audit_id,
                    "entry_id": entry_id,
                },
            )

            response = _build_crisis_response()
            response.detected_keywords = keywords
            response.journal_entry_id = entry_id
            return response

    prediction = await query_local_ai(body.user_text, request_id=request_id)

    node = prediction["detected_node"].title()
    sublabel = (
        prediction.get("emotion_sublabel")
        or prediction.get("sublabel")
        or "General"
    )

    intervention_options = INTERVENTIONS.get(node)
    if intervention_options and None in intervention_options:
        default_breaker = intervention_options.get(sublabel) or intervention_options.get(None)
    else:
        default_breaker = intervention_options or {
            "title": "General Check-in",
            "task": "Take a moment to breathe and observe your surroundings.",
            "education": "Checking in helps move from reactive patterns to conscious awareness.",
        }

    effectiveness_data = None
    intervention_effectiveness = None
    try:
        effectiveness_data = db.get_intervention_effectiveness(state=node, sublabel=sublabel)
        if effectiveness_data:
            intervention_effectiveness = {
                key: InterventionStats(**value)
                for key, value in effectiveness_data.items()
            }
    except Exception:
        logger.warning("Failed to fetch intervention effectiveness", exc_info=True)

    all_alternatives = get_alternatives(node, sublabel)
    breaker, raw_alternatives = rank_interventions_by_effectiveness(
        default_breaker, all_alternatives, effectiveness_data
    )

    try:
        risk, is_loop = db.log_and_analyze(
            node,
            prediction["confidence"],
            breaker["title"],
            breaker["task"],
            sublabel=sublabel,
            intervention_type=breaker.get("type", "other"),
        )
    except Exception:
        logger.error("DB log failed in /analyze", exc_info=True, extra={"request_id": request_id})
        risk, is_loop = "Low", False

    personal_loop = None
    try:
        loop_data = db.analyze_loop_path(days=30)
        if loop_data:
            personal_loop = PersonalLoopContext(
                most_common_entry=loop_data.get("most_common_entry"),
                cycle_length_hours=loop_data.get("cycle_length_hours"),
                where_in_cycle=loop_data.get("where_in_cycle"),
            )
    except Exception:
        logger.warning("Failed to fetch loop pattern", exc_info=True)

    arc_pos, arc_label = compute_arc_position(node, sublabel)

    variants = None
    if intervention_options and None in intervention_options:
        variant_list = []
        for key, variant in intervention_options.items():
            if key is not None and isinstance(variant, dict) and "title" in variant:
                variant_copy = dict(variant)
                if isinstance(variant_copy.get("education"), dict):
                    variant_copy["education"] = variant_copy["education"].get("introduce", "")
                variant_list.append(variant_copy)
        if len(variant_list) > 1:
            variants = variant_list

    msc_steps = None
    shame_safety_alert = None
    if node == "Shame":
        raw_steps = INTERVENTIONS.get("Shame", {}).get("msc_steps")
        if raw_steps:
            msc_steps = []
            for step in raw_steps:
                step_copy = dict(step)
                if isinstance(step_copy.get("education"), dict):
                    step_copy["education"] = step_copy["education"].get("introduce", "")
                msc_steps.append(step_copy)

        try:
            shame_count = db.get_shame_count_24h()
            shame_safety_alert = shame_count >= 3
        except Exception:
            logger.error("Shame count check failed", exc_info=True, extra={"request_id": request_id})
            shame_safety_alert = False

    alternatives = [AlternativeIntervention(**alt) for alt in raw_alternatives] if raw_alternatives else None

    education_depth = "introduce"
    if FEATURE_PROGRESSIVE_EDUCATION:
        try:
            seen = db.get_intervention_seen_count(breaker["title"])
        except Exception:
            seen = 0
        if seen >= 5:
            education_depth = "deepen"
        elif seen >= 2:
            education_depth = "reinforce"

    if isinstance(breaker.get("education"), dict):
        education_text = breaker["education"].get(
            education_depth,
            breaker["education"].get("introduce", ""),
        )
    else:
        education_text = breaker.get("education", "")

    education_text = personalize_education_text(
        education_text=education_text,
        education_depth=education_depth,
        personal_loop=personal_loop,
        intervention_effectiveness=intervention_effectiveness,
        breaker_title=breaker.get("title"),
    )

    movement_protocol = None
    if FEATURE_MOVEMENT_PROTOCOLS:
        state_catalog = INTERVENTIONS.get(node, {})
        if isinstance(state_catalog.get(sublabel), dict) and "movement" in state_catalog.get(sublabel, {}):
            movement_protocol = state_catalog[sublabel]["movement"]
        elif "movement" in state_catalog:
            movement_protocol = state_catalog["movement"]

    entry_id = str(uuid.uuid4())
    try:
        db.save_journal_entry(
            entry_id=entry_id,
            raw_text=body.user_text,
            detected_state=node,
            sublabel=sublabel or "",
            confidence=prediction["confidence"],
            reasoning=prediction["reasoning"],
            risk_level=risk,
            intervention_title=breaker["title"],
            intervention_type=breaker.get("type", ""),
        )
    except Exception:
        logger.error("Journal entry save failed", exc_info=True, extra={"request_id": request_id})

    early_warning_message = None
    environment_audit_prompt = False
    try:
        advanced_patterns = (
            db.get_advanced_patterns()
            if hasattr(db, "get_advanced_patterns")
            else {}
        )
        if (
            not is_loop
            and advanced_patterns.get("pre_loop_signal")
            and advanced_patterns["pre_loop_signal"] == node
        ):
            early_warning_message = (
                f"Early Signal: {node} often precedes a high-risk loop for you. "
                "Interrupting here prevents escalation."
            )
    except Exception:
        pass

    response_data = {
        "detected_node": node,
        "sublabel": sublabel,
        "emotion_sublabel": sublabel,
        "confidence": prediction["confidence"],
        "reasoning": prediction["reasoning"],
        "risk_level": risk,
        "loop_detected": is_loop,
        "intervention_title": breaker["title"],
        "intervention_task": breaker["task"],
        "education_info": education_text,
        "education_depth": education_depth,
        "intervention_type": breaker.get("type"),
        "node_arc_position": arc_pos,
        "node_arc_label": arc_label,
        "intervention_variants": variants,
        "msc_steps": msc_steps,
        "shame_safety_alert": shame_safety_alert,
        "alternatives": alternatives,
        "movement_protocol": movement_protocol,
        "journal_entry_id": entry_id,
        "personal_loop": personal_loop,
        "intervention_effectiveness": intervention_effectiveness,
        "early_warning_message": early_warning_message,
        "environment_audit_prompt": environment_audit_prompt,
    }

    try:
        db.increment_intervention_seen_count(breaker["title"])
    except Exception:
        pass

    return response_data


app.include_router(journal_router.router)
app.include_router(history_router.router)
app.include_router(exercises_router.router)


if os.getenv("SERVE_STATIC_WEB", "false").lower() == "true":  # pragma: no cover
    default_web_dir = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "build", "web")
    )
    static_web_dir = os.getenv("STATIC_WEB_DIR", default_web_dir)
    if os.path.isdir(static_web_dir):
        app.mount("/", StaticFiles(directory=static_web_dir, html=True), name="static_web")
        logger.info("Serving static Flutter web app from %s", static_web_dir)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
