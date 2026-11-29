"""Multidimensional Lead & Creator Scoring Engine.

Separates commercial attractiveness, audience fit, contact quality,
evidence confidence, and data freshness from the non-overridable
ComplianceGate so high reach never overrides legal admissibility.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from core.compliance_gate import ComplianceDecision, ComplianceGate

_FINANCE_DACH_KEYWORDS = (
    "trading", "forex", "crypto", "aktien", "börse", "etf", "finanzen",
    "prop firm", "ftmo", "funded", "broker", "invest", "wealth", "kmu",
    "mittelstand", "b2b", "software", "saas", "ki", "ai", "automation",
)

_MONETIZATION_SIGNALS = (
    "sponsor", "affiliate", "partner", "promo", "code", "rabatt",
    "broker", "prop", "kooperation", "werbung", "anzeige",
)


@dataclass
class MultidimensionalScore:
    partnership_intent_score: int
    commercial_value_score: int
    audience_relevance_score: int
    contact_quality_score: int
    evidence_confidence_score: int
    data_freshness_score: int
    composite_priority_score: int
    compliance_gate: ComplianceDecision
    rationale: List[str] = field(default_factory=list)


def _clamp(val: float) -> int:
    return max(0, min(100, int(round(val))))


def score_commercial_value(
    *,
    subscribers: int = 0,
    avg_views: int = 0,
    posts_per_month: float = 0.0,
    text: str = "",
) -> int:
    """Score real commercial potential (views & cadence outweigh raw sub count)."""
    # Actual reach via avg_views (log-scaled up to 45 pts; 8k views ~37 pts, 50k+ ~45 pts)
    if avg_views > 0:
        view_pts = min(45.0, (math.log10(avg_views + 1) / math.log10(50001)) * 45.0)
    elif subscribers > 0:
        view_pts = min(20.0, (math.log10(subscribers + 1) / math.log10(200001)) * 20.0)
    else:
        view_pts = 0.0

    # Engagement health: view-to-subscriber ratio (up to 25 pts)
    ratio_pts = 0.0
    if subscribers > 0 and avg_views > 0:
        ratio = avg_views / subscribers
        if ratio >= 0.5:
            ratio_pts = 25.0
        elif ratio >= 0.2:
            ratio_pts = 18.0
        elif ratio >= 0.05:
            ratio_pts = 10.0
        else:
            ratio_pts = 3.0

    # Publishing cadence (up to 15 pts)
    cadence_pts = min(15.0, max(0.0, posts_per_month) * 1.2)

    # Existing monetization / sponsor familiarity (up to 15 pts)
    lower = (text or "").lower()
    hits = sum(1 for kw in _MONETIZATION_SIGNALS if kw in lower)
    monetization_pts = min(15.0, hits * 5.0)

    return _clamp(view_pts + ratio_pts + cadence_pts + monetization_pts)


def score_audience_relevance(text: str = "", niche: str = "") -> int:
    combined = f"{niche} {text}".lower()
    hits = sum(1 for kw in _FINANCE_DACH_KEYWORDS if kw in combined)
    if hits >= 5:
        return 95
    if hits >= 3:
        return 80
    if hits >= 2:
        return 60
    if hits == 1:
        return 35
    return 10


def score_contact_quality(
    *,
    business_email: Optional[str] = None,
    email_deliverability_score: Optional[int] = None,
    has_website: bool = False,
    has_social_corroboration: bool = False,
) -> int:
    if not business_email or "@" not in business_email:
        return 10 if has_website else 0
    pts = 40
    if email_deliverability_score is not None:
        pts += int(round(email_deliverability_score * 0.4))
    else:
        pts += 20
    if has_website:
        pts += 10
    if has_social_corroboration:
        pts += 10
    return _clamp(pts)


def score_evidence_confidence(
    *,
    evidence_quote: Optional[str] = None,
    source_url: Optional[str] = None,
    corroborating_sources: int = 1,
) -> int:
    pts = 0
    if (evidence_quote or "").strip():
        pts += 45
    if (source_url or "").strip():
        pts += 35
    if corroborating_sources >= 2:
        pts += min(20, (corroborating_sources - 1) * 10)
    return _clamp(pts)


def evaluate_multidimensional(
    *,
    partnership_intent_score: int,
    subscribers: int = 0,
    avg_views: int = 0,
    posts_per_month: float = 0.0,
    text: str = "",
    niche: str = "",
    business_email: Optional[str] = None,
    email_deliverability_score: Optional[int] = None,
    has_website: bool = False,
    has_social_corroboration: bool = False,
    evidence_quote: Optional[str] = None,
    source_url: Optional[str] = None,
    corroborating_sources: int = 1,
    days_since_active: int = 0,
    opt_out: bool = False,
    legal_category: str = "YELLOW",
    explicit_invitation: bool = False,
    human_approved: bool = False,
) -> MultidimensionalScore:
    """Compute all 6 dimensions + non-overridable ComplianceGate."""
    intent = _clamp(partnership_intent_score)
    commercial = score_commercial_value(
        subscribers=subscribers,
        avg_views=avg_views,
        posts_per_month=posts_per_month,
        text=text,
    )
    audience = score_audience_relevance(text=text, niche=niche)
    contact = score_contact_quality(
        business_email=business_email,
        email_deliverability_score=email_deliverability_score,
        has_website=has_website,
        has_social_corroboration=has_social_corroboration,
    )
    evidence = score_evidence_confidence(
        evidence_quote=evidence_quote,
        source_url=source_url,
        corroborating_sources=corroborating_sources,
    )
    freshness = _clamp(max(10, 100 - max(0, days_since_active) * 0.5))

    composite = _clamp(
        0.25 * intent
        + 0.25 * commercial
        + 0.20 * audience
        + 0.15 * contact
        + 0.10 * evidence
        + 0.05 * freshness
    )

    gate = ComplianceGate.evaluate(
        opt_out=opt_out,
        legal_category=legal_category,
        evidence_quote=evidence_quote,
        source_url=source_url,
        business_email=business_email,
        email_deliverability_score=email_deliverability_score,
        explicit_invitation=explicit_invitation,
        human_approved=human_approved,
    )

    rationale = [
        f"Intent={intent}, Commercial={commercial}, Audience={audience}, Contact={contact}, Evidence={evidence}, Freshness={freshness}",
        f"ComplianceGate={gate.gate_status} (allowed={gate.allowed_for_outreach})",
    ]
    return MultidimensionalScore(
        partnership_intent_score=intent,
        commercial_value_score=commercial,
        audience_relevance_score=audience,
        contact_quality_score=contact,
        evidence_confidence_score=evidence,
        data_freshness_score=freshness,
        composite_priority_score=composite,
        compliance_gate=gate,
        rationale=rationale,
    )
