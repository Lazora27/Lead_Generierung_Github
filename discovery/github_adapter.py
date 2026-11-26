"""
GitHub Quant & Algorithmic Trading Discovery Adapter.
Zero-license-cost discovery using official GitHub Public Search API.
Discovers algo-traders, quant researchers, backtesting framework authors, and MQL5/Python developers.
"""
import uuid
import urllib.request
import urllib.parse
import urllib.error
import json
import logging
from typing import List, Dict, Any, Optional, Callable, Tuple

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
from discovery.pagination import paginate_search_results

logger = logging.getLogger("GitHubAdapter")


class GitHubDiscoveryAdapter:
    """
    Discovers quant & algorithmic traders, Python/MQL5 bot developers, and financial backtest creators.
    """

    REPO_SEARCH_ENDPOINT = "https://api.github.com/search/repositories"
    USER_SEARCH_ENDPOINT = "https://api.github.com/search/users"
    MAX_PER_PAGE = 100
    MAX_SEARCH_PAGES = 25

    def __init__(
        self,
        repo: Optional[MasterLeadRepository] = None,
        user_profile_fetcher: Optional[Callable[[str], Optional[Dict[str, Any]]]] = None,
        http_get: Optional[Callable[[str, Dict[str, str]], Dict[str, Any]]] = None,
    ):
        self.repo = repo or MasterLeadRepository()
        self.scorer = PartnershipIntentScorer()
        self.user_profile_fetcher = user_profile_fetcher
        self.http_get = http_get
        self._last_rate_limited = False

    @staticmethod
    def _as_int(value: Any, default: int = 0) -> int:
        """Safely coerces GitHub numeric fields to int."""
        if value is None or isinstance(value, bool):
            return default
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _as_str(value: Any, default: str = "") -> str:
        """Safely coerces GitHub string fields to str."""
        return value.strip() if isinstance(value, str) else default

    @staticmethod
    def _get_header(headers: Any, name: str) -> Optional[str]:
        """Case-insensitive header lookup supporting both HTTPMessage and plain dicts."""
        if not headers:
            return None
        val = headers.get(name) if hasattr(headers, "get") else None
        if val is not None:
            return str(val)
        target = name.lower()
        if hasattr(headers, "items"):
            for k, v in headers.items():
                if isinstance(k, str) and k.lower() == target:
                    return str(v)
        return None

    def _get_json(self, url: str, headers: Dict[str, str]) -> Tuple[Optional[Dict[str, Any]], bool]:
        """
        Executes a JSON GET request. Returns (payload, rate_limited).
        Stops immediately on GitHub 403/429 rate limits without retrying.
        """
        self._last_rate_limited = False
        try:
            if self.http_get is not None:
                data = self.http_get(url, headers)
            else:
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=10) as resp:
                    if resp.status != 200:
                        return None, False
                    data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, dict):
                return data, False
            logger.warning("Unexpected non-object JSON payload from GitHub API.")
            return None, False
        except urllib.error.HTTPError as e:
            remaining = self._get_header(e.headers, "X-RateLimit-Remaining")
            if e.code == 429 or (e.code == 403 and remaining == "0"):
                retry_after = self._get_header(e.headers, "Retry-After")
                logger.warning(f"GitHub rate limit (HTTP {e.code}, Retry-After={retry_after}). Stopping.")
                self._last_rate_limited = True
                return None, True
            logger.error(f"GitHub HTTP error {e.code}: {e}")
            return None, False
        except Exception as e:
            logger.error(f"Error querying GitHub API: {e}")
            return None, False

    @staticmethod
    def _repo_item_key(item: Dict[str, Any]) -> Optional[str]:
        """Builds a stable deduplication key for GitHub repository search items."""
        raw_id = item.get("id")
        if raw_id is not None and not isinstance(raw_id, bool):
            return f"id:{raw_id}"
        full_name = item.get("full_name")
        if isinstance(full_name, str) and full_name.strip():
            return f"full:{full_name.strip().lower()}"
        owner = item.get("owner")
        name = item.get("name")
        if isinstance(owner, dict) and isinstance(owner.get("login"), str) and isinstance(name, str):
            login = owner["login"].strip().lower()
            repo_name = name.strip().lower()
            if login and repo_name:
                return f"repo:{login}/{repo_name}"
        return None

    def search_quant_repositories(
        self,
        query: str,
        limit: int = 10,
        on_truncated: Optional[Callable[[int, int, int], None]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Searches GitHub for top trading and backtesting repositories,
        paginating up to `limit` and stopping immediately on rate limits.
        """
        if limit <= 0:
            return []

        full_query = f"{query} trading"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) OmniLeadResearch/1.0",
            "Accept": "application/vnd.github.v3+json"
        }

        def fetch_page(page: int, _offset: int, per_page: int) -> Tuple[Optional[List[Any]], bool]:
            params = {
                "q": full_query,
                "sort": "stars",
                "order": "desc",
                "per_page": per_page,
                "page": page,
            }
            url = f"{self.REPO_SEARCH_ENDPOINT}?{urllib.parse.urlencode(params)}"
            data, rate_limited = self._get_json(url, headers)
            if rate_limited or data is None:
                return None, rate_limited
            items = data.get("items")
            return (items if isinstance(items, list) else None), False

        return paginate_search_results(
            limit=limit,
            max_page_size=self.MAX_PER_PAGE,
            max_pages=self.MAX_SEARCH_PAGES,
            fetch_page=fetch_page,
            item_key=self._repo_item_key,
            page_based=True,
            on_truncated=on_truncated,
        )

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
        data, _ = self._get_json(url, headers)
        return data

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
        if not isinstance(item, dict):
            return None
        owner = item.get("owner") or {}
        if not isinstance(owner, dict):
            return None
        owner_login = self._as_str(owner.get("login"))
        raw_owner_id = owner.get("id")
        if not owner_login or raw_owner_id is None or isinstance(raw_owner_id, bool) or str(raw_owner_id).strip() == "":
            return None
        owner_id = str(raw_owner_id).strip()
        owner_url = self._as_str(owner.get("html_url")) or f"https://github.com/{owner_login}"
        avatar_url = self._as_str(owner.get("avatar_url")) or None
        repo_name = self._as_str(item.get("name")) or owner_login
        repo_url = self._as_str(item.get("html_url")) or owner_url
        description = self._as_str(item.get("description"))
        stars = self._as_int(item.get("stargazers_count"), default=0)
        language = self._as_str(item.get("language")) or None

        profile = user_data if isinstance(user_data, dict) else {}
        user_bio = self._as_str(profile.get("bio"))
        user_email = self._as_str(profile.get("email"))
        user_blog = self._as_str(profile.get("blog"))
        user_name = self._as_str(profile.get("name")) or owner_login
        user_followers = self._as_int(profile.get("followers"), default=0)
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
                    source_url=repo_url,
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
        statement, proof_snippet = TextAnalyzer.extract_normalized_statement_and_proof(intent_source or combined_text)
        invitation = None
        if intent_res["intent_score"] > 0:
            invitation = PartnershipInvitationRecord(
                creator_id=creator_id,
                account_id=account_id,
                partnership_intent_detected=True,
                invitation_statement=statement,
                proof_snippet=proof_snippet,
                source_url=repo_url,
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
        enrichment_blocked = self._last_rate_limited
        for it in items:
            owner = it.get("owner") if isinstance(it, dict) else None
            login = owner.get("login") if isinstance(owner, dict) else None
            user_data = None
            if enrich_profiles and login and not enrichment_blocked:
                user_data = self.fetch_user_profile(login)
                if self._last_rate_limited:
                    enrichment_blocked = True
            b = self.extract_repo_creator_bundle(it, persist=True, user_data=user_data)
            if b:
                bundles.append(b)
        return bundles
