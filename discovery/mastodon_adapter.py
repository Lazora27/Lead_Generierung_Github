"""
Mastodon / Fediverse Platform Discovery Adapter.
Zero-license-cost discovery using Mastodon's public unauthenticated Search API (/api/v2/search).
Extracts finance, trading, and quant creators, structured profile metadata fields,
HTML-cleaned bio notes, business emails, and partnership invitations.
"""
import uuid
import re
import urllib.request
import urllib.parse
import urllib.error
import json
import logging
from typing import List, Dict, Any, Optional, Callable, Tuple
from bs4 import BeautifulSoup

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
    LeadTier
)
from database.storage_master import MasterLeadRepository
from core.intent_scorer import PartnershipIntentScorer
from core.email_extractor import extract_clean_emails, clean_email
from scrapers.text_analyzer import TextAnalyzer
from intelligence.topic_classifier import TopicClassifier

logger = logging.getLogger("MastodonAdapter")


class MastodonDiscoveryAdapter:
    """
    Discovers finance, trading, and quant creators across Mastodon/Fediverse instances.
    """

    DEFAULT_INSTANCE = "https://mastodon.social"
    MAX_PAGE_LIMIT = 40
    MAX_SEARCH_PAGES = 25
    _BOT_HANDLE_RE = re.compile(
        r"(?:^|[_\-.]|(?:news|price|alert|feed|rss|crypto|btc|eth|stock|market|auto|trading|"
        r"trade|fx|forex|pip|signal|copy|arb|scalp|quant|algo|fin|ticker|whale|chart|defi|"
        r"yield|option|options|future|futures|etf|macro|earnings|sec|filing|insider|quote|"
        r"index|vol|grid|dca|mev|snipe|sniper|mirror|repost|summary|digest|info|status))"
        r"bot(?:$|[_\-.0-9])"
    )

    def __init__(
        self,
        repo: Optional[MasterLeadRepository] = None,
        instance_url: str = DEFAULT_INSTANCE,
        http_get: Optional[Callable[[str, Dict[str, str]], Dict[str, Any]]] = None,
    ):
        self.repo = repo or MasterLeadRepository()
        self.scorer = PartnershipIntentScorer()
        self.instance_url = instance_url.rstrip("/")
        self.http_get = http_get

    @staticmethod
    def _strip_html(html_text: str) -> str:
        """Converts Mastodon HTML bio/field values into clean plain text."""
        if not html_text or not isinstance(html_text, str):
            return ""
        soup = BeautifulSoup(html_text, "html.parser")
        return soup.get_text(separator=" ", strip=True)

    @staticmethod
    def _as_int(value: Any, default: int = 0) -> int:
        """Safely coerces Mastodon numeric fields to int."""
        if value is None or isinstance(value, bool):
            return default
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def _get_json(self, url: str, headers: Dict[str, str]) -> Tuple[Optional[Dict[str, Any]], bool]:
        """
        Executes a JSON GET request. Returns (payload, rate_limited).
        Stops immediately on HTTP 429 rate limits without retrying.
        """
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
            logger.warning("Unexpected non-object JSON payload from Mastodon search.")
            return None, False
        except urllib.error.HTTPError as e:
            if e.code == 429:
                retry_after = e.headers.get("Retry-After") if e.headers else None
                logger.warning(f"Mastodon rate limit (HTTP 429, Retry-After={retry_after}). Stopping.")
                return None, True
            logger.error(f"Mastodon HTTP error {e.code}: {e}")
            return None, False
        except Exception as e:
            logger.error(f"Error querying Mastodon search: {e}")
            return None, False

    def search_accounts(self, query: str, limit: int = 15) -> List[Dict[str, Any]]:
        """
        Queries Mastodon public v2 search endpoint for matching creator accounts,
        paginating via `offset` when limit > 40 and stopping cleanly on rate limits.
        """
        if limit <= 0:
            return []

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) OmniLeadResearch/1.0",
            "Accept": "application/json"
        }
        collected: List[Dict[str, Any]] = []
        seen_ids = set()
        offset = 0
        pages_fetched = 0

        while len(collected) < limit and pages_fetched < self.MAX_SEARCH_PAGES:
            page_limit = min(self.MAX_PAGE_LIMIT, limit - len(collected))
            params: Dict[str, Any] = {
                "q": query,
                "type": "accounts",
                "limit": page_limit,
            }
            if offset > 0:
                params["offset"] = offset
            url = f"{self.instance_url}/api/v2/search?{urllib.parse.urlencode(params)}"
            data, rate_limited = self._get_json(url, headers)
            pages_fetched += 1
            if rate_limited or data is None:
                break

            accounts = data.get("accounts")
            if not isinstance(accounts, list) or not accounts:
                break

            new_count = 0
            for acc in accounts:
                if not isinstance(acc, dict):
                    continue
                acc_id = acc.get("id")
                if acc_id is not None:
                    key = str(acc_id)
                    if key in seen_ids:
                        continue
                    seen_ids.add(key)
                collected.append(acc)
                new_count += 1

            if new_count == 0 or len(accounts) < page_limit:
                break
            offset += len(accounts)

        return collected[:limit]

    @staticmethod
    def _as_bool(value: Any) -> bool:
        """Normalizes Mastodon boolean-like API fields defensively."""
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value != 0
        if isinstance(value, str):
            return value.strip().lower() in {"true", "1", "yes"}
        return False

    @classmethod
    def _is_automated_account(
        cls,
        account_data: Dict[str, Any],
        combined_bio: str = "",
    ) -> bool:
        """
        Detects automated/bot/group Mastodon accounts even when the `bot` flag is omitted.
        """
        if cls._as_bool(account_data.get("bot")) or cls._as_bool(account_data.get("group")):
            return True

        raw_acct = account_data.get("acct") or account_data.get("username") or ""
        acct = raw_acct.strip().lower() if isinstance(raw_acct, str) else ""
        local_handle = acct.lstrip("@").split("@", 1)[0]
        if local_handle and cls._BOT_HANDLE_RE.search(local_handle):
            return True

        raw_display_name = account_data.get("display_name") or ""
        display_name = raw_display_name.strip().lower() if isinstance(raw_display_name, str) else ""
        if display_name and re.search(r'\bbot\b', display_name):
            return True

        bio_lower = combined_bio.lower() if isinstance(combined_bio, str) else ""
        if bio_lower and re.search(
            r'\b(automated (?:account|bot|feed|posts?|alerts?)|this is a bot|i am a bot|'
            r'bot account|unofficial bot|rss (?:feed|bot)|mirror bot|auto[- ]?posted)\b',
            bio_lower,
        ):
            return True

        return False

    def extract_account_bundle(
        self,
        account_data: Dict[str, Any],
        persist: bool = True,
        skip_bots: bool = True
    ) -> Optional[FullCreatorProfileBundle]:
        """
        Transforms a raw Mastodon account JSON object into a FullCreatorProfileBundle.
        Filters out automated bot/group accounts by default to reduce lead noise.
        """
        if not isinstance(account_data, dict):
            return None

        if skip_bots and (
            self._as_bool(account_data.get("bot")) or self._as_bool(account_data.get("group"))
        ):
            return None

        raw_id = account_data.get("id")
        native_id = str(raw_id).strip() if raw_id is not None and not isinstance(raw_id, bool) else ""
        raw_acct = account_data.get("acct") if isinstance(account_data.get("acct"), str) else account_data.get("username")
        acct = raw_acct.strip() if isinstance(raw_acct, str) else ""
        if not native_id or not acct:
            return None

        raw_display = account_data.get("display_name")
        display_name = raw_display if isinstance(raw_display, str) and raw_display else acct
        raw_url = account_data.get("url")
        canonical_url = raw_url.strip() if isinstance(raw_url, str) and raw_url.strip() else f"{self.instance_url}/@{acct}"
        raw_avatar = account_data.get("avatar")
        avatar_url = raw_avatar.strip() if isinstance(raw_avatar, str) and raw_avatar.strip() else None
        followers = self._as_int(account_data.get("followers_count"), default=0)
        statuses_count = (
            self._as_int(account_data.get("statuses_count"), default=0)
            if account_data.get("statuses_count") is not None
            else None
        )

        note_text = self._strip_html(account_data.get("note") or "")
        raw_fields = account_data.get("fields")
        fields_list = [f for f in raw_fields if isinstance(f, dict)] if isinstance(raw_fields, list) else []
        fields_parts: List[str] = []
        for field in fields_list:
            f_name = (field.get("name") or "").strip() if isinstance(field.get("name"), str) else ""
            f_val = self._strip_html(field.get("value") or "")
            if f_name or f_val:
                fields_parts.append(f"{f_name}: {f_val}".strip(": "))

        combined_bio = "\n".join(filter(None, [note_text, *fields_parts]))
        if skip_bots and self._is_automated_account(account_data, combined_bio=combined_bio):
            return None

        existing_creator_id = self.repo.find_creator_by_platform_id("MASTODON", native_id)
        creator_id = existing_creator_id or str(uuid.uuid4())
        safe_acct = acct.replace("@", "_").replace(".", "_")
        account_id = f"mstdn_{safe_acct}_{native_id}"

        display_parts = display_name.split()
        first_name = display_parts[0] if display_parts else None
        creator = CreatorMasterRecord(
            creator_id=creator_id,
            canonical_name=display_name,
            first_name=first_name,
            account_type=AccountType.CREATOR,
            full_public_business_name=display_name,
            overall_status="ACTIVE"
        )

        account = PlatformAccountRecord(
            account_id=account_id,
            creator_id=creator_id,
            platform=PlatformType.MASTODON,
            platform_native_id=native_id,
            handle=f"@{acct.lstrip('@')}",
            canonical_url=canonical_url,
            avatar_url=avatar_url,
            verified_badge=any(bool(f.get("verified_at")) for f in fields_list)
        )

        reach_grade = (
            AudienceReachGrade.GRADE_A if followers >= 10000
            else (AudienceReachGrade.GRADE_B if followers >= 1000 else AudienceReachGrade.GRADE_C)
        )
        perf = PerformanceSnapshotRecord(
            account_id=account_id,
            follower_count=followers,
            total_content_count=statuses_count,
            audience_reach_grade=reach_grade
        )

        # Contacts & Email Extraction
        contacts: List[BusinessContactRecord] = []
        raw_emails = extract_clean_emails(combined_bio)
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
                    verification_status="SYNTAX_VALIDATED",
                    contact_purpose="PARTNERSHIP"
                ))

        primary_email = next((c.contact_value for c in contacts if c.is_primary), None)

        # Partnership Intent Scoring
        intent_res = self.scorer.score_text(combined_bio, detected_email=primary_email)
        statement, proof_snippet = TextAnalyzer.extract_normalized_statement_and_proof(combined_bio)
        invitation = None
        if intent_res["intent_score"] > 0:
            invitation = PartnershipInvitationRecord(
                creator_id=creator_id,
                account_id=account_id,
                partnership_intent_detected=True,
                invitation_statement=statement,
                proof_snippet=proof_snippet,
                source_url=canonical_url,
                partnership_type="Research & Content Collaboration",
                partnership_intent_score=intent_res["intent_score"],
                offer_scope_match=intent_res["offer_scope_match"],
                score_breakdown_json=json.dumps(intent_res["breakdown"])
            )

        legal = LegalReviewRecord(
            creator_id=creator_id,
            legal_category=intent_res["legal_category"],
            legal_review_status="PENDING_REVIEW",
            outreach_approved=False
        )

        score = CreatorScoreRecord(
            creator_id=creator_id,
            reach_score=min(followers / 100.0, 100.0),
            partnership_intent_score=float(intent_res["intent_score"]),
            overall_lead_score=round(min((followers / 200.0) + (intent_res["intent_score"] * 0.7), 100.0), 1),
            lead_tier=LeadTier.TIER_A if (followers >= 5000 and intent_res["intent_score"] >= 50) else LeadTier.TIER_B
        )

        topics = TopicClassifier.classify(creator_id, f"{display_name} {combined_bio}")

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

    def discover_creators(self, query: str, limit: int = 10) -> List[FullCreatorProfileBundle]:
        """
        Searches Mastodon and persists non-bot creator profile bundles.
        """
        accounts = self.search_accounts(query, limit=limit)
        bundles: List[FullCreatorProfileBundle] = []
        for acc in accounts:
            bundle = self.extract_account_bundle(acc, persist=True)
            if bundle:
                bundles.append(bundle)
        return bundles
