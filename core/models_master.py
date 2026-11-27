"""
Master Data Models for Omni Lead Discovery & Creator Intelligence Engine.
Defines normalized entities matching the 22-table relational schema.
Uses immutable UUIDs and strictly enforces separation between Intent Scoring and Outreach Approval.
"""
import uuid
from datetime import datetime
from enum import Enum
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


class AccountType(str, Enum):
    CREATOR = "CREATOR"
    MEDIA_BRAND = "MEDIA_BRAND"
    COMMUNITY = "COMMUNITY"
    COMPANY = "COMPANY"
    NEWSLETTER = "NEWSLETTER"
    PODCAST = "PODCAST"


class PlatformType(str, Enum):
    YOUTUBE = "YouTube"
    INSTAGRAM = "Instagram"
    TIKTOK = "TikTok"
    FACEBOOK = "Facebook"
    REDDIT = "Reddit"
    PINTEREST = "Pinterest"
    LINKEDIN = "LinkedIn"
    TWITTER_X = "Twitter/X"
    TELEGRAM = "Telegram"
    DISCORD = "Discord"
    SUBSTACK = "Substack"
    BEEHIIV = "Beehiiv"
    TWITCH = "Twitch"
    THREADS = "Threads"
    BLOG_WEBSITE = "Blog/Website"
    TRADING_FORUM = "Trading Forum"
    PODCAST = "Podcast"
    BLUESKY = "Bluesky"
    GITHUB = "GitHub"
    MASTODON = "Mastodon"


class TradingAssetClass(str, Enum):
    FUTURES = "FUTURES"
    FOREX = "FOREX"
    CRYPTO = "CRYPTO"
    STOCKS_OPTIONS = "STOCKS_OPTIONS"
    MULTI_ASSET = "MULTI_ASSET"
    UNKNOWN = "UNKNOWN"


class AudienceReachGrade(str, Enum):
    GRADE_A = "A"    # Ratio > 30% (Hyperactive / High reach)
    GRADE_B = "B"    # Ratio 10% - 30% (Solid reach)
    GRADE_C = "C"    # Ratio 3% - 10% (Low relative reach)
    DEAD = "DEAD"    # Ratio < 3% (Dormant)


class LeadTier(str, Enum):
    TIER_S = "S" # Top 1% (High reach, perfect match, explicit invite)
    TIER_A = "A" # Top 5%
    TIER_B = "B" # Good standard partner
    TIER_C = "C" # Lower priority
    TIER_D = "D" # Archive / Low priority


class DataQualityStatus(str, Enum):
    OBSERVED = "OBSERVED"           # Directly harvested from public profile
    CALCULATED = "CALCULATED"       # Computed deterministically (ratios, statistics)
    ESTIMATED = "ESTIMATED"         # Approximation
    INFERRED = "INFERRED"           # Algorithmically inferred (e.g. classification)
    SELF_REPORTED = "SELF_REPORTED" # Self-declared by creator in bio/text
    VERIFIED = "VERIFIED"           # Cross-checked against ground truth
    UNKNOWN = "UNKNOWN"             # Not known / unobserved


class CreatorMasterRecord(BaseModel):
    creator_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    canonical_name: str
    first_name: Optional[str] = None
    account_type: AccountType = AccountType.CREATOR
    full_public_business_name: Optional[str] = None
    business_entity_name: Optional[str] = None
    business_entity_type: Optional[str] = None
    business_country: Optional[str] = None
    management_agency: Optional[str] = None
    management_contact_url: Optional[str] = None
    parent_brand: Optional[str] = None
    overall_status: str = "ACTIVE"
    # Recursive Discovery & Provenance Fields
    discovery_parent_id: Optional[str] = None
    discovery_root_keyword: Optional[str] = None
    discovery_depth: int = 0
    discovery_path: Optional[str] = None
    network_expansion_yield: int = 0
    discovery_source_confidence: float = 1.0
    created_at: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


class PlatformAccountRecord(BaseModel):
    account_id: str
    creator_id: str
    platform: PlatformType
    platform_native_id: Optional[str] = None
    handle: Optional[str] = None
    canonical_url: str
    avatar_url: Optional[str] = None
    banner_url: Optional[str] = None
    verified_badge: bool = False
    primary_language: Optional[str] = None
    account_creation_date: Optional[str] = None
    account_age_days: Optional[int] = None
    identity_match_confidence: float = 1.0


class PerformanceSnapshotRecord(BaseModel):
    account_id: str
    follower_count: Optional[int] = None
    total_views: Optional[int] = None
    total_content_count: Optional[int] = None
    recent_avg_views: Optional[int] = None
    recent_median_views: Optional[int] = None
    recent_min_views: Optional[int] = None
    recent_max_views: Optional[int] = None
    views_p25: Optional[int] = None
    views_p75: Optional[int] = None
    views_p90: Optional[int] = None
    views_standard_deviation: Optional[float] = None
    views_to_sub_ratio: Optional[float] = None
    audience_reach_grade: Optional[AudienceReachGrade] = None
    audience_authenticity: str = "UNKNOWN" # Public data cannot prove bot absence
    long_form_avg_views: Optional[int] = None
    short_form_avg_views: Optional[int] = None
    livestream_avg_views: Optional[int] = None
    recent_avg_likes: Optional[int] = None
    recent_avg_comments: Optional[int] = None
    likes_to_views_ratio: Optional[float] = None
    comments_to_views_ratio: Optional[float] = None
    engagement_rate_by_views: Optional[float] = None
    last_content_date: Optional[str] = None
    days_since_last_content: Optional[int] = None
    content_frequency_monthly: Optional[float] = None
    activity_status: str = "ACTIVE"
    performance_sample_size: Optional[int] = None


class ContentItemRecord(BaseModel):
    content_id: str
    account_id: str
    platform_native_content_id: Optional[str] = None
    title: str
    content_url: str
    published_at: Optional[str] = None
    view_count: Optional[int] = None
    like_count: Optional[int] = None
    comment_count: Optional[int] = None
    duration_seconds: Optional[int] = None
    content_format: Optional[str] = "LONG_FORM"
    description_snippet: Optional[str] = None
    detected_sponsors: List[str] = Field(default_factory=list)
    affiliate_links: List[str] = Field(default_factory=list)


class CreatorTopicsRecord(BaseModel):
    creator_id: str
    prop_trading_relevance_score: Optional[float] = None
    forex_relevance_score: Optional[float] = None
    futures_relevance_score: Optional[float] = None
    crypto_relevance_score: Optional[float] = None
    investing_relevance_score: Optional[float] = None
    quant_finance_relevance_score: Optional[float] = None
    wealth_creation_score: Optional[float] = None
    economics_relevance_score: Optional[float] = None
    trading_psychology_score: Optional[float] = None
    algorithmic_trading_score: Optional[float] = None
    technical_analysis_score: Optional[float] = None
    fundamental_analysis_score: Optional[float] = None
    trading_asset_class: TradingAssetClass = TradingAssetClass.UNKNOWN
    topic_distribution: Dict[str, float] = Field(default_factory=dict)
    dominant_keywords: List[str] = Field(default_factory=list)
    semantic_similarity_score: Optional[float] = None
    topic_classification_confidence: Optional[float] = None


class CreatorSponsorRecord(BaseModel):
    creator_id: str
    account_id: Optional[str] = None
    sponsor_name: str
    sponsor_category: str = "PROP_FIRM"
    is_prop_firm: bool = True
    affiliate_code: Optional[str] = None
    affiliate_url: Optional[str] = None
    evidence_url: Optional[str] = None
    detection_confidence: float = 1.0


class CreatorProductRecord(BaseModel):
    creator_id: str
    product_category: str
    platform_used: str
    product_name: Optional[str] = None
    product_url: Optional[str] = None
    public_price: Optional[float] = None
    member_count: Optional[int] = None


class BusinessContactRecord(BaseModel):
    creator_id: str
    account_id: Optional[str] = None
    contact_type: str = "EMAIL" # EMAIL, CONTACT_PORTAL, MANAGEMENT_URL, TELEGRAM_DM, TECHNICAL_FEED_OWNER
    contact_value: str
    source_url: str
    is_primary: bool = True
    email_syntax_valid: Optional[bool] = None # RFC 5322 syntax validity
    email_domain_has_mx: Optional[bool] = None # DNS MX record verified
    verification_status: str = "SYNTAX_VALIDATED" # SYNTAX_VALIDATED, MX_CONFIRMED, UNVERIFIED, TECHNICAL_FEED_OWNER
    contact_purpose: str = "PARTNERSHIP" # PARTNERSHIP, BUSINESS_GENERAL, PRESS, TECHNICAL_HOSTING
    provenance: DataQualityStatus = DataQualityStatus.OBSERVED
    confidence_score: float = 1.0


class CreatorNetworkEdgeRecord(BaseModel):
    source_creator_id: str
    target_creator_id: Optional[str] = None
    edge_type: str = "LINKS_TO" # LINKS_TO, CO_HOSTS, INTERVIEWED, RECOMMENDS, COMMUNITY_LINK
    target_url: str
    target_platform: Optional[str] = None
    target_handle: Optional[str] = None
    confidence: float = 1.0


class PartnershipInvitationRecord(BaseModel):
    creator_id: str
    account_id: Optional[str] = None
    partnership_intent_detected: bool = True
    invitation_statement: str
    proof_snippet: str
    source_url: str
    partnership_type: str = "Content Partnership"
    partnership_intent_score: int
    offer_scope_match: str = "POSSIBLE_MATCH"
    score_breakdown_json: Optional[str] = None


class LegalReviewRecord(BaseModel):
    creator_id: str
    legal_category: str = "YELLOW"
    legal_review_status: str = "PENDING_REVIEW"
    outreach_approved: bool = False # STRENG DEFAULT FALSE: Intent Score does not mean automatic send authorization!
    contact_permission_basis: Optional[str] = None
    do_not_contact: bool = False
    opt_out_timestamp: Optional[str] = None
    contact_restriction_reason: Optional[str] = None
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[str] = None


class CreatorScoreRecord(BaseModel):
    creator_id: str
    niche_relevance_score: float = 0.0
    reach_score: float = 0.0
    engagement_score: float = 0.0
    commercial_alignment_score: float = 0.0
    partnership_intent_score: float = 0.0
    free_collaboration_fit_score: float = 50.0
    research_content_fit_score: float = 50.0
    strategic_partner_score: float = 0.0
    overall_lead_score: float = 0.0
    lead_tier: LeadTier = LeadTier.TIER_B
    recommended_partnership_type: str = "Brand Partnership"
    recommended_resource_type: str = "Research Data / Tools"


# Alias for compatibility
StrategicLeadScoreRecord = CreatorScoreRecord


class FullCreatorProfileBundle(BaseModel):
    creator: CreatorMasterRecord
    account: PlatformAccountRecord
    performance: PerformanceSnapshotRecord
    content_items: List[ContentItemRecord] = Field(default_factory=list)
    topics: Optional[CreatorTopicsRecord] = None
    sponsors: List[CreatorSponsorRecord] = Field(default_factory=list)
    products: List[CreatorProductRecord] = Field(default_factory=list)
    contacts: List[BusinessContactRecord] = Field(default_factory=list)
    network_edges: List[CreatorNetworkEdgeRecord] = Field(default_factory=list)
    invitation: Optional[PartnershipInvitationRecord] = None
    legal_review: Optional[LegalReviewRecord] = None
    score: Optional[CreatorScoreRecord] = None
