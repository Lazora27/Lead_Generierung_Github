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
from typing import List, Dict, Any, Optional, Callable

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
from scrapers.text_analyzer import TextAnalyzer
from intelligence.topic_classifier import TopicClassifier

logger = logging.getLogger("GitHubAdapter")


class GitHubDiscoveryAdapter:
    """
    Discovers quant & algorithmic traders, Python/MQL5 bot developers, and financial backtest creators.
    """

    REPO_SEARCH_ENDPOINT = "https://api.github.com/search/repositories"
    USER_SEARCH_ENDPOINT = "https://api.github.com/search/users"

    def __init__(
        self,
        repo: Optional[MasterLeadRepository] = None,
        user_profile_fetcher: Optional[Callable[[str], Optional[Dict[str, Any]]]] = None
    ):
        self.repo = repo or MasterLeadRepository()
        self.scorer = PartnershipIntentScorer()
        self.user_profile_fetcher = user_profile_fetcher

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

    def fetch_user_profile(self, login: str) -> Optional[Dict[str, Any]]:
        """
        Fetches public GitHub user profile metadata (bio, email, blog, followers)
        to enrich repository owner leads with creator contact details.
        Uses injected user_profile_fetcher when provided (for offline/test isolation).
        """
        if not login:
            return None
        if self.user_profile_fetcher is not None:
            try:
                return self.user_profile_fetcher(login)
            except Exception as e:
                logger.warning(f"Could not fetch GitHub user profile for '{login}': {e}")
                return None
        url = f"https://api.github.com/users/{urllib.parse.quote(login)}"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) OmniLeadResearch/1.0",
            "Accept": "application/vnd.github.v3+json"
        }
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    return json.loads(resp.read().decode('utf-8'))
        except Exception as e:
            logger.warning(f"Could not fetch GitHub user profile for '{login}': {e}")
        return None

    def extract_repo_creator_bundle(
        self,
        item: Dict[str, Any],
        persist: bool = True,
        user_data: Optional[Dict[str, Any]] = None
    ) -> Optional[FullCreatorProfileBundle]:
        """
        Transforms raw GitHub repository item (and optional user profile metadata)
        into FullCreatorProfileBundle.
        """
        owner = item.get("owner") or {}
        owner_login = owner.get("login")
        raw_owner_id = owner.get("id")
        if not owner_login or raw_owner_id is None or str(raw_owner_id).strip() == "":
            return None
        owner_id = str(raw_owner_id)
        owner_url = owner.get("html_url") or f"https://github.com/{owner_login}"
        avatar_url = owner.get("avatar_url")
        repo_name = item.get("name") or owner_login
        description = item.get("description") or ""
        stars = int(item.get("stargazers_count") or 0)
        language = item.get("language")

        profile = user_data or {}
        user_bio = profile.get("bio") or ""
        user_email = profile.get("email") or ""
        user_blog = (profile.get("blog") or "").strip()
        user_name = profile.get("name") or owner_login
        user_followers = int(profile.get("followers") or 0)
        reach_metric = max(stars, user_followers)

        existing_creator_id = self.repo.find_creator_by_platform_id("GITHUB", owner_id)
        creator_id = existing_creator_id or str(uuid.uuid4())
        account_id = f"gh_{owner_login}"

        # 1. Creator Master Record
        creator = CreatorMasterRecord(
            creator_id=creator_id,
            canonical_name=user_name,
            account_type=AccountType.CREATOR,
            full_public_business_name=f"{user_name} ({repo_name})",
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
        reach_grade = AudienceReachGrade.GRADE_A if reach_metric >= 500 else (AudienceReachGrade.GRADE_B if reach_metric >= 50 else AudienceReachGrade.GRADE_C)
        perf = PerformanceSnapshotRecord(
            account_id=account_id,
            follower_count=reach_metric,
            audience_reach_grade=reach_grade
        )

        # 4. Contacts (Repo description + user bio/email/blog)
        contacts = []
        contact_corpus = "\n".join(filter(None, [user_email, user_bio, description]))
        raw_emails = extract_clean_emails(contact_corpus)
        for idx, e in enumerate(raw_emails):
            ce = clean_email(e)
            if ce:
                contacts.append(BusinessContactRecord(
                    creator_id=creator_id,
                    account_id=account_id,
                    contact_type="EMAIL",
                    contact_value=ce,
                    source_url=item.get("html_url", owner_url),
                    is_primary=(idx == 0),
                    email_syntax_valid=True,
                    verification_status="SYNTAX_VALIDATED",
                    contact_purpose="PARTNERSHIP"
                ))

        if user_blog:
            parsed_blog = urllib.parse.urlparse(user_blog)
            if parsed_blog.scheme in ("http", "https") and bool(parsed_blog.netloc):
                contacts.append(BusinessContactRecord(
                    creator_id=creator_id,
                    account_id=account_id,
                    contact_type="WEBSITE",
                    contact_value=user_blog,
                    source_url=owner_url,
                    is_primary=(len(contacts) == 0),
                    contact_purpose="PARTNERSHIP"
                ))

        primary_email = next((c.contact_value for c in contacts if c.contact_type == "EMAIL" and c.is_primary), None)

        # 5. Partnership Intent Scoring
        intent_source = "\n".join(filter(None, [user_bio, description]))
        combined_text = f"{intent_source} {repo_name} {language or ''}".strip()
        intent_res = self.scorer.score_text(combined_text, detected_email=primary_email)
        statement, proof_snippet = TextAnalyzer.extract_statement_and_proof(intent_source or combined_text)
        invitation = None
        if intent_res["intent_score"] > 0:
            invitation = PartnershipInvitationRecord(
                creator_id=creator_id,
                account_id=account_id,
                partnership_intent_detected=True,
                invitation_statement=statement[:250],
                proof_snippet=proof_snippet[:300],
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
            reach_score=min(reach_metric / 10.0, 100.0),
            research_content_fit_score=90.0, # High affinity for backtesting and quantitative models
            overall_lead_score=round(min((reach_metric / 20.0) + (intent_res["intent_score"] * 0.6) + 30.0, 100.0), 1),
            lead_tier=LeadTier.TIER_A if reach_metric >= 500 else LeadTier.TIER_B
        )

        # Thematic Topic Classification
        topics = TopicClassifier.classify(creator_id, f"{repo_name} {intent_source} {language or ''}")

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

    def discover_quant_creators(
        self,
        query: str = "algorithmic trading",
        limit: int = 10,
        enrich_profiles: bool = True
    ) -> List[FullCreatorProfileBundle]:
        """
        Discovers quant creators and persists them into the database.
        """
        items = self.search_quant_repositories(query, limit=limit)
        bundles = []
        for it in items:
            login = (it.get("owner") or {}).get("login")
            user_data = self.fetch_user_profile(login) if (enrich_profiles and login) else None
            b = self.extract_repo_creator_bundle(it, persist=True, user_data=user_data)
            if b:
                bundles.append(b)
        return bundles
