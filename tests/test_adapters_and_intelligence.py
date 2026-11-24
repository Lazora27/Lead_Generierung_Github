"""
Unit tests for Keyword Engine, Prop Firm Matcher, and Multi-Platform Adapters.
"""
import unittest
import sqlite3
import tempfile
import os
from pathlib import Path

from intelligence.keyword_engine import KeywordIntelligenceEngine
from intelligence.prop_firm_matcher import PropFirmMatcher
from core.models_master import (
    FullCreatorProfileBundle,
    CreatorMasterRecord,
    PlatformAccountRecord,
    PerformanceSnapshotRecord,
    PartnershipInvitationRecord,
    LegalReviewRecord,
    CreatorTopicsRecord,
    PlatformType,
    AccountType,
    AudienceReachGrade,
    TradingAssetClass
)
from database.storage_master import MasterLeadRepository


class TestIntelligenceAndAdapters(unittest.TestCase):

    def setUp(self):
        # Use a temporary file-based SQLite repository for tests
        self.temp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.temp_db.close()
        self.repo = MasterLeadRepository(db_path=Path(self.temp_db.name))
        self.keyword_engine = KeywordIntelligenceEngine(repo=self.repo)

    def tearDown(self):
        if os.path.exists(self.temp_db.name):
            try:
                os.remove(self.temp_db.name)
            except OSError:
                pass

    def test_keyword_engine_seeding_and_queries(self):
        keywords = self.keyword_engine.get_keywords(category="PROP_TRADING")
        self.assertGreater(len(keywords), 0)
        
        # Test query generation with partnership modifiers
        queries = self.keyword_engine.generate_search_queries(category="PROP_TRADING", limit=3)
        self.assertGreater(len(queries), 3)
        self.assertTrue(any(q["type"] == "INTENT_FOCUSED" for q in queries))

        # Test search performance update
        kw_id = keywords[0]["keyword_id"]
        self.keyword_engine.record_search_performance(
            keyword_id=kw_id,
            results_found=10,
            unique_creators_found=4,
            qualified_leads_count=2
        )
        updated_kws = self.keyword_engine.get_keywords(category="PROP_TRADING")
        updated_kw = next(k for k in updated_kws if k["keyword_id"] == kw_id)
        self.assertEqual(updated_kw["search_count"], 1)
        self.assertEqual(updated_kw["unique_creators_found"], 4)
        self.assertGreater(updated_kw["efficiency_score"], 0)

    def test_prop_firm_matcher_futures(self):
        creator = CreatorMasterRecord(
            creator_id="test_creator_123",
            canonical_name="Orderflow Pro",
            account_type=AccountType.CREATOR
        )
        account = PlatformAccountRecord(
            account_id="acc_123",
            creator_id="test_creator_123",
            platform=PlatformType.YOUTUBE,
            platform_native_id="yt_123",
            handle="@orderflowpro",
            canonical_url="https://youtube.com/@orderflowpro"
        )
        perf = PerformanceSnapshotRecord(
            account_id="acc_123",
            follower_count=50000,
            audience_reach_grade=AudienceReachGrade.GRADE_A
        )
        topics = CreatorTopicsRecord(
            creator_id="test_creator_123",
            trading_asset_class=TradingAssetClass.FUTURES,
            futures_relevance_score=0.9,
            algorithmic_trading_score=0.5
        )
        invitation = PartnershipInvitationRecord(
            creator_id="test_creator_123",
            invitation_statement="Open for research and brand partnerships",
            proof_snippet="brand partnerships",
            source_url="https://youtube.com/@orderflowpro",
            partnership_intent_score=75,
            offer_scope_match="DIRECT_MATCH"
        )

        bundle = FullCreatorProfileBundle(
            creator=creator,
            account=account,
            performance=perf,
            topics=topics,
            invitation=invitation
        )

        fits = PropFirmMatcher.evaluate_creator(bundle)
        self.assertGreater(len(fits), 0)
        
        # Apex Trader Funding or Topstep should be the top match for Futures
        top_fit = fits[0]
        self.assertIn(top_fit.prop_firm_name, ["Apex Trader Funding", "Topstep", "Quantica Research & Backtesting Lab"])
        self.assertGreaterEqual(top_fit.fit_score, 80.0)

        collab = PropFirmMatcher.calculate_collaboration_scores(bundle)
        self.assertGreaterEqual(collab["free_collaboration_fit_score"], 60.0)
        self.assertGreaterEqual(collab["research_content_fit_score"], 70.0)


if __name__ == "__main__":
    unittest.main()
