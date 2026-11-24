"""
Core logic for Lead Models, Intent Scoring and Legal Classification.
"""
from .models import (
    Lead,
    LegalCategory,
    LegalReviewStatus,
    Platform,
    PartnershipType,
    IntentScoreBreakdown,
    ScoringResult,
)
from .intent_scorer import PartnershipIntentScorer
from .legal_classifier import LegalClassifier
from .email_extractor import extract_clean_emails, is_valid_business_email

__all__ = [
    "Lead",
    "LegalCategory",
    "LegalReviewStatus",
    "Platform",
    "PartnershipType",
    "IntentScoreBreakdown",
    "ScoringResult",
    "PartnershipIntentScorer",
    "LegalClassifier",
    "extract_clean_emails",
    "is_valid_business_email",
]
