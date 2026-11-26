"""
Offline fixture tests for Q1 improvements:
- Sharper PartnershipIntentScorer (German signals, expanded opt-out/job blocks, niche guard, prop/quant terms)
- KeywordIntelligenceEngine (language-specific modifiers, efficiency-aware ordering)
- Upgraded existing adapters (GitHub user enrichment, Podcast tech-owner exclusion, Bluesky/Reddit/Substack/Telegram)
- New MastodonDiscoveryAdapter (HTML note + profile fields parsing, bot filtering, DB persistence)
"""
import os
import tempfile
import unittest
from pathlib import Path

from core.intent_scorer import PartnershipIntentScorer
from core.models import LegalCategory
from core.models_master import PlatformType
from database.storage_master import MasterLeadRepository
from discovery.bluesky_adapter import BlueskyDiscoveryAdapter
from discovery.github_adapter import GitHubDiscoveryAdapter
from discovery.mastodon_adapter import MastodonDiscoveryAdapter
from discovery.podcast_adapter import PodcastDiscoveryAdapter
from discovery.reddit_adapter import RedditDiscoveryAdapter
from discovery.substack_adapter import SubstackDiscoveryAdapter
from intelligence.keyword_engine import KeywordIntelligenceEngine


class TestQ1IntentAndKeywords(unittest.TestCase):

    def setUp(self):
        self.scorer = PartnershipIntentScorer()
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

    def test_german_partnership_signals_reach_green(self):
        text = (
            "Prop Trading & FTMO Marktanalyse auf Deutsch. "
            "Offen für Kooperationen und Content-Partnerschaften. "
            "Kooperationsanfragen bitte an kooperation@proptrader-de.de"
        )
        res = self.scorer.evaluate(text=text, detected_email="kooperation@proptrader-de.de")
        self.assertEqual(res.category, LegalCategory.GREEN)
        self.assertGreaterEqual(res.score, 65)
        self.assertLessEqual(res.score, 100)

    def test_expanded_opt_out_and_job_seeker_blocks(self):
        opt_out = self.scorer.evaluate("Trading channel. Keine Kooperationen, keine Akquise! mail@trader.de")
        self.assertEqual(opt_out.category, LegalCategory.RED)
        self.assertEqual(opt_out.score, 0)

        job_seeker = self.scorer.evaluate("Quant Python dev. Available for hire, job inquiries: dev@quant.io")
        self.assertEqual(job_seeker.category, LegalCategory.RED)
        self.assertIn("Open for work", job_seeker.matched_phrases)

    def test_off_topic_niche_guard_prevents_green(self):
        cooking_text = (
            "Vegan baking & sourdough recipes! Looking for content and research partners. "
            "Please send your proposals to my business email: baker@sourdough.org"
        )
        res = self.scorer.evaluate(text=cooking_text, detected_email="baker@sourdough.org")
        self.assertEqual(res.breakdown.niche_relevance, 0)
        self.assertEqual(res.category, LegalCategory.YELLOW)

    def test_prop_and_quant_niche_terms_recognized(self):
        text = "FTMO & Orderflow Backtesting with MQL5. Open for collaborations, email partnerships@quantlab.io"
        res = self.scorer.evaluate(text=text, detected_email="partnerships@quantlab.io")
        self.assertEqual(res.breakdown.niche_relevance, 10)

    def test_keyword_engine_german_modifiers_and_efficiency_ranking(self):
        de_queries = self.keyword_engine.generate_search_queries(language="de", limit=2)
        intent_queries = [q["query"] for q in de_queries if q["type"] == "INTENT_FOCUSED"]
        self.assertTrue(any("kooperationsanfragen" in q for q in intent_queries))
        self.assertFalse(any("for business inquiries" in q for q in intent_queries))

        # Record poor yield (>= MIN_SAMPLE_THRESHOLD) for top keyword and verify it drops in ranking
        kws_before = self.keyword_engine.get_keywords(category="PROP_TRADING", language="en")
        first_id = kws_before[0]["keyword_id"]
        for _ in range(self.keyword_engine.MIN_SAMPLE_THRESHOLD):
            self.keyword_engine.record_search_performance(
                keyword_id=first_id,
                results_found=100,
                unique_creators_found=1,
                qualified_leads_count=0,
                business_contacts_found=0,
                partnership_invitations_found=0,
                free_collab_fit_count=0,
                execution_seconds=10.0,
            )
        kws_after = self.keyword_engine.get_keywords(category="PROP_TRADING", language="en")
        self.assertNotEqual(kws_after[0]["keyword_id"], first_id)


class TestQ1AdaptersOfflineFixtures(unittest.TestCase):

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

    def test_github_adapter_with_user_profile_enrichment(self):
        adapter = GitHubDiscoveryAdapter(repo=self.repo)
        repo_fixture = {
            "name": "futures-orderflow-backtest",
            "description": "Python backtesting engine for CME NQ futures.",
            "stargazers_count": 620,
            "language": "Python",
            "html_url": "https://github.com/quantdev/futures-orderflow-backtest",
            "owner": {
                "login": "quantdev",
                "id": 998877,
                "html_url": "https://github.com/quantdev",
                "avatar_url": "https://avatars.githubusercontent.com/u/998877"
            }
        }
        user_fixture = {
            "name": "Alex Quant",
            "bio": "Quant researcher. Looking for research and data partnerships. Send proposals to partnerships@quantdev.io",
            "email": "info@quantdev.io",
            "blog": "https://quantdev.io",
            "followers": 800
        }
        bundle = adapter.extract_repo_creator_bundle(repo_fixture, persist=True, user_data=user_fixture)
        self.assertIsNotNone(bundle)
        self.assertEqual(bundle.creator.canonical_name, "Alex Quant")
        email_contacts = [c for c in bundle.contacts if c.contact_type == "EMAIL"]
        self.assertEqual(len(email_contacts), 2)
        # partnerships@ should be ranked primary over info@
        primary = next(c for c in email_contacts if c.is_primary)
        self.assertEqual(primary.contact_value, "partnerships@quantdev.io")
        self.assertEqual(bundle.legal_review.legal_category, "GREEN")

    def test_podcast_tech_owner_not_counted_as_detected_email(self):
        adapter = PodcastDiscoveryAdapter(repo=self.repo)
        adapter.parse_rss_feed = lambda url: {
            "host_email": "support@anchor.fm",
            "host_name": "Anchor Host",
            "description": "Weekly trading show.",
            "episode_count": 20,
            "website": None
        }
        bundle = adapter.extract_podcast_bundle({
            "collectionId": 55501,
            "collectionName": "Weekly Trading Show",
            "artistName": "Trader Tim",
            "feedUrl": "https://anchor.fm/s/123/rss",
            "collectionViewUrl": "https://podcasts.apple.com/podcast/id55501"
        }, persist=True)
        self.assertIsNotNone(bundle)
        # Should not get +15 email score from anchor.fm technical feed owner
        self.assertEqual(bundle.legal_review.legal_category, "RED")

    def test_bluesky_and_substack_primary_email_and_statement(self):
        bsky = BlueskyDiscoveryAdapter(repo=self.repo)
        b_bundle = bsky.extract_actor_bundle({
            "did": "did:plc:trader123",
            "handle": "orderflow.bsky.social",
            "displayName": "Orderflow Desk",
            "description": (
                "Futures & FTMO analysis. Looking for content and research partners. "
                "Info: info@orderflow.io | Collabs: collab@orderflow.io"
            )
        }, persist=True)
        self.assertIsNotNone(b_bundle)
        prim = [c for c in b_bundle.contacts if c.is_primary]
        self.assertEqual(len(prim), 1)
        self.assertEqual(prim[0].contact_value, "collab@orderflow.io")
        self.assertIn("research partners", b_bundle.invitation.invitation_statement.lower())

        sub = SubstackDiscoveryAdapter(repo=self.repo)
        s_bundle = sub.extract_publication_bundle({
            "id": 7771,
            "subdomain": "quantmacro",
            "name": "Quant Macro Weekly",
            "author_name": "Max Trader",
            "hero_text": "Macro & futures research. Open for collaborations: partnerships@quantmacro.com",
            "rankingDetail": "Thousands of subscribers"
        }, persist=True)
        self.assertIsNotNone(s_bundle)
        self.assertEqual(s_bundle.contacts[0].contact_value, "partnerships@quantmacro.com")

    def test_reddit_adapter_populates_topics(self):
        reddit = RedditDiscoveryAdapter(repo=self.repo)
        bundle = reddit.extract_subreddit_bundle({
            "id": "sub_fut",
            "display_name": "FuturesOrderflow",
            "display_name_prefixed": "r/FuturesOrderflow",
            "title": "CME Futures & Orderflow",
            "public_description": "NQ and ES orderflow traders. Collaboration inquiries: mods@orderflowsub.com",
            "subscribers": 18000,
            "active_user_count": 250
        }, persist=True)
        self.assertIsNotNone(bundle)
        self.assertIsNotNone(bundle.topics)
        self.assertGreater(bundle.topics.futures_relevance_score, 0)

    def test_mastodon_adapter_offline_fixture_and_bot_filter(self):
        adapter = MastodonDiscoveryAdapter(repo=self.repo)

        bot_bundle = adapter.extract_account_bundle({
            "id": "100",
            "acct": "price_bot",
            "username": "price_bot",
            "display_name": "BTC Price Bot",
            "bot": True,
            "note": "<p>Automated BTC alerts</p>",
            "followers_count": 5000,
            "fields": []
        }, persist=True)
        self.assertIsNone(bot_bundle)

        creator_fixture = {
            "id": "20042",
            "acct": "quant_elena@fosstodon.org",
            "username": "quant_elena",
            "display_name": "Elena Quant",
            "bot": False,
            "url": "https://fosstodon.org/@quant_elena",
            "followers_count": 6400,
            "statuses_count": 320,
            "note": "<p>Algorithmic trading &amp; futures backtesting in Python. Looking for research and data partnerships.</p>",
            "fields": [
                {"name": "Partnerships", "value": "Please email proposals to partnerships@elenaquant.io", "verified_at": None},
                {"name": "Website", "value": "<a href=\"https://elenaquant.io\">elenaquant.io</a>", "verified_at": "2026-01-10T00:00:00Z"}
            ]
        }
        bundle = adapter.extract_account_bundle(creator_fixture, persist=True)
        self.assertIsNotNone(bundle)
        self.assertEqual(bundle.account.platform, PlatformType.MASTODON)
        self.assertEqual(bundle.contacts[0].contact_value, "partnerships@elenaquant.io")
        self.assertTrue(bundle.account.verified_badge)
        self.assertEqual(bundle.legal_review.legal_category, "GREEN")
        self.assertIsNotNone(bundle.topics)
        self.assertGreater(bundle.topics.algorithmic_trading_score, 0)
        # Verify persisted in SQLite
        found = self.repo.find_creator_by_platform_id("MASTODON", "20042")
        self.assertEqual(found, bundle.creator.creator_id)


if __name__ == "__main__":
    unittest.main()
