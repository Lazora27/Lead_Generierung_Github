"""
Bluesky Platform Discovery Adapter.
Zero-license-cost discovery using official open AT Protocol public endpoints.
Endpoint: https://public.api.bsky.app/xrpc/app.bsky.actor.searchActors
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
    LeadTier
)
from database.storage_master import MasterLeadRepository
from core.intent_scorer import PartnershipIntentScorer
from core.email_extractor import extract_clean_emails, clean_email
from scrapers.text_analyzer import TextAnalyzer
from intelligence.topic_classifier import TopicClassifier

logger = logging.getLogger("BlueskyAdapter")


class BlueskyDiscoveryAdapter:
    """
    Discovers finance and trading analysts on Bluesky via official public AT Protocol API.
    """

    SEARCH_ENDPOINT = "https://public.api.bsky.app/xrpc/app.bsky.actor.searchActors"

    def __init__(self, repo: Optional[MasterLeadRepository] = None):
        self.repo = repo or MasterLeadRepository()
        self.scorer = PartnershipIntentScorer()

    def search_actors(self, query: str, limit: int = 15) -> List[Dict[str, Any]]:
        """
        Queries official public AT Protocol search endpoint without authentication.
        """
        params = {"q": query, "limit": limit}
        url = f"{self.SEARCH_ENDPOINT}?{urllib.parse.urlencode(params)}"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) OmniLeadResearch/1.0",
            "Accept": "application/json"
        }
        req = urllib.request.Request(url, headers=headers)

        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode('utf-8'))
                    return data.get("actors", [])
        except Exception as e:
            logger.error(f"Error querying Bluesky search for '{query}': {e}")

        return []

    def extract_actor_bundle(self, actor_data: Dict[str, Any], persist: bool = True) -> Optional[FullCreatorProfileBundle]:
        """
        Transforms raw Bluesky actor profile into FullCreatorProfileBundle.
        """
        did = actor_data.get("did")
        handle = actor_data.get("handle")
        display_name = actor_data.get("displayName") or handle
        description = actor_data.get("description") or ""
        avatar_url = actor_data.get("avatar")
        canonical_url = f"https://bsky.app/profile/{handle}"

        existing_creator_id = self.repo.find_creator_by_platform_id("BLUESKY", did)
        creator_id = existing_creator_id or str(uuid.uuid4())
        account_id = f"bsky_{did.replace(':', '_')}"

        first_name = display_name.split()[0] if display_name else None

        # 1. Creator Master Record
        creator = CreatorMasterRecord(
            creator_id=creator_id,
            canonical_name=display_name,
            first_name=first_name,
            account_type=AccountType.CREATOR,
            full_public_business_name=display_name,
            overall_status="ACTIVE"
        )

        # 2. Account Record
        account = PlatformAccountRecord(
            account_id=account_id,
            creator_id=creator_id,
            platform=PlatformType.BLUESKY,
            platform_native_id=did,
            handle=f"@{handle}",
            canonical_url=canonical_url,
            avatar_url=avatar_url,
            verified_badge=False
        )

        # 3. Performance Snapshot
        perf = PerformanceSnapshotRecord(
            account_id=account_id,
            audience_reach_grade=AudienceReachGrade.GRADE_B
        )

        # 4. Contacts & Email Extraction
        contacts = []
        raw_emails = extract_clean_emails(description)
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

        # 5. Partnership Intent Scoring
        intent_res = self.scorer.score_text(description, detected_email=primary_email)
        statement, proof_snippet = TextAnalyzer.extract_statement_and_proof(description)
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
            partnership_intent_score=float(intent_res["intent_score"]),
            overall_lead_score=float(intent_res["intent_score"] * 0.7 + 25.0),
            lead_tier=LeadTier.TIER_B
        )

        # Thematic Topic Classification
        topics = TopicClassifier.classify(creator_id, f"{display_name} {description}")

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
        Searches Bluesky and returns processed creator profile bundles.
        """
        actors = self.search_actors(query, limit=limit)
        bundles = []
        for a in actors:
            b = self.extract_actor_bundle(a, persist=True)
            if b:
                bundles.append(b)
        return bundles
