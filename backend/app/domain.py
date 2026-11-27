from typing import Optional

from .interventions import INTERVENTIONS
from .models import AnalysisResponse, CrisisHotline, CrisisResourcesResponse


def build_crisis_response() -> AnalysisResponse:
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
    """Map (node, sublabel) to arc position (1-8) on the 8-node Rewire loop."""
    arc_mapping = {
        "Stress": (1, "Stress — Physiological Activation"),
        "Procrastination": (3, "Procrastination — Avoidance Pattern"),
        "Anxiety": (2, "Anxiety — Coping Struggle"),
        "Overwhelm": (2, "Overwhelm — Coping Struggle"),
        "Numbness": (7, "Numbness — Low Self-Esteem"),
        "Shame": (8, "Shame — Loop Restart"),
        "Isolation": (8, "Isolation — Shame Context"),
        "Restlessness": (6, "Restlessness — Trapped Activation"),
    }

    base_pos, base_label = arc_mapping.get(node, (1, "Unknown Node"))

    if node == "Anxiety":
        if sublabel in ["Hypervigilance", "Panic"]:
            return (5, "Node 5 of 8 — Hypervigilance")
        return (2, "Node 2 of 8 — Coping Struggle (Anxious)")
    if node == "Overwhelm":
        if sublabel in ["Scattered", "Cognitive Overload"]:
            return (2, "Node 2 of 8 — Coping Struggle (Overwhelmed)")
        return (4, "Node 4 of 8 — Neglecting Needs")
    if node == "Stress":
        if sublabel in ["Burnout", "Burnt-out"]:
            return (4, "Node 4 of 8 — Neglecting Needs (Burnout)")
        return (1, "Node 1 of 8 — Stress")

    short_label = base_label.split(" — ")[1] if " — " in base_label else base_label
    return (base_pos, f"Node {base_pos} of 8 — {short_label}")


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


def personalize_education_text(
    education_text: str,
    education_depth: str,
    personal_loop,
    intervention_effectiveness: dict | None,
    breaker_title: str | None,
) -> str:
    """Personalize education text with the user's loop pattern and effectiveness history."""
    if not education_text or not personal_loop or not personal_loop.most_common_entry:
        return education_text

    most_common = personal_loop.most_common_entry
    if education_depth == "introduce":
        return f"For YOUR {most_common} pattern, {education_text[0].lower()}{education_text[1:]}"

    if education_depth == "reinforce":
        if intervention_effectiveness and breaker_title in intervention_effectiveness:
            percentage = intervention_effectiveness[breaker_title].percentage
            return (
                f"{education_text}\n\n"
                f"For you, {breaker_title} works {percentage}% of the time based on your history."
            )
        return f"{education_text}\n\nThis is particularly important for your {most_common} pattern."

    if education_depth == "deepen":
        context_text = f"In your {most_common} cycle, {education_text[0].lower()}{education_text[1:]}"
        if intervention_effectiveness and breaker_title in intervention_effectiveness:
            percentage = intervention_effectiveness[breaker_title].percentage
            context_text += (
                f"\n\nYour track record shows this works {percentage}% of the time, "
                "making it a proven strategy for your pattern."
            )
        return context_text

    return education_text
