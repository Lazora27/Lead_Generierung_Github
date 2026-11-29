"""Non-overridable P0 Compliance Gate.

Strictly separates legal/compliance admissibility from commercial attractiveness.
A high commercial or reach score can NEVER override an opt-out, missing evidence,
or unverified contact status.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class ComplianceDecision:
    allowed_for_outreach: bool
    gate_status: str  # APPROVED | MANUAL_REVIEW | BLOCKED
    risk_level: str   # LOW | MEDIUM | HIGH
    reasons: List[str] = field(default_factory=list)
    requires_human_review: bool = True


class ComplianceGate:
    """Independent legal/compliance gatekeeper that cannot be overridden by commercial scores."""

    @staticmethod
    def evaluate(
        *,
        opt_out: bool = False,
        legal_category: str = "YELLOW",
        evidence_quote: Optional[str] = None,
        source_url: Optional[str] = None,
        business_email: Optional[str] = None,
        email_deliverability_score: Optional[int] = None,
        explicit_invitation: bool = False,
        human_approved: bool = False,
    ) -> ComplianceDecision:
        reasons: List[str] = []
        cat = (legal_category or "YELLOW").upper()

        if opt_out:
            return ComplianceDecision(
                allowed_for_outreach=False,
                gate_status="BLOCKED",
                risk_level="HIGH",
                reasons=["Opt-out active: contact strictly prohibited."],
                requires_human_review=False,
            )

        if cat == "RED":
            return ComplianceDecision(
                allowed_for_outreach=False,
                gate_status="BLOCKED",
                risk_level="HIGH",
                reasons=["Legal category is RED (no valid § 7 UWG / B2B basis)."],
                requires_human_review=False,
            )

        if not business_email or "@" not in business_email:
            return ComplianceDecision(
                allowed_for_outreach=False,
                gate_status="BLOCKED",
                risk_level="HIGH",
                reasons=["No valid business email available."],
                requires_human_review=False,
            )

        if email_deliverability_score is not None and email_deliverability_score < 30:
            return ComplianceDecision(
                allowed_for_outreach=False,
                gate_status="BLOCKED",
                risk_level="HIGH",
                reasons=[f"Email deliverability too low ({email_deliverability_score}/100)."],
                requires_human_review=False,
            )

        has_evidence = bool((evidence_quote or "").strip()) and bool((source_url or "").strip())
        if not has_evidence:
            reasons.append("Missing verifiable evidence quote and/or source URL.")
            return ComplianceDecision(
                allowed_for_outreach=False,
                gate_status="MANUAL_REVIEW",
                risk_level="MEDIUM",
                reasons=reasons,
                requires_human_review=True,
            )

        if cat == "GREEN" and explicit_invitation and human_approved:
            return ComplianceDecision(
                allowed_for_outreach=True,
                gate_status="APPROVED",
                risk_level="LOW",
                reasons=["Explicit partnership invitation + verified evidence + human sign-off."],
                requires_human_review=False,
            )

        if cat == "GREEN" and explicit_invitation:
            reasons.append("GREEN with explicit evidence, awaiting final human sign-off.")
        else:
            reasons.append("YELLOW / implicit signal: requires manual legal review before outreach.")

        return ComplianceDecision(
            allowed_for_outreach=False,
            gate_status="MANUAL_REVIEW",
            risk_level="MEDIUM" if cat == "YELLOW" else "LOW",
            reasons=reasons,
            requires_human_review=True,
        )
