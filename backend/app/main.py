import hmac
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import List, Optional

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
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

from .ai import DEFAULT_GEMINI_MODEL, generate_weekly_narrative, query_local_ai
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
    CrisisHotline,
    CrisisResourcesResponse,
    DailyCheckRequest,
    EnvironmentAuditRequest,
    EnvironmentAuditResponse,
    FeedbackRequest,
    InsightResponse,
    InterventionStats,
    JournalEntryResponse,
    JournalOutcomeRequest,
    PersonalLoopContext,
    PracticeSessionRequest,
    PracticeStatsResponse,
    ThoughtRecordRequest,
    ThoughtRecordResponse,
    UserProfileRequest,
    UserProfileResponse,
    WeeklyNarrativeResponse,
)
from .routers import exercises as exercises_router
from .routers import history as history_router
from .routers import journal as journal_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.db = create_db_manager()
    app.state.crisis_service = CrisisSafetyService()

    # Initialize Sentry if DSN is provided and sentry_sdk is installed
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


def _build_crisis_response() -> AnalysisResponse:
    """Build crisis response with hotline resources."""
    return AnalysisResponse(
        detected_node="Crisis",
        sublabel=None,
        emotion_sublabel=None,
        confidence=1.0,
        reasoning="Crisis keywords detected",
        risk_level="high",
        loop_detected=False,
        intervention_title="Crisis Resources",
        intervention_task="Reach out to a crisis hotline for immediate support",
        education_info="Crisis support is available 24/7",
        crisis_detected=True,
        detected_keywords=[],  # Will be populated in endpoint
        crisis_resources=CrisisResourcesResponse(
            message="We're concerned about your safety. Please reach out for support:",
            hotlines=[
                CrisisHotline(
                    name="Samaritans Ireland",
                    phone="116 123",
                    url="https://www.samaritans.org/ireland/samaritans-ireland/",
                    available="24/7",
                ),
                CrisisHotline(
                    name="Text About It (Ireland)",
                    text="Text HELLO to 50808",
                    url="https://textaboutit.ie",
                    available="24/7",
                ),
                CrisisHotline(
                    name="988 Suicide & Crisis Lifeline",
                    phone="988",
                    url="https://988lifeline.org",
                    available="24/7",
                ),
                CrisisHotline(
                    name="Crisis Text Line",
                    text="Text HOME to 741741",
                    url="https://www.crisistextline.org",
                    available="24/7",
                ),
                CrisisHotline(
                    name="International Association for Suicide Prevention",
                    url="https://www.iasp.info/resources/Crisis_Centres/",
                    note="Find resources in your country",
                ),
            ],
            emergency="If you are in immediate danger, call 112 or 999 (Ireland/UK), 911 (US), or your local emergency number",
        ),
        journal_entry_id=None,
    )


def compute_arc_position(node: str, sublabel: Optional[str]) -> tuple:
    """
    Map (node, sublabel) to arc position (1-8) on the 8-node Rewire loop.

    Returns: (position: int, label: str)
    """
    ARC_MAPPING = {
        "Stress": (1, "Stress — Physiological Activation"),
        "Procrastination": (3, "Procrastination — Avoidance Pattern"),
        "Anxiety": (2, "Anxiety — Coping Struggle"),  # refined below
        "Overwhelm": (2, "Overwhelm — Coping Struggle"),  # refined below
        "Numbness": (7, "Numbness — Low Self-Esteem"),
        "Shame": (8, "Shame — Loop Restart"),
        "Isolation": (8, "Isolation — Shame Context"),
        "Restlessness": (6, "Restlessness — Trapped Activation"),
    }

    base_pos, base_label = ARC_MAPPING.get(node, (1, "Unknown Node"))

    # Refine position based on sublabel for multi-position states
    if node == "Anxiety":
        if sublabel in ["Hypervigilance", "Panic"]:
            return (5, "Node 5 of 8 — Hypervigilance")
        else:  # Worry, Dread
            return (2, "Node 2 of 8 — Coping Struggle (Anxious)")
    elif node == "Overwhelm":
        if sublabel in ["Scattered", "Cognitive Overload"]:
            return (2, "Node 2 of 8 — Coping Struggle (Overwhelmed)")
        else:  # Paralysis
            return (4, "Node 4 of 8 — Neglecting Needs")
    elif node == "Stress":
        if sublabel in ["Burnout", "Burnt-out"]:
            return (4, "Node 4 of 8 — Neglecting Needs (Burnout)")
        else:  # Overload, Tension, Urgency
            return (1, "Node 1 of 8 — Stress")

    return (base_pos, f"Node {base_pos} of 8 — {base_label.split(' — ')[1] if ' — ' in base_label else base_label}")


def get_alternatives(state: str, sublabel: str | None) -> list[dict]:
    """Return fallback interventions for the given state from the catalog."""
    state_entry = INTERVENTIONS.get(state)
    if not state_entry:
        return []
    if isinstance(state_entry, dict) and "alternatives" in state_entry:
        return list(state_entry["alternatives"])
    return []


def rank_interventions_by_effectiveness(
    default_breaker: dict,
    alternatives: list[dict],
    effectiveness_data: dict | None,
) -> tuple[dict, list[dict]]:
    """Promote the highest-performing intervention when outcome history exists.

    Untested options receive a neutral 50% prior so a proven winner (>50%)
    can take the primary slot and a proven underperformer (<50%) yields to
    untested or higher-scoring alternatives, while ties preserve catalog order.
    """
    if not effectiveness_data:
        return default_breaker, list(alternatives)[:2]

    candidates = [default_breaker, *alternatives]

    def _score(idx_item: tuple[int, dict]) -> tuple[int, int, int]:
        idx, item = idx_item
        stats = effectiveness_data.get(item.get("title", ""))
        if isinstance(stats, dict) and stats.get("total", 0) > 0:
            return (int(stats.get("percentage", 0)), int(stats.get("total", 0)), -idx)
        return (50, 0, -idx)

    ranked = [item for _, item in sorted(enumerate(candidates), key=_score, reverse=True)]
    primary = dict(ranked[0])
    if not primary.get("education") and default_breaker.get("education"):
        primary["education"] = default_breaker["education"]
    if not primary.get("type") and default_breaker.get("type"):
        primary["type"] = default_breaker["type"]
    return primary, ranked[1:3]


@app.post("/analyze", response_model=AnalysisResponse)
async def analyze_behavior(body: AnalysisRequest, request: Request, db: BehavioralStateManager = Depends(get_db)):
    request_id = getattr(request.state, "request_id", "")

    # ===== NEW: Crisis Detection =====
    if FEATURE_CRISIS_SAFETY:
        is_crisis, keywords = app.state.crisis_service.detect_crisis(body.user_text)

        if is_crisis:
            # Log to audit table (do not log raw client IP address for privacy)
            user_id = None
            crisis_audit_id = db.log_crisis_event(
                user_id=user_id,
                user_id=None,
                keywords=keywords,
                detected_state=None,  # Not yet classified
                detected_state=None,
                ip_address=None,
            )

            # Save to journal with crisis flag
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

            # Log to Sentry
            logger.warning(
                "Crisis detected in journal entry",
                extra={
                    "event": "crisis_detected",
                    "keywords": keywords,
                    "crisis_audit_id": crisis_audit_id,
                    "entry_id": entry_id,
                },
            )

            # Return crisis response
            response = _build_crisis_response()
            response.detected_keywords = keywords
            response.journal_entry_id = entry_id
            return response

    # ===== Continue with normal flow (existing code) =====
    # 1. Get Intelligence from ai.py
    # Returns: {"detected_node": "...", "confidence": 0.0, "reasoning": "..."}
    prediction = await query_local_ai(body.user_text, request_id=request_id)

    # Ensure the node name matches our DB labels (Title Case)
    node = prediction["detected_node"].title()
    sublabel = (
        prediction.get("emotion_sublabel")
        or prediction.get("sublabel")
        or "General"
    )

    # 2. Fetch personal effectiveness history & select primary "Circuit Breaker"
    intervention_options = INTERVENTIONS.get(node)

    if intervention_options and None in intervention_options:
        # State has sublabel variants—try to match sublabel first, then None default
        default_breaker = intervention_options.get(sublabel) or intervention_options.get(None)
    else:
        # Regular intervention (no variants, or state not found)
        default_breaker = intervention_options or {
            "title": "General Check-in",
            "task": "Take a moment to breathe and observe your surroundings.",
            "education": "Checking in helps move from reactive patterns to conscious awareness."
            "education": "Checking in helps move from reactive patterns to conscious awareness.",
        }

    effectiveness_data = None
    intervention_effectiveness = None
    try:
        effectiveness_data = db.get_intervention_effectiveness(
            state=node,
            sublabel=sublabel
        )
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

    # 3. Log to Neo4j via db.py and check for behavioral loops
    # This stores the entry and links it to the Node and Intervention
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

    # 3b. Fetch personal loop context (non-blocking, non-critical)
    personal_loop = None

    try:
        loop_data = db.analyze_loop_path(days=30)
        if loop_data:
            personal_loop = PersonalLoopContext(
                most_common_entry=loop_data.get("most_common_entry"),
                cycle_length_hours=loop_data.get("cycle_length_hours"),
                where_in_cycle=loop_data.get("where_in_cycle")
                where_in_cycle=loop_data.get("where_in_cycle"),
            )
    except Exception:
        logger.warning("Failed to fetch loop pattern", exc_info=True)

    # 4. Compute arc position (8-node loop positioning)
    arc_pos, arc_label = compute_arc_position(node, sublabel)

    # 5. Build list of available intervention variants for this state/sublabel
    variants = None
    intervention_options = INTERVENTIONS.get(node)
    if intervention_options and None in intervention_options:
        # This state has sublabel variants
        variant_list = []
        for key, variant in intervention_options.items():
            if key is not None and isinstance(variant, dict) and "title" in variant:
                # Convert education dict to string (use "introduce" depth as default for variants display)
                variant_copy = dict(variant)
                if isinstance(variant_copy.get("education"), dict):
                    variant_copy["education"] = variant_copy["education"].get("introduce", "")
                variant_list.append(variant_copy)
        if len(variant_list) > 1:
            variants = variant_list

    # 6. Populate MSC steps for Shame interventions (always-on)
    msc_steps = None
    shame_safety_alert = None
    if node == "Shame":
        raw_steps = INTERVENTIONS.get("Shame", {}).get("msc_steps")
        if raw_steps:
            # Convert education dicts to strings (use "introduce" depth for MSC display)
            msc_steps = []
            for step in raw_steps:
                step_copy = dict(step)
                if isinstance(step_copy.get("education"), dict):
                    step_copy["education"] = step_copy["education"].get("introduce", "")
                msc_steps.append(step_copy)

        # Shame safety alert: check if 3+ times in 24h
        try:
            shame_count = db.get_shame_count_24h()
            shame_safety_alert = shame_count >= 3
        except Exception:
            logger.error("Shame count check failed", exc_info=True, extra={"request_id": request_id})
            shame_safety_alert = False

    # 6a. Populate ranked alternatives for "This isn't helping" cycling
    alternatives = [AlternativeIntervention(**alt) for alt in raw_alternatives] if raw_alternatives else None

    # 6b. Determine education depth from DB seen_count (when flag enabled) or default to "introduce"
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
        # else: "introduce" (0 or 1)

    # Select education text from depth-based dict
    if isinstance(breaker.get("education"), dict):
        education_text = breaker["education"].get(
            education_depth,
            breaker["education"].get("introduce", "")
            breaker["education"].get("introduce", ""),
        )
    else:
        # Fallback for old-style single-string education
        education_text = breaker.get("education", "")

    # 6c. Personalize education_info with user loop and effectiveness data
    if education_text:
        if education_depth == "introduce" and personal_loop and personal_loop.most_common_entry:
            most_common = personal_loop.most_common_entry
            # Add context about their specific loop pattern
            if education_text:
                education_text = f"For YOUR {most_common} pattern, {education_text[0].lower()}{education_text[1:]}"
    education_text = personalize_education_text(
        education_text=education_text,
        education_depth=education_depth,
        personal_loop=personal_loop,
        intervention_effectiveness=intervention_effectiveness,
        breaker_title=breaker.get("title"),
    )

        elif education_depth == "reinforce" and personal_loop and personal_loop.most_common_entry:
            most_common = personal_loop.most_common_entry
            # Add effectiveness reference if available
            if intervention_effectiveness and breaker.get("title") in intervention_effectiveness:
                stats = intervention_effectiveness[breaker["title"]]
                percentage = stats.percentage
                education_text = f"{education_text}\n\nFor you, {breaker['title']} works {percentage}% of the time based on your history."
            else:
                education_text = f"{education_text}\n\nThis is particularly important for your {most_common} pattern."

        elif education_depth == "deepen" and personal_loop and personal_loop.most_common_entry:
            most_common = personal_loop.most_common_entry
            # Add both context and effectiveness for deeper dives
            context_text = f"In your {most_common} cycle, {education_text[0].lower()}{education_text[1:]}" if education_text else ""
            if intervention_effectiveness and breaker.get("title") in intervention_effectiveness:
                stats = intervention_effectiveness[breaker["title"]]
                percentage = stats.percentage
                context_text += f"\n\nYour track record shows this works {percentage}% of the time, making it a proven strategy for your pattern."
            education_text = context_text

    # 6d. Extract movement protocol if feature flag enabled
    movement_protocol = None
    if FEATURE_MOVEMENT_PROTOCOLS:
        state_catalog = INTERVENTIONS.get(node, {})
        # Sublabel-variant states store interventions under sublabel keys
        if isinstance(state_catalog.get(sublabel), dict) and "movement" in state_catalog.get(sublabel, {}):
            movement_protocol = state_catalog[sublabel]["movement"]
        elif "movement" in state_catalog:
            movement_protocol = state_catalog["movement"]

    # 7. Save journal entry for persistence and outcome tracking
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
        # Non-critical; do not propagate

    # 7b. Compute Phase 8 early warning & environmental audit prompt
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

    # 8. Return the full payload to Flutter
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

    # After return, increment seen_count (non-blocking)
    try:
        db.increment_intervention_seen_count(breaker["title"])
    except Exception:
        pass  # Non-critical
        pass

    return response_data


@app.get("/insight", response_model=InsightResponse)
async def get_insight(request: Request, db: BehavioralStateManager = Depends(get_db)):
    request_id = getattr(request.state, "request_id", "")
    try:
        stats = db.get_ai_insight()
    except Exception:
        logger.error("Insight retrieval failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Insight service temporarily unavailable")
app.include_router(journal_router.router)
app.include_router(history_router.router)
app.include_router(exercises_router.router)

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

@app.get("/loop-path")
async def get_loop_path(
    days: int = 30,
    request: Request = None,
    db: BehavioralStateManager = Depends(get_db),
):
    if not FEATURE_LOOP_PATH:
        raise HTTPException(status_code=404, detail="Loop path feature not enabled")
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        path = db.get_loop_path(days=days)
        analysis = db.analyze_loop_path(days=days)
        return {"path": path, "analysis": analysis}
    except Exception:
        logger.error("Loop path retrieval failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Loop path service unavailable")


@app.get("/history")
async def get_history(
    request: Request,
    db: BehavioralStateManager = Depends(get_db),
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


@app.get("/weekly-summary")
async def get_weekly_summary(
    week_start: str = Query(..., description="ISO 8601 date, e.g. 2026-04-29"),
    request: Request = None,
    db: BehavioralStateManager = Depends(get_db),
):
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        return db.get_weekly_summary(week_start=week_start)
    except Exception:
        logger.error("Weekly summary retrieval failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Weekly summary service unavailable")


@app.post("/daily-check", status_code=201)
async def create_daily_check(
    body: DailyCheckRequest,
    request: Request = None,
    db: BehavioralStateManager = Depends(get_db),
):
    if not FEATURE_DAILY_CHECK:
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


@app.get("/daily-check-correlation")
async def get_daily_check_correlation(
    days: int = Query(30, ge=7, le=365),
    request: Request = None,
    db: BehavioralStateManager = Depends(get_db),
):
    if not FEATURE_DAILY_CHECK:
        raise HTTPException(status_code=404, detail="Daily check feature not enabled")
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        return db.get_daily_check_correlation(days=days)
    except Exception:
        logger.error("Daily check correlation failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Daily check correlation service unavailable")


@app.post("/feedback")
async def receive_feedback(body: FeedbackRequest, request: Request, db: BehavioralStateManager = Depends(get_db)):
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


@app.get("/journal-entries", response_model=List[JournalEntryResponse])
async def get_journal_entries(
    limit: int = Query(50, ge=1, le=500),
    request: Request = None,
    db: BehavioralStateManager = Depends(get_db),
):
    """
    Returns saved journal entries in reverse chronological order.

    Query params:
    - limit: Max entries to return (1-500, default 50)

    Response: List of JournalEntry objects with raw text, analysis, and outcomes
    """
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        return db.get_journal_entries(limit=limit)
    except Exception:
        logger.error("Journal entries fetch failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Journal unavailable")


@app.patch("/journal-entries/{entry_id}/outcome", status_code=200)
async def record_journal_outcome(
    entry_id: str,
    body: JournalOutcomeRequest,
    request: Request = None,
    db: BehavioralStateManager = Depends(get_db),
):
    """
    Records the user's self-reported outcome on a journal entry.

    Path params:
    - entry_id: UUID of the journal entry

    Request body:
    {
      "outcome": "helped" | "didn't help" | "neutral",
      "notes": "optional user notes"
    }

    Response: {"status": "recorded"}
    """
    request_id = getattr(request.state, "request_id", "") if request else ""
    if body.outcome not in ("helped", "didn't help", "neutral"):
        raise HTTPException(
            status_code=422,
            detail="outcome must be 'helped', 'didn't help', or 'neutral'"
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


@app.get("/stats")
async def get_stats(request: Request, db: BehavioralStateManager = Depends(get_db)):
    request_id = getattr(request.state, "request_id", "")
    try:
        return db.get_trend_stats()
    except Exception:
        logger.error("Stats retrieval failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Stats service temporarily unavailable")


@app.delete("/reset")
async def reset_database(x_confirm_reset: str = Header(None), db: BehavioralStateManager = Depends(get_db)):
    if x_confirm_reset != "CONFIRM":
        raise HTTPException(
            status_code=400,
            detail="Missing or invalid X-Confirm-Reset header. Send 'X-Confirm-Reset: CONFIRM' to proceed.",
        )
    if db.reset_all_data():
        return {"status": "Database reset successful"}
    raise HTTPException(status_code=503, detail="Database unavailable")


@app.post("/thought-record", status_code=201)
async def create_thought_record(
    body: ThoughtRecordRequest, request: Request, db: BehavioralStateManager = Depends(get_db)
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


@app.get("/thought-records", response_model=List[ThoughtRecordResponse])
async def get_thought_records(
    limit: int = 20, offset: int = 0, request: Request = None, db: BehavioralStateManager = Depends(get_db)
):
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        return db.get_thought_records(limit=limit, offset=offset)
    except Exception:
        logger.error("Thought records retrieval failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Thought records service temporarily unavailable")


@app.post("/practice", status_code=201)
async def create_practice_session(
    body: PracticeSessionRequest,
    request: Request = None,
    db: BehavioralStateManager = Depends(get_db),
):
    if not FEATURE_DAILY_PRACTICE:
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


@app.get("/practice-stats", response_model=PracticeStatsResponse)
async def get_practice_stats(
    limit: int = Query(10, ge=1, le=100),
    request: Request = None,
    db: BehavioralStateManager = Depends(get_db),
):
    if not FEATURE_DAILY_PRACTICE:
        raise HTTPException(status_code=404, detail="Daily practice feature not enabled")
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        return db.get_practice_stats(limit=limit)
    except Exception:
        logger.error("Practice stats retrieval failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Practice stats service unavailable")


@app.post("/profile")
async def save_profile(
    body: UserProfileRequest,
    request: Request = None,
    db: BehavioralStateManager = Depends(get_db),
):
    if not FEATURE_IDENTITY_LAYER:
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


@app.get("/profile", response_model=UserProfileResponse)
async def get_profile(
    request: Request = None,
    db: BehavioralStateManager = Depends(get_db),
):
    if not FEATURE_IDENTITY_LAYER:
        raise HTTPException(status_code=404, detail="Identity layer feature not enabled")
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        return db.get_user_profile()
    except Exception:
        logger.error("Profile retrieval failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Profile service unavailable")


@app.post("/environment-audit")
async def save_environment_audit(
    body: EnvironmentAuditRequest,
    request: Request = None,
    db: BehavioralStateManager = Depends(get_db),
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


@app.get("/environment-audit", response_model=EnvironmentAuditResponse)
async def get_environment_audit(
    request: Request = None,
    db: BehavioralStateManager = Depends(get_db),
):
    request_id = getattr(request.state, "request_id", "") if request else ""
    try:
        return db.get_environment_audit()
    except Exception:
        logger.error("Environment audit retrieval failed", exc_info=True, extra={"request_id": request_id})
        raise HTTPException(status_code=503, detail="Environment audit service unavailable")


@app.get("/weekly-narrative", response_model=WeeklyNarrativeResponse)
async def get_weekly_narrative(
    request: Request = None,
    db: BehavioralStateManager = Depends(get_db),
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


@app.get("/export")
async def export_journey(
    request: Request = None,
    db: BehavioralStateManager = Depends(get_db),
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
