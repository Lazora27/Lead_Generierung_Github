"""
Offline regression and edge-case tests for LU2 improvements:
1. Mastodon _is_automated_account fixture table (handles, flags, display names, bios)
2. Mastodon & GitHub pagination, rate-limit handling, and partial/malformed API fixtures
3. quality_warnings JSON serialization & round-trip persistence
4. TextAnalyzer.extract_normalized_statement_and_proof shared parser across adapters
"""
import io
import json
import urllib.error
from pathlib import Path

import pytest

from core.intent_scorer import PartnershipIntentScorer
from core.models import ScoringResult
from database.storage_master import MasterLeadRepository
from discovery.bluesky_adapter import BlueskyDiscoveryAdapter
from discovery.github_adapter import GitHubDiscoveryAdapter
from discovery.mastodon_adapter import MastodonDiscoveryAdapter
from discovery.podcast_adapter import PodcastDiscoveryAdapter
from scrapers.text_analyzer import TextAnalyzer


@pytest.mark.parametrize(
    "account_data,combined_bio,expected_is_bot",
    [
        # Bot handles (including autobot_markets and suffixed/prefixed variants)
        ({"acct": "tradingbot"}, "", True),
        ({"acct": "autobot_markets"}, "", True),
        ({"acct": "autobot_markets@mastodon.social"}, "", True),
        ({"acct": "tradingbot_eu"}, "", True),
        ({"acct": "newsbot99"}, "", True),
        ({"acct": "price_bot"}, "", True),
        ({"acct": "bot_alerts"}, "", True),
        ({"acct": "feed-bot.de"}, "", True),
        ({"acct": "bot"}, "", True),
        ({"username": "cryptobot"}, "", True),
        ({"acct": "scalpbot"}, "", True),
        ({"acct": "fxbot"}, "", True),
        ({"acct": "arbbot"}, "", True),
        ({"acct": "quantbot_eu"}, "", True),
        ({"acct": "signalbot@mastodon.social"}, "", True),
        ({"acct": "copybot"}, "", True),
        ({"acct": "pipbot99"}, "", True),
        # Legitimate human/brand handles containing "bot" substring
        ({"acct": "quant_robotics"}, "", False),
        ({"acct": "bottom_fisher"}, "", False),
        ({"acct": "abbott_finance"}, "", False),
        ({"acct": "john_cabot"}, "", False),
        ({"acct": "talbot_capital"}, "", False),
        ({"acct": "algo_marcus@mastodon.social"}, "", False),
        ({"acct": "nicole_markets"}, "", False),
        # Explicit API flags (bool, string, int)
        ({"acct": "human", "bot": True}, "", True),
        ({"acct": "human", "bot": "true"}, "", True),
        ({"acct": "human", "bot": 1}, "", True),
        ({"acct": "human", "group": "yes"}, "", True),
        ({"acct": "human", "bot": False, "group": 0}, "", False),
        ({"acct": "human", "bot": "false", "group": None}, "", False),
        # Display name & bio signals
        ({"acct": "human", "display_name": "BTC Price Bot"}, "", True),
        ({"acct": "human", "display_name": "Robotics Research Lab"}, "", False),
        ({"acct": "human"}, "This is a bot posting automated feed updates.", True),
        ({"acct": "human"}, "I build Python trading bots for futures.", False),
        # Defensive non-string inputs
        ({"acct": None, "username": None, "display_name": None}, "", False),
    ],
)
def test_mastodon_is_automated_account_fixture_table(account_data, combined_bio, expected_is_bot):
    assert MastodonDiscoveryAdapter._is_automated_account(account_data, combined_bio=combined_bio) is expected_is_bot


def test_mastodon_pagination_rate_limit_and_partial_responses(tmp_path: Path):
    repo = MasterLeadRepository(db_path=tmp_path / "mstdn.db")
    calls = []

    def fake_http_get(url: str, _headers: dict):
        calls.append(url)
        if "offset=" not in url:
            return {
                "accounts": [
                    {"id": str(i), "acct": f"trader_{i}", "note": "Futures"}
                    for i in range(40)
                ]
            }
        # Second page hits HTTP 429 rate limit -> must stop immediately without retrying
        raise urllib.error.HTTPError(
            url=url,
            code=429,
            msg="Too Many Requests",
            hdrs={"Retry-After": "60"},
            fp=io.BytesIO(b""),
        )

    adapter = MastodonDiscoveryAdapter(repo=repo, http_get=fake_http_get)
    accounts = adapter.search_accounts("futures", limit=60)
    assert len(accounts) == 40
    assert len(calls) == 2

    # Partial / malformed account fields must not crash extract_account_bundle
    partial_bundle = adapter.extract_account_bundle(
        {
            "id": "555",
            "acct": "partial_trader",
            "followers_count": "not-a-number",
            "statuses_count": "invalid",
            "fields": "unexpected-string",
            "note": "<p>Futures research. Open for collaborations: collab@partial.io</p>",
        },
        persist=False,
    )
    assert partial_bundle is not None
    assert partial_bundle.performance.follower_count == 0
    assert partial_bundle.performance.total_content_count == 0
    assert partial_bundle.contacts[0].contact_value == "collab@partial.io"
    assert adapter.extract_account_bundle(None, persist=False) is None  # type: ignore[arg-type]


def test_github_pagination_rate_limit_and_partial_responses(tmp_path: Path):
    repo = MasterLeadRepository(db_path=tmp_path / "gh.db")
    calls = []

    def fake_http_get(url: str, _headers: dict):
        calls.append(url)
        if "page=1" in url:
            return {
                "items": [
                    {
                        "name": f"repo_{i}",
                        "description": "Quant backtest",
                        "stargazers_count": "bad-int" if i == 0 else i,
                        "owner": {"login": f"dev_{i}", "id": 1000 + i},
                    }
                    for i in range(100)
                ]
            }
        # Page 2 hits GitHub 403 rate limit -> stops immediately
        raise urllib.error.HTTPError(
            url=url,
            code=403,
            msg="Forbidden",
            hdrs={"X-RateLimit-Remaining": "0", "Retry-After": "30"},
            fp=io.BytesIO(b""),
        )

    adapter = GitHubDiscoveryAdapter(repo=repo, http_get=fake_http_get)
    items = adapter.search_quant_repositories("quant", limit=150)
    assert len(items) == 100
    assert len(calls) == 2

    # Partial / malformed repo item & user_data handling
    assert adapter.extract_repo_creator_bundle(None, persist=False) is None  # type: ignore[arg-type]
    bundle = adapter.extract_repo_creator_bundle(items[0], persist=False, user_data={"followers": "NaN", "blog": 123})
    assert bundle is not None
    assert bundle.performance.follower_count == 0


def test_github_discover_stops_enrichment_on_rate_limit(tmp_path: Path):
    repo = MasterLeadRepository(db_path=tmp_path / "gh_enrich.db")
    profile_calls = []

    def fake_http_get(url: str, _headers: dict):
        if "/search/repositories" in url:
            return {
                "items": [
                    {
                        "name": "repo_a",
                        "description": "Quant backtest. Open for collaborations: a@quant.io",
                        "stargazers_count": 10,
                        "owner": {"login": "dev_a", "id": 1},
                    },
                    {
                        "name": "repo_b",
                        "description": "Futures trading. Open for collaborations: b@quant.io",
                        "stargazers_count": 20,
                        "owner": {"login": "dev_b", "id": 2},
                    },
                ]
            }
        profile_calls.append(url)
        raise urllib.error.HTTPError(
            url=url,
            code=403,
            msg="Forbidden",
            hdrs={"X-RateLimit-Remaining": "0", "Retry-After": "60"},
            fp=io.BytesIO(b""),
        )

    adapter = GitHubDiscoveryAdapter(repo=repo, http_get=fake_http_get)
    bundles = adapter.discover_quant_creators(query="quant", limit=2, enrich_profiles=True)
    assert len(bundles) == 2
    assert len(profile_calls) == 1


def test_quality_warnings_json_serialization_roundtrip():
    scorer = PartnershipIntentScorer()

    # Case 1: Off-niche + missing email + weak collab triggers quality_warnings
    warn_res = scorer.evaluate(
        text="Travel photography blog. Business inquiries welcome.",
        detected_email=None,
    )
    assert len(warn_res.quality_warnings) >= 2

    # Pydantic JSON round-trip
    raw_json = warn_res.model_dump_json()
    restored = ScoringResult.model_validate_json(raw_json)
    assert restored.quality_warnings == warn_res.quality_warnings
    assert restored.score == warn_res.score

    # score_text() dictionary JSON serialization round-trip
    score_dict = scorer.score_text(
        text="Travel photography blog. Business inquiries welcome.",
        detected_email=None,
    )
    serialized = json.dumps(score_dict, ensure_ascii=False)
    deserialized = json.loads(serialized)
    assert deserialized["quality_warnings"] == warn_res.quality_warnings

    # Case 2: Strong on-niche green lead produces empty quality_warnings list
    clean_res = scorer.evaluate(
        text="FTMO & Futures trading. Looking for content and research partners. Email proposals to collab@ftmo-quant.io",
        detected_email="collab@ftmo-quant.io",
    )
    assert clean_res.quality_warnings == []
    assert ScoringResult.model_validate_json(clean_res.model_dump_json()).quality_warnings == []


def test_shared_normalized_statement_and_proof_parser(tmp_path: Path):
    # Empty / None input
    assert TextAnalyzer.extract_normalized_statement_and_proof(None) == ("Kein Statement gefunden", "")
    assert TextAnalyzer.extract_normalized_statement_and_proof("   ") == ("Kein Statement gefunden", "")

    # HTML + excessive whitespace + long text bounded to 250 / 300
    long_filler = " ".join(["orderflow"] * 100)
    html_text = (
        f"<p>Futures &amp; Quant   Trading.<br/>"
        f"Looking for content and research partners. {long_filler} "
        f"Email: partners@quant.io</p>"
    )
    stmt, proof = TextAnalyzer.extract_normalized_statement_and_proof(html_text, strip_html=True)
    assert "<p>" not in stmt and "<p>" not in proof
    assert "  " not in stmt and "  " not in proof
    assert len(stmt) <= 250
    assert len(proof) <= 300

    # Verify adapters (Bluesky & Podcast) use normalized bounds
    repo = MasterLeadRepository(db_path=tmp_path / "norm.db")
    bsky = BlueskyDiscoveryAdapter(repo=repo)
    b_bundle = bsky.extract_actor_bundle(
        {
            "did": "did:plc:norm1",
            "handle": "norm.bsky.social",
            "description": f"Looking for research and data partnerships. {long_filler} collab@norm.io",
        },
        persist=False,
    )
    assert b_bundle is not None and b_bundle.invitation is not None
    assert len(b_bundle.invitation.invitation_statement) <= 250
    assert len(b_bundle.invitation.proof_snippet) <= 300

    pod = PodcastDiscoveryAdapter(repo=repo)
    p_bundle = pod.extract_podcast_bundle(
        {
            "collectionId": 99001,
            "collectionName": "Quant Pod",
            "artistName": "Quant Host",
            "description": "<p>Futures &amp; Prop Trading. Open for collaborations: host@quantpod.io</p>",
        },
        persist=False,
    )
    assert p_bundle is not None and p_bundle.invitation is not None
    assert "<p>" not in p_bundle.invitation.invitation_statement
    assert "<p>" not in p_bundle.invitation.proof_snippet


def test_mastodon_and_github_malformed_types_and_pagination_dedup(tmp_path: Path):
    # Mastodon: paginated deduplication + non-string field resilience
    m_repo = MasterLeadRepository(db_path=tmp_path / "mstdn_edge.db")

    def fake_mstdn_get(url: str, _headers: dict):
        if "offset=" not in url:
            return {
                "accounts": [{"id": str(i), "acct": f"u_{i}", "note": "Futures"} for i in range(40)]
            }
        # Page 2 repeats id "39" and adds id "40"
        return {
            "accounts": [
                {"id": "39", "acct": "u_39", "note": "Futures"},
                {"id": "40", "acct": "u_40", "note": "Futures"},
            ]
        }

    m_adapter = MastodonDiscoveryAdapter(repo=m_repo, http_get=fake_mstdn_get)
    accounts = m_adapter.search_accounts("futures", limit=50)
    assert [a["id"] for a in accounts] == [str(i) for i in range(41)]

    assert m_adapter.extract_account_bundle({"id": "1", "acct": 123}, persist=False) is None
    m_bundle = m_adapter.extract_account_bundle(
        {
            "id": 777,
            "acct": "safe_trader",
            "display_name": 999,
            "url": 123,
            "avatar": ["bad"],
            "note": "Futures research. Open for collaborations: safe@trader.io",
        },
        persist=False,
    )
    assert m_bundle is not None
    assert m_bundle.creator.canonical_name == "safe_trader"
    assert m_bundle.account.canonical_url.endswith("/@safe_trader")
    assert m_bundle.account.avatar_url is None

    # GitHub: lowercase rate-limit header + non-string malformed fields
    g_repo = MasterLeadRepository(db_path=tmp_path / "gh_edge.db")

    def fake_gh_get(url: str, _headers: dict):
        raise urllib.error.HTTPError(
            url=url,
            code=403,
            msg="Forbidden",
            hdrs={"x-ratelimit-remaining": "0", "retry-after": "45"},
            fp=io.BytesIO(b""),
        )

    g_adapter = GitHubDiscoveryAdapter(repo=g_repo, http_get=fake_gh_get)
    assert g_adapter.search_quant_repositories("quant", limit=10) == []
    assert g_adapter._last_rate_limited is True

    g_bundle = g_adapter.extract_repo_creator_bundle(
        {
            "name": 123,
            "description": ["not-a-str"],
            "html_url": 456,
            "language": 789,
            "stargazers_count": "bad",
            "owner": {"login": "quantdev", "id": 42, "html_url": None, "avatar_url": 99},
        },
        persist=False,
        user_data={"bio": 123, "email": ["bad"], "name": None, "blog": 100, "followers": "bad"},
    )
    assert g_bundle is not None
    assert g_bundle.creator.canonical_name == "quantdev"
    assert g_bundle.account.canonical_url == "https://github.com/quantdev"
    assert g_bundle.account.avatar_url is None


def test_mastodon_search_stops_when_page_has_no_new_accounts(tmp_path: Path):
    repo = MasterLeadRepository(db_path=tmp_path / "mstdn_loop.db")
    calls = []
    duplicate_page = [
        {"id": str(i), "acct": f"dup_{i}", "note": "Futures"}
        for i in range(40)
    ]

    def fake_http_get(url: str, _headers: dict):
        calls.append(url)
        # Every page returns the exact same 40 accounts (len == page_limit)
        return {"accounts": duplicate_page}

    adapter = MastodonDiscoveryAdapter(repo=repo, http_get=fake_http_get)
    accounts = adapter.search_accounts("futures", limit=100)
    assert len(accounts) == 40
    # Page 1 collects 40 new accounts; Page 2 has 0 new accounts -> breaks immediately
    assert len(calls) == 2


def test_github_403_with_remaining_quota_is_not_treated_as_rate_limit(tmp_path: Path):
    repo = MasterLeadRepository(db_path=tmp_path / "gh_403.db")

    def fake_gh_get(url: str, _headers: dict):
        raise urllib.error.HTTPError(
            url=url,
            code=403,
            msg="Forbidden",
            hdrs={"X-RateLimit-Remaining": "1"},
            fp=io.BytesIO(b""),
        )

    adapter = GitHubDiscoveryAdapter(repo=repo, http_get=fake_gh_get)
    assert adapter.search_quant_repositories("quant", limit=10) == []
    assert adapter._last_rate_limited is False
