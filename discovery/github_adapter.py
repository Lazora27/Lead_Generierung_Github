"""
GitHub Quant & Algorithmic Trading Discovery Adapter.
Zero-license-cost discovery using official GitHub Public Search API.
Discovers algo-traders, quant researchers, backtesting framework authors, and MQL5/Python developers.
"""
import uuid
import urllib.request
import urllib.parse
import json
import logging
from typing import List, Dict, Any, Optional

from core.models_master import (
    FullCreatorProfileBundle,
    CreatorMasterRecord,
    PlatformAccountRecord,
    PerformanceSnapshotRecord,
    BusinessContactRecord,
    PartnershipInvitationRecord,
    LegalReviewRecord,
    CreatorScoreRecord,
    PlatformType,
    AccountType,
    AudienceReachGrade,
    LeadTier,
    TradingAssetClass
)
from database.storage_master import MasterLeadRepository
from core.intent_scorer import PartnershipIntentScorer
from core.email_extractor import extract_clean_emails, clean_email
from intelligence.topic_classifier import TopicClassifier

logger = logging.getLogger("GitHubAdapter")


class GitHubDiscoveryAdapter:
    """
    Discovers quant & algorithmic traders, Python/MQL5 bot developers, and financial backtest creators.
    """

    REPO_SEARCH_ENDPOINT = "https://api.github.com/search/repositories"
    USER_SEARCH_ENDPOINT = "https://api.github.com/search/users"

    def __init__(self, repo: Optional[MasterLeadRepository] = None):
        self.repo = repo or MasterLeadRepository()
        self.scorer = PartnershipIntentScorer()

    def search_quant_repositories(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Searches GitHub for top trading and backtesting repositories.
        """
        full_query = f"{query} trading"
        params = {
            "q": full_query,
            "sort": "stars",
            "order": "desc",
            "per_page": limit
        }
        url = f"{self.REPO_SEARCH_ENDPOINT}?{urllib.parse.urlencode(params)}"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) OmniLeadResearch/1.0",
            "Accept": "application/vnd.github.v3+json"
        }
        req = urllib.request.Request(url, headers=headers)

        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode('utf-8'))
                    return data.get("items", [])
        except Exception as e:
            logger.error(f"Error querying GitHub search for '{query}': {e}")

        return []

    def extract_repo_creator_bundle(self, item: Dict[str, Any], persist: bool = True) -> Optional[FullCreatorProfileBundle]:
        """
        Transforms raw GitHub repository item into FullCreatorProfileBundle.
        """
        owner = item.get("owner", {})
        owner_login = owner.get("login")
        owner_id = str(owner.get("id"))
        owner_url = owner.get("html_url")
        avatar_url = owner.get("avatar_url")
        repo_name = item.get("name")
        description = item.get("description") or ""
        stars = item.get("stargazers_count", 0)
        language = item.get("language")

        existing_creator_id = self.repo.find_creator_by_platform_id("GITHUB", owner_id)
        creator_id = existing_creator_id or str(uuid.uuid4())
        account_id = f"gh_{owner_login}"

        # 1. Creator Master Record
        creator = CreatorMasterRecord(
            creator_id=creator_id,
            canonical_name=owner_login,
            account_type=AccountType.CREATOR,
            full_public_business_name=f"{owner_login} ({repo_name})",
            overall_status="ACTIVE"
        )

        # 2. Account Record
        account = PlatformAccountRecord(
            account_id=account_id,
            creator_id=creator_id,
            platform=PlatformType.GITHUB,
            platform_native_id=owner_id,
            handle=f"@{owner_login}",
            canonical_url=owner_url,
            avatar_url=avatar_url,
            verified_badge=False
        )

        # 3. Performance Snapshot
        reach_grade = AudienceReachGrade.GRADE_A if stars >= 500 else (AudienceReachGrade.GRADE_B if stars >= 50 else AudienceReachGrade.GRADE_C)
        perf = PerformanceSnapshotRecord(
            account_id=account_id,
            follower_count=stars,
            audience_reach_grade=reach_grade
        )

        # 4. Contacts (Bio & Description emails)
        contacts = []
        raw_emails = extract_clean_emails(description)
        for e in raw_emails:
            ce = clean_email(e)
            if ce:
                contacts.append(BusinessContactRecord(
                    creator_id=creator_id,
                    account_id=account_id,
                    contact_type="EMAIL",
                    contact_value=ce,
                    source_url=item.get("html_url", owner_url),
                    is_primary=True,
                    email_syntax_valid=True,
                    verification_status="SYNTAX_VALIDATED",
                    contact_purpose="PARTNERSHIP"
                ))

        # 5. Partnership Intent Scoring
        combined_text = f"{description} {repo_name} {language or ''}"
        intent_res = self.scorer.score_text(combined_text)
        invitation = None
        if intent_res["intent_score"] > 0:
            invitation = PartnershipInvitationRecord(
                creator_id=creator_id,
                account_id=account_id,
                partnership_intent_detected=True,
                invitation_statement=description[:250],
                proof_snippet=description[:150],
                source_url=item.get("html_url", owner_url),
                partnership_type="Quantitative Research & Strategy Collaboration",
                partnership_intent_score=intent_res["intent_score"],
                offer_scope_match=intent_res["offer_scope_match"],
                score_breakdown_json=json.dumps(intent_res["breakdown"])
            )

        # 6. Legal Review
        legal = LegalReviewRecord(
            creator_id=creator_id,
            legal_category=intent_res["legal_category"],
            legal_review_status="PENDING_REVIEW",
            outreach_approved=False
        )

        # 7. Strategic Score
        score = CreatorScoreRecord(
            creator_id=creator_id,
            reach_score=min(stars / 10.0, 100.0),
            research_content_fit_score=90.0, # High affinity for backtesting and quantitative models
            overall_lead_score=round(min((stars / 20.0) + (intent_res["intent_score"] * 0.6) + 30.0, 100.0), 1),
            lead_tier=LeadTier.TIER_A if stars >= 500 else LeadTier.TIER_B
        )

        # Thematic Topic Classification
        topics = TopicClassifier.classify(creator_id, f"{repo_name} {description} {language or ''}")

        bundle = FullCreatorProfileBundle(
            creator=creator,
            account=account,
            performance=perf,
            topics=topics,
            contacts=contacts,
            invitation=invitation,
            legal_review=legal,
            score=score
        )

        if persist:
            self.repo.save_creator_bundle(bundle)

        return bundle

    def discover_quant_creators(self, query: str = "algorithmic trading", limit: int = 10) -> List[FullCreatorProfileBundle]:
        """
        Discovers quant creators and persists them into the database.
        """
        items = self.search_quant_repositories(query, limit=limit)
        bundles = []
        for it in items:
            b = self.extract_repo_creator_bundle(it, persist=True)
            if b:
                bundles.append(b)
        return bundles
