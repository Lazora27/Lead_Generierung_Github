"""
Reddit Platform Discovery Adapter.
Zero-license-cost discovery using Reddit's public JSON API.
Extracts trading subreddits, community administrators, member counts,
external community links (Discord, Telegram), and partnership guidelines.
"""
import uuid
import re
import urllib.request
import urllib.parse
import urllib.error
import json
import logging
from typing import List, Dict, Any, Optional, Callable, Tuple

from discovery.pagination import paginate_search_results

from core.models_master import (
    FullCreatorProfileBundle,
    CreatorMasterRecord,
    PlatformAccountRecord,
    PerformanceSnapshotRecord,
    BusinessContactRecord,
    PartnershipInvitationRecord,
    LegalReviewRecord,
    StrategicLeadScoreRecord,
    PlatformType,
    AccountType,
    AudienceReachGrade,
    LeadTier
)
from database.storage_master import MasterLeadRepository
from core.intent_scorer import PartnershipIntentScorer
from scrapers.text_analyzer import extract_emails, clean_email, TextAnalyzer
from intelligence.topic_classifier import TopicClassifier

logger = logging.getLogger("RedditAdapter")


class RedditDiscoveryAdapter:
    """
    Discovers and audits trading and finance communities on Reddit.
    """

    SEARCH_ENDPOINT = "https://www.reddit.com/subreddits/search.json"
    MAX_PAGE_LIMIT = 100
    MAX_SEARCH_PAGES = 25

    def __init__(
        self,
        repo: Optional[MasterLeadRepository] = None,
        http_fetcher: Optional[Callable[[str, Dict[str, str]], Tuple[Optional[Dict[str, Any]], bool]]] = None,
    ):
        self.repo = repo or MasterLeadRepository()
        self.scorer = PartnershipIntentScorer()
        self.http_fetcher = http_fetcher

    def _get_json(self, url: str, headers: Dict[str, str]) -> Tuple[Optional[Dict[str, Any]], bool]:
        if self.http_fetcher is not None:
            return self.http_fetcher(url, headers)
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    return json.loads(resp.read().decode("utf-8")), False
                return None, False
        except urllib.error.HTTPError as e:
            if e.code == 429:
                logger.warning("Reddit API rate limit (HTTP 429). Stopping.")
                return None, True
            logger.error(f"Reddit HTTP error {e.code}: {e}")
            return None, False
        except Exception as e:
            logger.error(f"Error querying Reddit search: {e}")
            return None, False

    def search_subreddits(
        self,
        query: str,
        limit: int = 10,
        on_truncated: Optional[Callable[[int, int, int], None]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Searches Reddit communities using the public JSON endpoint,
        paginating via `after` cursor up to `limit`.
        """
        if limit <= 0:
            return []

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36 OmniLeadResearch/1.0"
        }
        cursor_state: Dict[str, Any] = {"after": None, "done": False}

        def fetch_page(_page: int, _offset: int, page_limit: int) -> Tuple[Optional[List[Any]], bool]:
            if cursor_state["done"]:
                return [], False
            params: Dict[str, Any] = {"q": query, "limit": page_limit}
            if cursor_state["after"]:
                params["after"] = cursor_state["after"]
            url = f"{self.SEARCH_ENDPOINT}?{urllib.parse.urlencode(params)}"
            data, rate_limited = self._get_json(url, headers)
            if rate_limited or data is None:
                return None, rate_limited
            payload = data.get("data")
            if not isinstance(payload, dict):
                return None, False
            children = payload.get("children")
            if not isinstance(children, list):
                return None, False
            items = [c.get("data", {}) for c in children if isinstance(c, dict)]
            after = payload.get("after")
            if isinstance(after, str) and after:
                cursor_state["after"] = after
            else:
                cursor_state["done"] = True
            return items, False

        return paginate_search_results(
            limit=limit,
            max_page_size=self.MAX_PAGE_LIMIT,
            max_pages=self.MAX_SEARCH_PAGES,
            fetch_page=fetch_page,
            item_key=lambda s: str(s["id"]) if s.get("id") is not None else s.get("name"),
            on_truncated=on_truncated,
        )

    def get_subreddit_about(self, subreddit_name: str) -> Optional[Dict[str, Any]]:
        """
        Fetches detailed about.json for a specific subreddit.
        """
        cleaned_sub = subreddit_name.replace("r/", "").strip()
        url = f"https://www.reddit.com/r/{cleaned_sub}/about.json"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36 OmniLeadResearch/1.0"
        }
        req = urllib.request.Request(url, headers=headers)

        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode('utf-8'))
                    return data.get("data", {})
        except Exception as e:
            logger.error(f"Error fetching about.json for r/{cleaned_sub}: {e}")

        return None

    def extract_subreddit_bundle(self, sub_data: Dict[str, Any], persist: bool = True) -> Optional[FullCreatorProfileBundle]:
        """
        Transforms raw subreddit data into FullCreatorProfileBundle.
        """
        sub_id = sub_data.get("id") or sub_data.get("name")
        display_name = sub_data.get("display_name_prefixed") or f"r/{sub_data.get('display_name')}"
        title = sub_data.get("title") or display_name
        description = sub_data.get("description") or sub_data.get("public_description") or ""
        subscribers = sub_data.get("subscribers") or 0
        active_users = sub_data.get("active_user_count") or 0
        canonical_url = f"https://www.reddit.com/{display_name}"
        icon_url = sub_data.get("community_icon") or sub_data.get("icon_img")
        banner_url = sub_data.get("banner_background_image")

        existing_creator_id = self.repo.find_creator_by_platform_id("REDDIT", sub_id)
        creator_id = existing_creator_id or str(uuid.uuid4())
        account_id = f"reddit_{sub_id}"

        # 1. Creator Master Record
        creator = CreatorMasterRecord(
            creator_id=creator_id,
            canonical_name=display_name,
            account_type=AccountType.COMMUNITY,
            full_public_business_name=title,
            overall_status="ACTIVE"
        )

        # 2. Account Record
        account = PlatformAccountRecord(
            account_id=account_id,
            creator_id=creator_id,
            platform=PlatformType.REDDIT,
            platform_native_id=sub_id,
            handle=display_name,
            canonical_url=canonical_url,
            avatar_url=icon_url,
            banner_url=banner_url,
            verified_badge=False
        )

        # 3. Performance Snapshot
        reach_grade = AudienceReachGrade.GRADE_A if subscribers >= 50000 else (AudienceReachGrade.GRADE_B if subscribers >= 5000 else AudienceReachGrade.GRADE_C)
        perf = PerformanceSnapshotRecord(
            account_id=account_id,
            follower_count=subscribers,
            audience_reach_grade=reach_grade
        )

        # 4. Contacts & Email Extraction
        contacts = []
        raw_emails = extract_emails(description)
        for idx, e in enumerate(raw_emails):
            ce = clean_email(e)
            if ce:
                contacts.append(BusinessContactRecord(
                    creator_id=creator_id,
                    account_id=account_id,
                    contact_type="EMAIL",
                    contact_value=ce,
                    source_url=canonical_url,
                    is_primary=(idx == 0),
                    email_syntax_valid=True,
                    contact_purpose="PARTNERSHIP"
                ))

        # Modmail contact
        contacts.append(BusinessContactRecord(
            creator_id=creator_id,
            account_id=account_id,
            contact_type="CONTACT_PORTAL",
            contact_value=f"https://www.reddit.com/message/compose?to={display_name}",
            source_url=canonical_url,
            is_primary=(len(contacts) == 0),
            contact_purpose="MODERATOR_INQUIRY"
        ))

        primary_email = next((c.contact_value for c in contacts if c.contact_type == "EMAIL" and c.is_primary), None)

        # 5. Partnership Intent Scoring
        intent_res = self.scorer.score_text(description, detected_email=primary_email)
        statement, proof_snippet = TextAnalyzer.extract_normalized_statement_and_proof(description)
        invitation = None
        if intent_res["intent_score"] > 0:
            invitation = PartnershipInvitationRecord(
                creator_id=creator_id,
                account_id=account_id,
                partnership_intent_detected=True,
                invitation_statement=statement,
                proof_snippet=proof_snippet,
                source_url=canonical_url,
                partnership_type="Community Collaboration / AMA",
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
        score = StrategicLeadScoreRecord(
            creator_id=creator_id,
            reach_score=min(subscribers / 1000.0, 100.0),
            engagement_score=min((active_users / max(subscribers, 1)) * 1000.0, 100.0),
            overall_lead_score=round(min((subscribers / 2000.0) + (intent_res["intent_score"] * 0.5), 100.0), 1),
            lead_tier=LeadTier.TIER_A if subscribers > 50000 else LeadTier.TIER_B
        )

        topics = TopicClassifier.classify(creator_id, f"{title} {description}")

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
            with self.repo._get_connection() as conn:
                conn.execute("""
                    INSERT INTO creator_communities (creator_id, platform, community_name, community_url, member_count, access_type)
                    VALUES (?, 'Reddit', ?, ?, ?, 'FREE')
                """, (creator_id, display_name, canonical_url, subscribers))

        return bundle

    def discover_communities(self, query: str, limit: int = 5) -> List[FullCreatorProfileBundle]:
        """
        Runs search and processes subreddit results into the master repository.
        """
        subs = self.search_subreddits(query, limit=limit)
        bundles = []
        for s in subs:
            bundle = self.extract_subreddit_bundle(s, persist=True)
            if bundle:
                bundles.append(bundle)
        return bundles
