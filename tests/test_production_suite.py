"""
Production Integration & Data Integrity Test Suite.
Tests contact classification, podcast owner exclusion, recursive network extraction,
keyword yield stabilization, duplicate prevention, and funnel telemetry.
"""
import unittest
import tempfile
import os
from pathlib import Path
import sqlite3

from core.models_master import (
    FullCreatorProfileBundle,
    CreatorMasterRecord,
    PlatformAccountRecord,
    PerformanceSnapshotRecord,
    BusinessContactRecord,
    PartnershipInvitationRecord,
    LegalReviewRecord,
    CreatorScoreRecord,
    AccountType,
    PlatformType,
    AudienceReachGrade,
    LeadTier
)
from database.storage_master import MasterLeadRepository
from discovery.recursive_discovery import RecursiveDiscoveryEngine
from discovery.podcast_adapter import PodcastDiscoveryAdapter
from intelligence.keyword_engine import KeywordIntelligenceEngine
from intelligence.funnel_telemetry import DiscoveryFunnelTelemetry
from exports.master_exporter import MasterExporter


class TestProductionSuite(unittest.TestCase):

    def setUp(self):
        self.temp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.temp_db.close()
        self.repo = MasterLeadRepository(db_path=Path(self.temp_db.name))

    def tearDown(self):
        if os.path.exists(self.temp_db.name):
            try:
                os.remove(self.temp_db.name)
            except OSError:
                pass

    def test_podcast_technical_owner_classification(self):
        """
        Verifies that podcast hosting provider emails (e.g. anchor.fm, hubhopper.com)
        are flagged as TECHNICAL_FEED_OWNER rather than creator business contacts.
        """
        adapter = PodcastDiscoveryAdapter(repo=self.repo)

        # 1. Technical hosting provider item
        tech_item = {
            "collectionId": 1001,
            "collectionName": "Trading Show Hosted",
            "artistName": "Trader Joe",
            "feedUrl": "https://anchor.fm/s/podcast/rss",
            "collectionViewUrl": "https://podcasts.apple.com/podcast/id1001"
        }
        # Mock RSS info
        adapter.parse_rss_feed = lambda url: {
            "host_email": "tech-support@anchor.fm",
            "host_name": "Anchor Podcasting Host",
            "description": "Daily futures trading talk.",
            "episode_count": 25,
            "website": None
        }

        bundle = adapter.extract_podcast_bundle(tech_item, persist=True)
        self.assertIsNotNone(bundle)
        self.assertEqual(len(bundle.contacts), 1)
        contact = bundle.contacts[0]
        self.assertEqual(contact.contact_type, "TECHNICAL_FEED_OWNER")
        self.assertEqual(contact.verification_status, "TECHNICAL_FEED_OWNER")
        self.assertFalse(contact.is_primary)

        # 2. Authentic custom-domain podcast owner item
        auth_item = {
            "collectionId": 1002,
            "collectionName": "Institutional Orderflow",
            "artistName": "Alpha Trader",
            "feedUrl": "https://alpatrader.com/feed.rss",
            "collectionViewUrl": "https://podcasts.apple.com/podcast/id1002"
        }
        adapter.parse_rss_feed = lambda url: {
            "host_email": "contact@alphatrader.com",
            "host_name": "Alpha Trader",
            "description": "Institutional volume profile analysis.",
            "episode_count": 80,
            "website": "https://alphatrader.com"
        }

        auth_bundle = adapter.extract_podcast_bundle(auth_item, persist=True)
        self.assertEqual(len(auth_bundle.contacts), 1)
        auth_contact = auth_bundle.contacts[0]
        self.assertEqual(auth_contact.contact_type, "EMAIL")
        self.assertEqual(auth_contact.verification_status, "SYNTAX_VALIDATED")
        self.assertTrue(auth_contact.is_primary)

    def test_recursive_network_link_extraction(self):
        """
        Verifies that unstructured bio text parses connected socials,
        communities, and newsletters into network edges.
        """
        engine = RecursiveDiscoveryEngine(repo=self.repo)
        bio = """
        Professional futures trader.
        Join my Discord: https://discord.gg/futuresedge
        Free Telegram signals: https://t.me/futures_signals
        Subscribe to my Substack: https://orderflow.substack.com
        Follow on X: https://x.com/futuresedge
        Check community: https://whop.com/futures-vip
        """
        edges = engine.extract_network_links(bio, source_creator_id="src_123")
        platforms = {e.target_platform for e in edges}

        self.assertIn("DISCORD", platforms)
        self.assertIn("TELEGRAM", platforms)
        self.assertIn("SUBSTACK", platforms)
        self.assertIn("TWITTER_X", platforms)
        self.assertIn("WHOP", platforms)

    def test_duplicate_detection_preserves_creator_id(self):
        """
        Verifies that re-crawling an existing platform account updates the record
        and preserves the immutable creator_id UUID rather than creating a duplicate.
        """
        cid = "original-uuid-1111"
        c = CreatorMasterRecord(creator_id=cid, canonical_name="Original Name")
        acc = PlatformAccountRecord(
            account_id="yt_test_channel",
            creator_id=cid,
            platform=PlatformType.YOUTUBE,
            platform_native_id="test_channel_id",
            canonical_url="https://youtube.com/channel/test_channel_id"
        )
        perf = PerformanceSnapshotRecord(account_id="yt_test_channel", follower_count=1000)
        bundle = FullCreatorProfileBundle(creator=c, account=acc, performance=perf)

        self.repo.save_creator_bundle(bundle)

        # Verify initial save
        found_id = self.repo.find_creator_by_platform_id("YOUTUBE", "test_channel_id")
        self.assertEqual(found_id, cid)

        # Attempt re-crawl with updated follower count and updated name
        c_updated = CreatorMasterRecord(creator_id=found_id, canonical_name="Updated Name")
        perf_updated = PerformanceSnapshotRecord(account_id="yt_test_channel", follower_count=2500)
        bundle_updated = FullCreatorProfileBundle(creator=c_updated, account=acc, performance=perf_updated)
        self.repo.save_creator_bundle(bundle_updated)

        # Verify only 1 creator exists in DB and name was updated
        with self.repo._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM creators")
            self.assertEqual(cur.fetchone()[0], 1)
            cur.execute("SELECT canonical_name FROM creators WHERE creator_id = ?", (cid,))
            self.assertEqual(cur.fetchone()[0], "Updated Name")

    def test_keyword_efficiency_bayesian_stabilization(self):
        """
        Verifies that keyword efficiency applies shrinkage for small samples (N < 3)
        to prevent a single search result from causing premature optimization.
        """
        engine = KeywordIntelligenceEngine(repo=self.repo)

        # Single search with 100% yield: raw would be high, but shrinkage should pull it towards 40.0
        score_1_search = engine.calculate_efficiency_score(
            total_results=5,
            unique_creators=5,
            qualified_creators=5,
            business_contacts=5,
            partnership_invitations=5,
            free_collab_fit=5,
            search_count=1
        )

        # Three searches with identical performance: should receive full weight
        score_3_searches = engine.calculate_efficiency_score(
            total_results=15,
            unique_creators=15,
            qualified_creators=15,
            business_contacts=15,
            partnership_invitations=15,
            free_collab_fit=15,
            search_count=3
        )

        self.assertLess(score_1_search, score_3_searches)
        self.assertGreaterEqual(score_3_searches, 80.0)

    def test_funnel_telemetry_calculation(self):
        """
        Verifies that DiscoveryFunnelTelemetry correctly computes stages and conversion ratios.
        """
        # Seed 1 creator with contact and invitation
        cid = "funnel-test-id"
        c = CreatorMasterRecord(creator_id=cid, canonical_name="Funnel Creator")
        acc = PlatformAccountRecord(
            account_id="acc_funnel", creator_id=cid, platform=PlatformType.YOUTUBE,
            canonical_url="https://youtube.com/@funnel"
        )
        perf = PerformanceSnapshotRecord(account_id="acc_funnel", follower_count=10000, audience_reach_grade=AudienceReachGrade.GRADE_B)
        contact = BusinessContactRecord(
            creator_id=cid, account_id="acc_funnel", contact_type="EMAIL",
            contact_value="funnel@creator.com", source_url="https://youtube.com/@funnel"
        )
        inv = PartnershipInvitationRecord(
            creator_id=cid, invitation_statement="Open for collaborations",
            proof_snippet="collaborations", source_url="https://youtube.com/@funnel",
            partnership_intent_score=60
        )
        bundle = FullCreatorProfileBundle(
            creator=c, account=acc, performance=perf,
            contacts=[contact], invitation=inv
        )
        self.repo.save_creator_bundle(bundle)

        telemetry = DiscoveryFunnelTelemetry(repo=self.repo)
        funnel = telemetry.get_global_funnel()

        self.assertGreaterEqual(funnel["unique_creators"], 1)
        self.assertGreaterEqual(funnel["creators_with_business_contacts"], 1)
        self.assertGreaterEqual(funnel["partnership_opportunities"], 1)

    def test_master_exporter_files(self):
        """
        Verifies that MasterExporter creates valid Excel and CSV files.
        """
        exporter = MasterExporter(repo=self.repo)
        temp_dir = Path(tempfile.gettempdir())
        xlsx_out = temp_dir / "test_export.xlsx"
        csv_out = temp_dir / "test_export.csv"

        try:
            exporter.export_excel(output_path=xlsx_out)
            exporter.export_csv(output_path=csv_out)
            self.assertTrue(xlsx_out.exists())
            self.assertTrue(csv_out.exists())
            self.assertGreater(os.path.getsize(xlsx_out), 0)
            self.assertGreater(os.path.getsize(csv_out), 0)
        finally:
            if xlsx_out.exists():
                os.remove(xlsx_out)
            if csv_out.exists():
                os.remove(csv_out)


if __name__ == "__main__":
    unittest.main()
