"""
Podcast Platform Discovery Adapter.
Zero-license-cost discovery using Apple iTunes Search API and RSS feed analysis.
Extracts trading podcast hosts, official <itunes:email> contact addresses,
sponsorship announcements, and episode metadata.
"""
import uuid
import re
import urllib.request
import urllib.parse
import urllib.error
import json
import xml.etree.ElementTree as ET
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

logger = logging.getLogger("PodcastAdapter")


PODCAST_HOSTING_DOMAINS = {
    'anchor.fm', 'spotify.com', 'riverside.fm', 'transistor.fm',
    'libsyn.com', 'buzzsprout.com', 'podbean.com', 'hubhopper.com',
    'acast.com', 'megaphone.fm', 'simplecast.com', 'rss.com',
    'spreaker.com', 'redcircle.com', 'captivate.fm', 'omny.fm'
}


class PodcastDiscoveryAdapter:
    """
    Discovers podcasts via Apple iTunes Search API and extracts direct host emails from RSS feeds.
    Distinguishes technical feed owners from actual creator business contacts.
    """

    SEARCH_ENDPOINT = "https://itunes.apple.com/search"
    MAX_PAGE_LIMIT = 200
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
                logger.warning("Apple Podcasts API rate limit (HTTP 429). Stopping.")
                return None, True
            logger.error(f"Apple Podcasts HTTP error {e.code}: {e}")
            return None, False
        except Exception as e:
            logger.error(f"Error querying Apple Podcasts: {e}")
            return None, False

    def search_podcasts(
        self,
        query: str,
        limit: int = 15,
        on_truncated: Optional[Callable[[int, int, int], None]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Queries Apple iTunes public search API for podcasts with offset pagination.
        """
        if limit <= 0:
            return []

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        }

        def fetch_page(_page: int, offset: int, page_limit: int) -> Tuple[Optional[List[Any]], bool]:
            params: Dict[str, Any] = {
                "term": query,
                "entity": "podcast",
                "limit": page_limit,
            }
            if offset > 0:
                params["offset"] = offset
            url = f"{self.SEARCH_ENDPOINT}?{urllib.parse.urlencode(params)}"
            data, rate_limited = self._get_json(url, headers)
            if rate_limited or data is None:
                return None, rate_limited
            results = data.get("results")
            return (results if isinstance(results, list) else None), False

        return paginate_search_results(
            limit=limit,
            max_page_size=self.MAX_PAGE_LIMIT,
            max_pages=self.MAX_SEARCH_PAGES,
            fetch_page=fetch_page,
            item_key=lambda p: str(p["collectionId"]) if p.get("collectionId") is not None else p.get("feedUrl"),
            on_truncated=on_truncated,
        )

    def parse_rss_feed(self, feed_url: str) -> Dict[str, Any]:
        """
        Downloads and parses RSS XML feed for host email and metadata.
        """
        result = {
            "host_email": None,
            "host_name": None,
            "website": None,
            "description": "",
            "episode_count": 0
        }

        if not feed_url:
            return result

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        req = urllib.request.Request(feed_url, headers=headers)

        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                content = resp.read()
                root = ET.fromstring(content)
                channel = root.find("channel")
                if channel is None:
                    return result

                # Description
                desc_elem = channel.find("description")
                if desc_elem is not None and desc_elem.text:
                    result["description"] = desc_elem.text

                # Website
                link_elem = channel.find("link")
                if link_elem is not None and link_elem.text:
                    result["website"] = link_elem.text.strip()

                # itunes namespaces
                namespaces = {'itunes': 'http://www.itunes.com/dtds/podcast-1.0.dtd'}
                owner_elem = channel.find("itunes:owner", namespaces)
                if owner_elem is not None:
                    email_elem = owner_elem.find("itunes:email", namespaces)
                    name_elem = owner_elem.find("itunes:name", namespaces)
                    if email_elem is not None and email_elem.text:
                        result["host_email"] = clean_email(email_elem.text.strip())
                    if name_elem is not None and name_elem.text:
                        result["host_name"] = name_elem.text.strip()

                # Episode count
                items = channel.findall("item")
                result["episode_count"] = len(items)

        except Exception as e:
            logger.warning(f"Could not parse RSS feed {feed_url}: {e}")

        return result

    def extract_podcast_bundle(self, itunes_data: Dict[str, Any], persist: bool = True) -> Optional[FullCreatorProfileBundle]:
        """
        Combines iTunes metadata with RSS feed intelligence into a FullCreatorProfileBundle.
        """
        collection_id = str(itunes_data.get("collectionId"))
        podcast_name = itunes_data.get("collectionName") or "Trading Podcast"
        artist_name = itunes_data.get("artistName") or podcast_name
        feed_url = itunes_data.get("feedUrl")
        view_url = itunes_data.get("collectionViewUrl") or f"https://podcasts.apple.com/podcast/id{collection_id}"
        artwork_url = itunes_data.get("artworkUrl600") or itunes_data.get("artworkUrl100")
        genres = itunes_data.get("genres", [])

        # Parse RSS Feed
        rss_info = self.parse_rss_feed(feed_url)
        host_name = rss_info["host_name"] or artist_name
        host_email = rss_info["host_email"]
        description = rss_info["description"] or itunes_data.get("collectionCensoredName", "")

        existing_creator_id = self.repo.find_creator_by_platform_id("PODCAST", collection_id)
        creator_id = existing_creator_id or str(uuid.uuid4())
        account_id = f"podcast_{collection_id}"

        # 1. Creator Master Record
        first_name = host_name.split()[0] if host_name else None
        creator = CreatorMasterRecord(
            creator_id=creator_id,
            canonical_name=host_name,
            first_name=first_name,
            account_type=AccountType.PODCAST,
            full_public_business_name=podcast_name,
            overall_status="ACTIVE"
        )

        # 2. Account Record
        account = PlatformAccountRecord(
            account_id=account_id,
            creator_id=creator_id,
            platform=PlatformType.PODCAST,
            platform_native_id=collection_id,
            handle=podcast_name,
            canonical_url=view_url,
            avatar_url=artwork_url,
            verified_badge=False
        )

        # 3. Performance Snapshot
        episodes = rss_info["episode_count"] or itunes_data.get("trackCount") or 10
        reach_grade = AudienceReachGrade.GRADE_B if episodes >= 50 else AudienceReachGrade.GRADE_C
        perf = PerformanceSnapshotRecord(
            account_id=account_id,
            follower_count=episodes, # Episode catalog size
            audience_reach_grade=reach_grade
        )

        # 4. Contacts (RSS <itunes:email> and bio extracted emails)
        contacts = []
        if host_email:
            em_domain = host_email.split('@')[-1].lower() if '@' in host_email else ''
            is_tech_owner = any(hd in em_domain for hd in PODCAST_HOSTING_DOMAINS)
            c_type = "TECHNICAL_FEED_OWNER" if is_tech_owner else "EMAIL"
            v_status = "TECHNICAL_FEED_OWNER" if is_tech_owner else "SYNTAX_VALIDATED"
            c_purpose = "TECHNICAL_HOSTING" if is_tech_owner else "PARTNERSHIP"
            c_conf = 0.4 if is_tech_owner else 0.85

            contacts.append(BusinessContactRecord(
                creator_id=creator_id,
                account_id=account_id,
                contact_type=c_type,
                contact_value=host_email,
                source_url=feed_url or view_url,
                is_primary=(not is_tech_owner),
                email_syntax_valid=True,
                verification_status=v_status,
                contact_purpose=c_purpose,
                confidence_score=c_conf
            ))

        # Check description for additional explicit creator business emails
        extra_emails = extract_emails(description)
        has_primary_non_tech = any(c.is_primary for c in contacts)
        for idx, e in enumerate(extra_emails):
            ce = clean_email(e)
            if ce and ce != host_email:
                contacts.append(BusinessContactRecord(
                    creator_id=creator_id,
                    account_id=account_id,
                    contact_type="EMAIL",
                    contact_value=ce,
                    source_url=view_url,
                    is_primary=(not has_primary_non_tech and idx == 0), # Explicit bio email takes precedence over RSS host
                    email_syntax_valid=True,
                    verification_status="SYNTAX_VALIDATED",
                    contact_purpose="PARTNERSHIP",
                    confidence_score=0.9
                ))

        # Only pass verified creator business email (never TECHNICAL_FEED_OWNER) to intent scorer
        primary_creator_email = next(
            (c.contact_value for c in contacts if c.contact_type == "EMAIL" and c.is_primary),
            None
        )

        # 5. Partnership Intent Scoring
        combined_text = f"{description} {podcast_name} {artist_name}"
        intent_res = self.scorer.score_text(combined_text, detected_email=primary_creator_email)
        statement, proof_snippet = TextAnalyzer.extract_normalized_statement_and_proof(
            description or combined_text,
            strip_html=True,
        )
        invitation = None
        if intent_res["intent_score"] > 0:
            invitation = PartnershipInvitationRecord(
                creator_id=creator_id,
                account_id=account_id,
                partnership_intent_detected=True,
                invitation_statement=statement,
                proof_snippet=proof_snippet,
                source_url=view_url,
                partnership_type="Podcast Sponsorship / Guest Interview",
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
            reach_score=min(episodes * 1.5, 100.0),
            overall_lead_score=round(min((episodes * 0.8) + (intent_res["intent_score"] * 0.6), 100.0), 1),
            lead_tier=LeadTier.TIER_A if (episodes > 100 and host_email) else LeadTier.TIER_B
        )

        # Thematic Topic Classification
        topics = TopicClassifier.classify(creator_id, f"{podcast_name} {artist_name} {description}")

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

    def discover_podcasts(self, query: str, limit: int = 10) -> List[FullCreatorProfileBundle]:
        """
        Runs search and processes podcast results into the master repository.
        """
        items = self.search_podcasts(query, limit=limit)
        bundles = []
        for it in items:
            bundle = self.extract_podcast_bundle(it, persist=True)
            if bundle:
                bundles.append(bundle)
        return bundles
