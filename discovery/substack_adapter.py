"""
Substack Platform Discovery Adapter.
Zero-license-cost discovery using Substack's public publication search endpoint.
Extracts finance & trading newsletters, subscriber tiers, author identities, and contact portals.
"""
import uuid
import re
import urllib.request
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
    StrategicLeadScoreRecord,
    CreatorTopicsRecord,
    PlatformType,
    AccountType,
    AudienceReachGrade,
    LeadTier,
    TradingAssetClass
)
from database.storage_master import MasterLeadRepository
from core.intent_scorer import PartnershipIntentScorer
from scrapers.text_analyzer import extract_emails, clean_email, TextAnalyzer
from intelligence.topic_classifier import TopicClassifier

logger = logging.getLogger("SubstackAdapter")


class SubstackDiscoveryAdapter:
    """
    Discovers Substack newsletters and authors in the finance/trading domain.
    """

    SEARCH_ENDPOINT = "https://substack.com/api/v1/publication/search"

    def __init__(self, repo: Optional[MasterLeadRepository] = None):
        self.repo = repo or MasterLeadRepository()
        self.scorer = PartnershipIntentScorer()

    def search_publications(self, query: str, limit: int = 15) -> List[Dict[str, Any]]:
        """
        Queries Substack public search API.
        """
        encoded_query = urllib.parse.quote(query)
        url = f"{self.SEARCH_ENDPOINT}?query={encoded_query}&page=0&limit={limit}"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            "Accept": "application/json",
            "Origin": "https://substack.com",
            "Referer": "https://substack.com/discover"
        }
        req = urllib.request.Request(url, headers=headers)

        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                if response.status == 200:
                    data = json.loads(response.read().decode('utf-8'))
                    return data.get("results", [])
        except Exception as e:
            logger.error(f"Error querying Substack search for '{query}': {e}")

        return []

    def extract_publication_bundle(self, pub_data: Dict[str, Any], persist: bool = True) -> Optional[FullCreatorProfileBundle]:
        """
        Transforms raw Substack publication record into FullCreatorProfileBundle.
        """
        pub_id = str(pub_data.get("id"))
        subdomain = pub_data.get("subdomain")
        pub_name = pub_data.get("name") or "Substack Newsletter"
        author_name = pub_data.get("author_name") or pub_name
        bio = pub_data.get("hero_text") or ""
        canonical_url = pub_data.get("custom_domain") or f"https://{subdomain}.substack.com"
        logo_url = pub_data.get("logo_url")
        banner_url = pub_data.get("cover_image_url")

        # Subscriber count estimation
        subscriber_count = None
        ranking_detail = pub_data.get("rankingDetail") or ""
        if "tens of thousands" in ranking_detail.lower():
            subscriber_count = 25000
        elif "thousands" in ranking_detail.lower():
            subscriber_count = 3000
        elif "hundreds" in ranking_detail.lower():
            subscriber_count = 500

        # Check existing deduplication
        existing_creator_id = self.repo.find_creator_by_platform_id("SUBSTACK", pub_id)
        creator_id = existing_creator_id or str(uuid.uuid4())
        account_id = f"substack_{pub_id}"

        # 1. Creator Master Record
        first_name = author_name.split()[0] if author_name else None
        creator = CreatorMasterRecord(
            creator_id=creator_id,
            canonical_name=author_name,
            first_name=first_name,
            account_type=AccountType.NEWSLETTER,
            full_public_business_name=pub_name,
            overall_status="ACTIVE"
        )

        # 2. Account Record
        account = PlatformAccountRecord(
            account_id=account_id,
            creator_id=creator_id,
            platform=PlatformType.SUBSTACK,
            platform_native_id=pub_id,
            handle=subdomain,
            canonical_url=canonical_url,
            avatar_url=logo_url,
            banner_url=banner_url,
            verified_badge=pub_data.get("bestseller_badge", False)
        )

        # 3. Performance Snapshot
        reach_grade = AudienceReachGrade.GRADE_B if subscriber_count and subscriber_count >= 1000 else AudienceReachGrade.GRADE_C
        perf = PerformanceSnapshotRecord(
            account_id=account_id,
            follower_count=subscriber_count,
            audience_reach_grade=reach_grade
        )

        # 4. Contacts & Email Extraction
        contacts = []
        raw_emails = extract_emails(bio)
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

        primary_email = next((c.contact_value for c in contacts if c.is_primary), None)

        # 5. Partnership Intent Scoring
        intent_res = self.scorer.score_text(bio, detected_email=primary_email)
        statement, proof_snippet = TextAnalyzer.extract_statement_and_proof(bio)
        invitation = None
        if intent_res["intent_score"] > 0:
            invitation = PartnershipInvitationRecord(
                creator_id=creator_id,
                account_id=account_id,
                partnership_intent_detected=True,
                invitation_statement=statement[:250],
                proof_snippet=proof_snippet[:300],
                source_url=canonical_url,
                partnership_type="Newsletter Content Collaboration",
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
            reach_score=min((subscriber_count or 1000) / 100.0, 100.0),
            partnership_intent_score=float(intent_res["intent_score"]),
            overall_lead_score=float(intent_res["intent_score"] * 0.7 + (30.0 if subscriber_count and subscriber_count > 1000 else 10.0)),
            lead_tier=LeadTier.TIER_A if (subscriber_count and subscriber_count > 5000 and intent_res["intent_score"] >= 50) else LeadTier.TIER_B
        )

        # Thematic Topic Classification
        topics = TopicClassifier.classify(creator_id, f"{pub_name} {bio}")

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
            # Save into creator_newsletters table
            with self.repo._get_connection() as conn:
                conn.execute("""
                    INSERT INTO creator_newsletters (creator_id, platform, title, newsletter_url, subscriber_count, accepts_submissions)
                    VALUES (?, 'Substack', ?, ?, ?, ?)
                """, (creator_id, pub_name, canonical_url, subscriber_count, 1 if invitation else 0))

        return bundle

    def discover_newsletters(self, query: str, limit: int = 10) -> List[FullCreatorProfileBundle]:
        """
        Runs search and processes publication results into the master repository.
        """
        raw_pubs = self.search_publications(query, limit=limit)
        bundles = []
        for p in raw_pubs:
            bundle = self.extract_publication_bundle(p, persist=True)
            if bundle:
                bundles.append(bundle)
        return bundles
