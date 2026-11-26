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
import json
import logging
from typing import List, Dict, Any, Optional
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

    def __init__(self, repo: Optional[MasterLeadRepository] = None, instance_url: str = DEFAULT_INSTANCE):
        self.repo = repo or MasterLeadRepository()
        self.scorer = PartnershipIntentScorer()
        self.instance_url = instance_url.rstrip("/")

    @staticmethod
    def _strip_html(html_text: str) -> str:
        """Converts Mastodon HTML bio/field values into clean plain text."""
        if not html_text:
            return ""
        soup = BeautifulSoup(html_text, "html.parser")
        return soup.get_text(separator=" ", strip=True)

    def search_accounts(self, query: str, limit: int = 15) -> List[Dict[str, Any]]:
        """
        Queries Mastodon public v2 search endpoint for matching creator accounts.
        """
        params = {
            "q": query,
            "type": "accounts",
            "limit": min(max(limit, 1), 40)
        }
        url = f"{self.instance_url}/api/v2/search?{urllib.parse.urlencode(params)}"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) OmniLeadResearch/1.0",
            "Accept": "application/json"
        }
        req = urllib.request.Request(url, headers=headers)

        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    return data.get("accounts", [])
        except Exception as e:
            logger.error(f"Error querying Mastodon search for '{query}': {e}")

        return []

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

        acct = (account_data.get("acct") or account_data.get("username") or "").strip().lower()
        local_handle = acct.lstrip("@").split("@", 1)[0]
        if local_handle and re.search(
            r'(?:^|[_\-.])bot(?:$|[_\-.0-9])|(?:news|price|alert|feed|rss|crypto|btc|eth|stock|market|auto|trading)bot$',
            local_handle,
        ):
            return True

        display_name = (account_data.get("display_name") or "").strip().lower()
        if display_name and re.search(r'\bbot\b', display_name):
            return True

        bio_lower = combined_bio.lower()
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
        if skip_bots and (
            self._as_bool(account_data.get("bot")) or self._as_bool(account_data.get("group"))
        ):
            return None

        native_id = str(account_data.get("id") or "")
        acct = account_data.get("acct") or account_data.get("username") or ""
        if not native_id or not acct:
            return None

        display_name = account_data.get("display_name") or acct
        canonical_url = account_data.get("url") or f"{self.instance_url}/@{acct}"
        avatar_url = account_data.get("avatar")
        followers = int(account_data.get("followers_count") or 0)

        note_text = self._strip_html(account_data.get("note") or "")
        fields_parts: List[str] = []
        for field in account_data.get("fields") or []:
            f_name = (field.get("name") or "").strip()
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
            verified_badge=any(bool(f.get("verified_at")) for f in (account_data.get("fields") or []))
        )

        reach_grade = (
            AudienceReachGrade.GRADE_A if followers >= 10000
            else (AudienceReachGrade.GRADE_B if followers >= 1000 else AudienceReachGrade.GRADE_C)
        )
        perf = PerformanceSnapshotRecord(
            account_id=account_id,
            follower_count=followers,
            total_content_count=account_data.get("statuses_count"),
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
        statement, proof_snippet = TextAnalyzer.extract_statement_and_proof(combined_bio)
        invitation = None
        if intent_res["intent_score"] > 0:
            invitation = PartnershipInvitationRecord(
                creator_id=creator_id,
                account_id=account_id,
                partnership_intent_detected=True,
                invitation_statement=statement[:250],
                proof_snippet=proof_snippet[:300],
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
