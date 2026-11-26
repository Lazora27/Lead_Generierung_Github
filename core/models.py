"""
Data models for the Lead Generation & Partnership Intent Engine.
Defines all fields required for § 7 UWG legal audit documentation.
"""
from datetime import datetime
from enum import Enum
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


class Platform(str, Enum):
    YOUTUBE = "YouTube"
    INSTAGRAM = "Instagram"
    TWITTER = "Twitter/X"
    WEBSITE = "Website/Blog"
    LINKTREE = "Linktree/Beacons"
    TIKTOK = "TikTok"
    LINKEDIN = "LinkedIn"
    OTHER = "Other"


class LegalCategory(str, Enum):
    GREEN = "GREEN"    # 🟢 Konkrete, passende Kooperationseinladung (Zur Kontaktaufnahme freigegeben)
    YELLOW = "YELLOW"  # 🟡 Allgemeine geschäftliche Einladung (Individuelle Prüfung erforderlich)
    RED = "RED"        # 🔴 Keine Einladung, unpassend, oder Widerspruch (Keine unaufgeforderte E-Mail)


class LegalReviewStatus(str, Enum):
    PENDING = "Pending Review"
    APPROVED = "Approved"
    REJECTED = "Rejected"
    REQUIRES_LAWYER = "Requires Legal Counsel"


class PartnershipType(str, Enum):
    CONTENT = "Content Partnership"
    RESEARCH_DATA = "Research & Data Partnership"
    SPONSORSHIP = "Sponsorship"
    COMMUNITY_RESOURCE = "Community Resource"
    GENERAL_COLLAB = "General Collaboration"
    UNKNOWN = "Unknown / Unclear"


class IntentScoreBreakdown(BaseModel):
    """
    Detailed point breakdown matching the 100-point specification.
    """
    invitation_to_collaborate: int = Field(default=0, ge=-100, le=25, description="Ausdrückliche Einladung zu Kooperationen (max 25)")
    invitation_via_email: int = Field(default=0, ge=-100, le=25, description="Ausdrückliche Einladung per E-Mail (max 25)")
    content_partnership_interest: int = Field(default=0, ge=0, le=20, description="Interesse an Content-Partnerschaften (max 20)")
    research_and_data_interest: int = Field(default=0, ge=0, le=15, description="Interesse an Research und Daten (max 15)")
    niche_relevance: int = Field(default=0, ge=0, le=10, description="Passende thematische Zielgruppe (max 10)")
    recency_bonus: int = Field(default=0, ge=0, le=5, description="Aktualität der Kooperationseinladung (max 5)")

    @property
    def total(self) -> int:
        score = (
            self.invitation_to_collaborate
            + self.invitation_via_email
            + self.content_partnership_interest
            + self.research_and_data_interest
            + self.niche_relevance
            + self.recency_bonus
        )
        return max(0, min(100, score))


class ScoringResult(BaseModel):
    score: int = Field(ge=0, le=100)
    category: LegalCategory
    breakdown: IntentScoreBreakdown
    matched_phrases: List[str] = Field(default_factory=list)
    rejection_reasons: List[str] = Field(default_factory=list)
    quality_warnings: List[str] = Field(default_factory=list)
    recommended_outreach_angle: Optional[str] = None
    legal_justification: str


class Lead(BaseModel):
    """
    Lead record with complete audit trail according to German UWG requirements.
    """
    id: Optional[int] = None
    creator_name: str = Field(description="Name or handle of creator / publisher")
    platform: Platform = Field(default=Platform.YOUTUBE)
    channel_or_profile_url: str = Field(default="")
    business_email: str = Field(description="Extracted or declared business email")
    
    # Legal Audit Trail (§ 7 UWG Documentation)
    partnership_statement: str = Field(description="Exakter Wortlaut der Einladung (Exact invitation quote)")
    source_url: str = Field(description="Herkunft des Nachweises (Source URL where statement was found)")
    proof_snippet: str = Field(default="", description="Text context around statement / excerpt")
    screenshot_path: Optional[str] = Field(default=None, description="Path to captured screenshot for audit")
    discovery_date: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    
    # Classification & Scoring
    partnership_type: PartnershipType = Field(default=PartnershipType.GENERAL_COLLAB)
    partnership_intent_score: int = Field(default=0, ge=0, le=100)
    score_breakdown: Optional[IntentScoreBreakdown] = None
    legal_category: LegalCategory = Field(default=LegalCategory.YELLOW)
    legal_review_status: LegalReviewStatus = Field(default=LegalReviewStatus.PENDING)
    
    # Compliance & Opt-Out
    opt_out_status: bool = Field(default=False, description="Dokumentation eines eventuellen Widerspruchs")
    outreach_status: str = Field(default="Not Contacted", description="Not Contacted, Queued, Contacted, Responded, Bounced")
    notes: Optional[str] = Field(default="")

    def to_dict(self) -> Dict[str, Any]:
        d = self.model_dump()
        if self.score_breakdown:
            d["score_breakdown"] = self.score_breakdown.model_dump()
        return d
