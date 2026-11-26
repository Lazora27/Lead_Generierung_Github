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

import pytest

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
        self.assertEqual(job_seeker.score, 0)
        self.assertEqual(job_seeker.breakdown.niche_relevance, 0)
        self.assertIn("Open for work", job_seeker.matched_phrases)

    def test_off_topic_niche_flags_warning_without_violating_obj2(self):
        cooking_text = (
            "Vegan baking & sourdough recipes! Looking for content and research partners. "
            "Please send your proposals to my business email: baker@sourdough.org"
        )
        res = self.scorer.evaluate(text=cooking_text, detected_email="baker@sourdough.org")
        self.assertEqual(res.breakdown.niche_relevance, 0)
        self.assertEqual(res.score, res.breakdown.total)
        self.assertGreaterEqual(res.score, 65)
        self.assertEqual(res.category, LegalCategory.GREEN)
        self.assertTrue(any("Nischenbezug" in w for w in res.quality_warnings))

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

        # Missing `bot` field: group/relay account, bot handle, or automated bio must still be filtered
        for hidden_bot in [
            {"id": "101", "acct": "btc_alerts", "display_name": "BTC Alerts", "group": True, "note": "<p>Relay</p>"},
            {"id": "102", "acct": "tradingbot", "display_name": "Market Feed", "note": "<p>Open for collaborations</p>"},
            {"id": "103", "acct": "quant_feed", "display_name": "Quant Feed", "note": "<p>Automated account posting RSS feed updates.</p>"},
        ]:
            self.assertIsNone(adapter.extract_account_bundle(hidden_bot, persist=False))

        # Missing `bot` field on a legitimate human creator mentioning "trading bots" must NOT be filtered
        human_creator = adapter.extract_account_bundle({
            "id": "104",
            "acct": "algo_marcus@mastodon.social",
            "display_name": "Marcus Algo",
            "note": "<p>I build Python trading bots for futures. Open for collaborations: collab@marcus.io</p>",
            "followers_count": 800,
            "fields": [],
        }, persist=False)
        self.assertIsNotNone(human_creator)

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

    def test_mastodon_html_note_and_fields_stripped_in_statement_and_proof(self):
        adapter = MastodonDiscoveryAdapter(repo=self.repo)
        fixture = {
            "id": "20099",
            "acct": "html_trader@mastodon.social",
            "username": "html_trader",
            "display_name": "   ",
            "bot": False,
            "followers_count": 1200,
            "note": "<p>Futures &amp; Orderflow<br/>Open for collaborations &amp; research partnerships.</p>",
            "fields": [
                {"name": "Contact", "value": "<a href=\"mailto:collab@htmltrader.io\">collab@htmltrader.io</a>"},
                {"name": "Docs", "value": "<span>Trading &gt; Backtesting</span>"},
            ],
        }
        bundle = adapter.extract_account_bundle(fixture, persist=False)
        self.assertIsNotNone(bundle)
        self.assertIsNone(bundle.creator.first_name)
        self.assertIsNotNone(bundle.invitation)
        for text_val in (bundle.invitation.invitation_statement, bundle.invitation.proof_snippet):
            for tag in ("<p>", "<br", "<a ", "</a>", "<span>", "</span>"):
                self.assertNotIn(tag, text_val)
        self.assertIn("Trading > Backtesting", bundle.invitation.proof_snippet)
        self.assertIn("Futures & Orderflow", bundle.invitation.proof_snippet)
        self.assertEqual(bundle.contacts[0].contact_value, "collab@htmltrader.io")

    def test_mastodon_edge_cases_minimal_long_bio_and_multiple_emails(self):
        adapter = MastodonDiscoveryAdapter(repo=self.repo)
        # Missing id / acct -> None
        self.assertIsNone(adapter.extract_account_bundle({"acct": "no_id"}, persist=False))
        self.assertIsNone(adapter.extract_account_bundle({"id": "999"}, persist=False))

        # Empty note, missing fields -> valid minimal bundle
        minimal = adapter.extract_account_bundle({
            "id": "20100",
            "acct": "minimal_user",
            "note": "",
            "fields": None,
        }, persist=False)
        self.assertIsNotNone(minimal)
        self.assertEqual(minimal.contacts, [])

        # Very long HTML bio + multiple emails
        long_filler = " ".join(["quant"] * 120)
        long_bundle = adapter.extract_account_bundle({
            "id": "20101",
            "acct": "long_bio_user",
            "display_name": "Long Bio Quant",
            "note": (
                f"<p>Looking for research and data partnerships. {long_filler} "
                "General: info@longquant.io | Collabs: partnerships@longquant.io</p>"
            ),
            "fields": [],
        }, persist=False)
        self.assertIsNotNone(long_bundle)
        self.assertLessEqual(len(long_bundle.invitation.invitation_statement), 250)
        self.assertLessEqual(len(long_bundle.invitation.proof_snippet), 300)
        emails = [c for c in long_bundle.contacts if c.contact_type == "EMAIL"]
        self.assertEqual(len(emails), 2)
        self.assertEqual(next(c for c in emails if c.is_primary).contact_value, "partnerships@longquant.io")

    def test_github_edge_cases_missing_owner_and_invalid_blog_urls(self):
        adapter = GitHubDiscoveryAdapter(repo=self.repo)
        # Missing / malformed owner -> clean None
        self.assertIsNone(adapter.extract_repo_creator_bundle({"name": "no-owner"}, persist=False))
        self.assertIsNone(adapter.extract_repo_creator_bundle({"name": "null-owner", "owner": None}, persist=False))
        self.assertIsNone(adapter.extract_repo_creator_bundle({"owner": {"login": "onlylogin"}}, persist=False))

        # Invalid blog URLs ignored; empty bio/description handled cleanly
        for bad_blog in ["not-a-url", "https://", "ftp://files.quant.io", "javascript:alert(1)"]:
            bundle = adapter.extract_repo_creator_bundle(
                {
                    "name": "algo-bot",
                    "description": None,
                    "stargazers_count": None,
                    "owner": {"login": "cleanuser", "id": 12345},
                },
                persist=False,
                user_data={"bio": "", "email": "", "blog": bad_blog, "followers": None},
            )
            self.assertIsNotNone(bundle)
            website_contacts = [c for c in bundle.contacts if c.contact_type == "WEBSITE"]
            self.assertEqual(website_contacts, [])

    def test_github_injected_user_profile_fetcher_success_and_error(self):
        # Success path
        adapter = GitHubDiscoveryAdapter(
            repo=self.repo,
            user_profile_fetcher=lambda login: {
                "name": f"Profile {login}",
                "bio": "Futures backtesting. Open for collaborations: collab@ghquant.io",
                "blog": "https://ghquant.io",
                "followers": 300,
            },
        )
        adapter.search_quant_repositories = lambda query, limit=10: [{
            "name": "nq-backtest",
            "description": "NQ futures backtest",
            "stargazers_count": 40,
            "html_url": "https://github.com/ghquant/nq-backtest",
            "owner": {"login": "ghquant", "id": 887766, "html_url": "https://github.com/ghquant"},
        }]
        bundles = adapter.discover_quant_creators(query="futures", limit=1, enrich_profiles=True)
        self.assertEqual(len(bundles), 1)
        self.assertEqual(bundles[0].creator.canonical_name, "Profile ghquant")
        self.assertEqual(bundles[0].contacts[0].contact_value, "collab@ghquant.io")

        # Error path (fetcher raises) -> fetch_user_profile returns None, discover still succeeds
        def failing_fetcher(_login: str):
            raise RuntimeError("offline simulated error")

        failing_adapter = GitHubDiscoveryAdapter(repo=self.repo, user_profile_fetcher=failing_fetcher)
        self.assertIsNone(failing_adapter.fetch_user_profile("ghquant"))
        failing_adapter.search_quant_repositories = adapter.search_quant_repositories
        fallback_bundles = failing_adapter.discover_quant_creators(query="futures", limit=1, enrich_profiles=True)
        self.assertEqual(len(fallback_bundles), 1)
        self.assertEqual(fallback_bundles[0].creator.canonical_name, "ghquant")

    def test_keyword_engine_deduplication_and_unknown_language_fallback(self):
        engine = KeywordIntelligenceEngine(repo=self.repo)
        # Inject duplicate terms + unknown language 'xx' via get_keywords override
        engine.get_keywords = lambda category=None, language=None: [
            {"keyword_id": 1, "parent_category": "PROP_TRADING", "keyword_term": "FTMO Quant", "language": "xx"},
            {"keyword_id": 2, "parent_category": "PROP_TRADING", "keyword_term": "FTMO Quant", "language": "xx"},
        ]
        queries = engine.generate_search_queries(language="xx", with_intent_modifier=True, limit=10)
        query_strings = [q["query"] for q in queries]
        self.assertEqual(len(query_strings), len(set(query_strings)))
        # Fallback to English default modifiers (PARTNERSHIP_DISCOVERY_MODIFIERS[:3])
        self.assertIn('"FTMO Quant" "for business inquiries"', query_strings)
        self.assertIn('"FTMO Quant" "partnerships"', query_strings)


@pytest.mark.parametrize(
    "text,detected_email,creator_niche,expected_category,expect_niche_positive",
    [
        # Full green: collab >= 20, email >= 15, niche > 0, total >= 65
        (
            "Futures & FTMO trading. Looking for content and research partners. Email proposals to collab@f.io",
            "collab@f.io",
            None,
            LegalCategory.GREEN,
            True,
        ),
        # Off-niche high score (total 90 >= 65) -> strictly GREEN per OBJ-2, with quality_warning for missing niche
        (
            "Travel photography blog. Looking for content and research partners. Send proposals to my business email: hi@travel.io",
            "hi@travel.io",
            None,
            LegalCategory.GREEN,
            False,
        ),
        # Same text WITH explicit creator_niche='trading' -> GREEN without off-niche warning
        (
            "Market research blog. Looking for content and research partners. Send proposals to my business email: hi@macro.io",
            "hi@macro.io",
            "trading",
            LegalCategory.GREEN,
            True,
        ),
        # High collab + content + data + niche (total 70 >= 65), score_email == 0 -> GREEN per OBJ-2 with email warning
        (
            "Futures & FTMO backtesting. Looking for content and research partners for market research.",
            None,
            None,
            LegalCategory.GREEN,
            True,
        ),
        # Email + niche + data (total 38 in 35..64) -> YELLOW
        (
            "Futures & FTMO quant research. Business inquiries to desk@futures.io",
            "desk@futures.io",
            None,
            LegalCategory.YELLOW,
            True,
        ),
        # Low signal (< 35) -> RED
        (
            "Just sharing daily charts.",
            None,
            None,
            LegalCategory.RED,
            False,
        ),
    ],
)
def test_intent_scorer_niche_guard_and_threshold_matrix(
    text, detected_email, creator_niche, expected_category, expect_niche_positive
):
    scorer = PartnershipIntentScorer()
    res = scorer.evaluate(text=text, detected_email=detected_email, creator_niche=creator_niche)
    assert res.score == res.breakdown.total
    assert res.category == expected_category
    if expected_category == LegalCategory.GREEN:
        assert res.score >= 65
    elif expected_category == LegalCategory.YELLOW:
        assert 35 <= res.score < 65
    else:
        assert res.score < 35
    if expect_niche_positive:
        assert res.breakdown.niche_relevance > 0
        assert not any("Nischenbezug" in w for w in res.quality_warnings)
    else:
        assert res.breakdown.niche_relevance == 0
        assert any("Nischenbezug" in w for w in res.quality_warnings)


if __name__ == "__main__":
    unittest.main()
