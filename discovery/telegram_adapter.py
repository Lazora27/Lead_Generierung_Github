"""
Telegram Platform Discovery Adapter.
Zero-license-cost discovery using Telegram's public channel web previews (https://t.me/s/{channel_name}).
Extracts trading communities, signal rooms, subscriber counts, admin handles, and sponsorship notes.
"""
import uuid
import re
import urllib.request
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

logger = logging.getLogger("TelegramAdapter")


class TelegramDiscoveryAdapter:
    """
    Extracts public channel intelligence from Telegram web views.
    """

    def __init__(self, repo: Optional[MasterLeadRepository] = None):
        self.repo = repo or MasterLeadRepository()
        self.scorer = PartnershipIntentScorer()

    def fetch_channel_preview(self, channel_name: str) -> Optional[Dict[str, Any]]:
        """
        Fetches and parses public preview from https://t.me/s/{channel_name}.
        """
        cleaned_handle = channel_name.replace("@", "").replace("https://t.me/s/", "").replace("https://t.me/", "").strip().strip("/")
        url = f"https://t.me/s/{cleaned_handle}"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        }
        req = urllib.request.Request(url, headers=headers)

        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    html = resp.read().decode('utf-8', errors='ignore')
                    soup = BeautifulSoup(html, 'html.parser')

                    # Channel title
                    title_elem = soup.find("div", class_="tgme_channel_info_header_title")
                    title = title_elem.get_text(strip=True) if title_elem else cleaned_handle

                    # Verified badge
                    verified = bool(soup.find("i", class_="verified-icon"))

                    # Subscribers / members
                    counter_elem = soup.find("div", class_="tgme_channel_info_counter")
                    subscribers = None
                    if counter_elem:
                        txt = counter_elem.get_text(strip=True)
                        m = re.search(r'([\d\s\.,KkMm]+)\s*(subscribers|members)', txt, re.IGNORECASE)
                        if m:
                            num_str = m.group(1).replace(" ", "").replace(",", "").lower()
                            if 'k' in num_str:
                                subscribers = int(float(num_str.replace('k', '')) * 1000)
                            elif 'm' in num_str:
                                subscribers = int(float(num_str.replace('m', '')) * 1000000)
                            else:
                                try:
                                    subscribers = int(float(num_str))
                                except ValueError:
                                    subscribers = None

                    # Bio / description
                    desc_elem = soup.find("div", class_="tgme_channel_info_description")
                    description = desc_elem.get_text(separator="\n", strip=True) if desc_elem else ""

                    # Avatar
                    avatar_elem = soup.find("img", class_="tgme_page_photo_image")
                    avatar_url = avatar_elem.get("src") if avatar_elem else None

                    return {
                        "handle": cleaned_handle,
                        "title": title,
                        "subscribers": subscribers,
                        "description": description,
                        "avatar_url": avatar_url,
                        "verified": verified,
                        "canonical_url": f"https://t.me/{cleaned_handle}"
                    }
        except Exception as e:
            logger.error(f"Error fetching Telegram preview for '{channel_name}': {e}")

        return None

    def extract_channel_bundle(self, channel_name: str, persist: bool = True) -> Optional[FullCreatorProfileBundle]:
        """
        Transforms public telegram channel preview into FullCreatorProfileBundle.
        """
        data = self.fetch_channel_preview(channel_name)
        if not data:
            return None

        handle = data["handle"]
        title = data["title"]
        description = data["description"]
        subscribers = data["subscribers"]
        canonical_url = data["canonical_url"]

        existing_creator_id = self.repo.find_creator_by_platform_id("TELEGRAM", handle)
        creator_id = existing_creator_id or str(uuid.uuid4())
        account_id = f"telegram_{handle}"

        # 1. Creator Master Record
        creator = CreatorMasterRecord(
            creator_id=creator_id,
            canonical_name=title,
            account_type=AccountType.COMMUNITY,
            full_public_business_name=title,
            overall_status="ACTIVE"
        )

        # 2. Account Record
        account = PlatformAccountRecord(
            account_id=account_id,
            creator_id=creator_id,
            platform=PlatformType.TELEGRAM,
            platform_native_id=handle,
            handle=f"@{handle}",
            canonical_url=canonical_url,
            avatar_url=data["avatar_url"],
            verified_badge=data["verified"]
        )

        # 3. Performance Snapshot
        reach_grade = AudienceReachGrade.GRADE_A if subscribers and subscribers >= 50000 else (AudienceReachGrade.GRADE_B if subscribers and subscribers >= 5000 else AudienceReachGrade.GRADE_C)
        perf = PerformanceSnapshotRecord(
            account_id=account_id,
            follower_count=subscribers,
            audience_reach_grade=reach_grade
        )

        # 4. Contacts (Emails & Telegram DM handle)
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

        # Look for admin/contact handles in description: e.g. "Admin: @username"
        admin_handles = re.findall(r'(?:Admin|Contact|Inquiries|Support|DM)\s*[:\-]\s*@([a-zA-Z0-9_]{4,})', description, re.IGNORECASE)
        for ah in set(admin_handles):
            contacts.append(BusinessContactRecord(
                creator_id=creator_id,
                account_id=account_id,
                contact_type="TELEGRAM_DM",
                contact_value=f"@{ah}",
                source_url=canonical_url,
                is_primary=(len(contacts) == 0),
                contact_purpose="PARTNERSHIP"
            ))

        primary_email = next((c.contact_value for c in contacts if c.contact_type == "EMAIL" and c.is_primary), None)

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
                partnership_type="Telegram Channel Sponsorship",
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
            reach_score=min((subscribers or 1000) / 500.0, 100.0),
            overall_lead_score=round(min(((subscribers or 1000) / 1000.0) + (intent_res["intent_score"] * 0.6), 100.0), 1),
            lead_tier=LeadTier.TIER_A if (subscribers and subscribers > 25000 and intent_res["intent_score"] >= 40) else LeadTier.TIER_B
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
                    VALUES (?, 'Telegram', ?, ?, ?, 'FREE')
                """, (creator_id, title, canonical_url, subscribers))

        return bundle
