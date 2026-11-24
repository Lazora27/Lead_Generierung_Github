"""
Legal Classifier & Gatekeeper.
Enforces strict UWG compliance rules before any lead is released for outreach.
"""
from typing import Dict, Any, Tuple
from .models import Lead, LegalCategory, LegalReviewStatus, ScoringResult


class LegalClassifier:
    """
    Enforces compliance policies and provides legal risk verdicts.
    """

    @staticmethod
    def classify_and_apply(lead: Lead, result: ScoringResult) -> Lead:
        """
        Applies scoring results to lead and determines initial review status.
        """
        lead.partnership_intent_score = result.score
        lead.score_breakdown = result.breakdown
        lead.legal_category = result.category
        
        # Determine Legal Review Status
        if result.category == LegalCategory.GREEN:
            # High intent score and explicit invitation: Ready for final human sign-off
            lead.legal_review_status = LegalReviewStatus.APPROVED
            if not lead.notes:
                lead.notes = f"Auto-Approved: {result.legal_justification}"
        elif result.category == LegalCategory.YELLOW:
            # Needs manual individual review
            lead.legal_review_status = LegalReviewStatus.PENDING
            lead.notes = f"Pending Manual Review: {result.legal_justification}"
        else: # RED
            lead.legal_review_status = LegalReviewStatus.REJECTED
            lead.notes = f"Rejected: {', '.join(result.rejection_reasons)}"
            
        return lead

    @staticmethod
    def can_contact(lead: Lead) -> Tuple[bool, str]:
        """
        Strict gatekeeper: Is this lead legally permissible to contact via email?
        """
        # 1. Check Opt-Out status
        if lead.opt_out_status:
            return False, "STOP: Der Creator hat widersprochen (Opt-Out aktiv)."

        # 2. Check Legal Category
        if lead.legal_category == LegalCategory.RED:
            return False, "STOP: Lead befindet sich in Kategorie ROT (Keine ausreichende Rechtsgrundlage)."

        # 3. Check Review Status
        if lead.legal_review_status != LegalReviewStatus.APPROVED:
            return False, f"PAUSE: Lead ist noch nicht freigegeben (Status: {lead.legal_review_status.value})."

        # 4. Check Email presence
        if not lead.business_email or "@" not in lead.business_email:
            return False, "STOP: Keine valide geschäftliche E-Mail hinterlegt."

        return True, "FREIGEGEBEN: Kontaktaufnahme unter Berücksichtigung des konkreten Kooperationsangebots zulässig."
