"""
Offline regression and edge-case tests for LU3 improvements:
1. Shared pagination helper (max_pages cap, progress check, deduplication, input validation)
2. Mastodon MAX_SEARCH_PAGES hard cap for large limits and all-seen page loop protection
3. GitHub mixed items list (non-dict entries, duplicates, incomplete owners) & pagination safety
4. TextAnalyzer.extract_normalized_statement_and_proof with plain multiline text & near-empty long inputs across adapters
"""
from pathlib import Path

import pytest

from database.storage_master import MasterLeadRepository
from discovery.bluesky_adapter import BlueskyDiscoveryAdapter
from discovery.github_adapter import GitHubDiscoveryAdapter
from discovery.mastodon_adapter import MastodonDiscoveryAdapter
from discovery.pagination import paginate_search_results
from discovery.podcast_adapter import PodcastDiscoveryAdapter
from discovery.reddit_adapter import RedditDiscoveryAdapter
from scrapers.text_analyzer import TextAnalyzer


def test_paginate_search_results_validation_and_caps():
    with pytest.raises(ValueError):
        paginate_search_results(
            limit=10,
            max_page_size=0,
            max_pages=5,
            fetch_page=lambda _p, _o, _s: ([], False),
        )
    with pytest.raises(ValueError):
        paginate_search_results(
            limit=10,
            max_page_size=10,
            max_pages=0,
            fetch_page=lambda _p, _o, _s: ([], False),
        )
    assert paginate_search_results(
        limit=0,
        max_page_size=10,
        max_pages=5,
        fetch_page=lambda _p, _o, _s: ([{"id": 1}], False),
    ) == []
    assert paginate_search_results(
        limit=0,
        max_page_size=0,
        max_pages=0,
        fetch_page=lambda _p, _o, _s: ([{"id": 1}], False),
    ) == []

    # Stops on page containing only non-dict items (zero progress)
    calls = []

    def fetch_invalid_page(page: int, _offset: int, _size: int):
        calls.append(page)
        return [None, "bad", 123], False

    assert paginate_search_results(
        limit=10,
        max_page_size=3,
        max_pages=5,
        fetch_page=fetch_invalid_page,
    ) == []
    assert calls == [1]


def test_mastodon_hits_max_search_pages_for_large_limit(tmp_path: Path):
    repo = MasterLeadRepository(db_path=tmp_path / "mstdn_cap.db")
    calls = []

    def fake_http_get(url: str, _headers: dict):
        page_idx = len(calls)
        calls.append(url)
        base = page_idx * MastodonDiscoveryAdapter.MAX_PAGE_LIMIT
        return {
            "accounts": [
                {"id": str(base + i), "acct": f"trader_{base + i}", "note": "Futures"}
                for i in range(MastodonDiscoveryAdapter.MAX_PAGE_LIMIT)
            ]
        }

    adapter = MastodonDiscoveryAdapter(repo=repo, http_get=fake_http_get)
    accounts = adapter.search_accounts("futures", limit=2000)

    expected_count = MastodonDiscoveryAdapter.MAX_SEARCH_PAGES * MastodonDiscoveryAdapter.MAX_PAGE_LIMIT
    assert len(calls) == MastodonDiscoveryAdapter.MAX_SEARCH_PAGES
    assert len(accounts) == expected_count


def test_mastodon_all_seen_second_page_stops_immediately(tmp_path: Path):
    repo = MasterLeadRepository(db_path=tmp_path / "mstdn_all_seen.db")
    calls = []
    first_page = [{"id": f"seen_{i}", "acct": f"acct_{i}", "note": "Quant"} for i in range(40)]

    def fake_http_get(url: str, _headers: dict):
        calls.append(url)
        return {"accounts": list(first_page)}

    adapter = MastodonDiscoveryAdapter(repo=repo, http_get=fake_http_get)
    accounts = adapter.search_accounts("quant", limit=120)

    assert len(accounts) == 40
    assert len(calls) == 2


def test_github_mixed_items_dedup_and_incomplete_owners(tmp_path: Path):
    repo = MasterLeadRepository(db_path=tmp_path / "gh_mixed.db")
    calls = []

    def fake_http_get(url: str, _headers: dict):
        calls.append(url)
        if "page=1" in url:
            return {
                "items": [
                    None,
                    "malformed-entry",
                    123,
                    {
                        "id": 101,
                        "name": "valid-repo",
                        "description": "Quant backtest. Open for collaborations: valid@quant.io",
                        "stargazers_count": 50,
                        "owner": {"login": "valid_dev", "id": 10},
                    },
                    {
                        # Duplicate of id 101
                        "id": 101,
                        "name": "valid-repo",
                        "description": "Quant backtest. Open for collaborations: valid@quant.io",
                        "stargazers_count": 50,
                        "owner": {"login": "valid_dev", "id": 10},
                    },
                    {
                        # Incomplete owner (missing id) -> kept by search, safely skipped by bundle extraction
                        "id": 102,
                        "name": "incomplete-owner-repo",
                        "description": "Algo trading",
                        "owner": {"login": "no_id_dev"},
                    },
                    {
                        # Non-dict owner -> safely skipped by bundle extraction
                        "id": 103,
                        "name": "bad-owner-repo",
                        "owner": "not-a-dict",
                    },
                ]
            }
        return {"items": []}

    adapter = GitHubDiscoveryAdapter(repo=repo, http_get=fake_http_get)
    items = adapter.search_quant_repositories("quant", limit=20)

    # Non-dict items and duplicate id=101 are filtered out; 3 unique dict items remain
    assert [it["id"] for it in items] == [101, 102, 103]
    assert len(calls) == 1

    bundles = adapter.discover_quant_creators(query="quant", limit=20, enrich_profiles=False)
    assert len(bundles) == 1
    assert bundles[0].account.handle == "@valid_dev"


def test_github_pagination_stops_on_all_duplicate_page(tmp_path: Path):
    repo = MasterLeadRepository(db_path=tmp_path / "gh_loop.db")
    calls = []
    page_items = [
        {"id": i, "name": f"repo_{i}", "owner": {"login": f"dev_{i}", "id": 100 + i}}
        for i in range(100)
    ]

    def fake_http_get(url: str, _headers: dict):
        calls.append(url)
        return {"items": page_items}

    adapter = GitHubDiscoveryAdapter(repo=repo, http_get=fake_http_get)
    items = adapter.search_quant_repositories("quant", limit=250)

    assert len(items) == 100
    assert len(calls) == 2


def test_normalized_statement_plain_multiline_and_long_empty_across_adapters(tmp_path: Path):
    # Plain text (strip_html=False) with newlines and multiple spaces
    plain_multiline = (
        "Futures\t&   Prop Trading.\r\n\n"
        "Open   for   collaborations:   team@quant.io   \n"
        + ("alpha " * 60)
    )
    stmt, proof = TextAnalyzer.extract_normalized_statement_and_proof(plain_multiline, strip_html=False)
    assert "\n" not in stmt and "\r" not in stmt and "\t" not in stmt
    assert "  " not in stmt
    assert len(stmt) <= 250
    assert len(proof) <= 300

    # Extremely long, almost-empty (whitespace-only) input must consistently yield fallback
    long_whitespace = "   \n\t\r\n   " * 200
    assert TextAnalyzer.extract_normalized_statement_and_proof(long_whitespace) == ("Kein Statement gefunden", "")
    assert TextAnalyzer.extract_normalized_statement_and_proof(long_whitespace, strip_html=True) == (
        "Kein Statement gefunden",
        "",
    )

    repo = MasterLeadRepository(db_path=tmp_path / "norm_lu3.db")

    m_bundle = MastodonDiscoveryAdapter(repo=repo).extract_account_bundle(
        {"id": "1", "acct": "plain_mstdn", "note": plain_multiline},
        persist=False,
    )
    g_bundle = GitHubDiscoveryAdapter(repo=repo).extract_repo_creator_bundle(
        {"name": "plain-repo", "description": plain_multiline, "owner": {"login": "plain_gh", "id": 1}},
        persist=False,
    )
    b_bundle = BlueskyDiscoveryAdapter(repo=repo).extract_actor_bundle(
        {"did": "did:plc:plain1", "handle": "plain.bsky.social", "description": plain_multiline},
        persist=False,
    )
    p_bundle = PodcastDiscoveryAdapter(repo=repo).extract_podcast_bundle(
        {"collectionId": 555, "collectionName": "Plain Pod", "artistName": "Host", "description": plain_multiline},
        persist=False,
    )
    r_bundle = RedditDiscoveryAdapter(repo=repo).extract_subreddit_bundle(
        {"name": "t5_plain", "display_name": "PlainSub", "public_description": plain_multiline},
        persist=False,
    )

    for bundle in (m_bundle, g_bundle, b_bundle, p_bundle, r_bundle):
        assert bundle is not None and bundle.invitation is not None
        assert "\n" not in bundle.invitation.invitation_statement
        assert "  " not in bundle.invitation.invitation_statement
        assert len(bundle.invitation.invitation_statement) <= 250
        assert len(bundle.invitation.proof_snippet) <= 300


def test_github_pagination_constant_per_page_across_non_multiple_limit(tmp_path: Path):
    from urllib.parse import parse_qs, urlparse

    repo = MasterLeadRepository(db_path=tmp_path / "gh_non_multiple.db")
    dataset = [
        {"id": i, "name": f"repo_{i}", "owner": {"login": f"dev_{i}", "id": 1000 + i}}
        for i in range(160)
    ]
    per_pages_seen = []

    def fake_http_get(url: str, _headers: dict):
        qs = parse_qs(urlparse(url).query)
        page = int(qs["page"][0])
        per_page = int(qs["per_page"][0])
        per_pages_seen.append(per_page)
        start = (page - 1) * per_page
        return {"items": dataset[start : start + per_page]}

    adapter = GitHubDiscoveryAdapter(repo=repo, http_get=fake_http_get)
    items = adapter.search_quant_repositories("quant", limit=150)

    assert len(items) == 150
    assert [it["id"] for it in items] == list(range(150))
    assert per_pages_seen == [100, 100]


def test_github_dedup_by_full_name_without_id(tmp_path: Path):
    repo = MasterLeadRepository(db_path=tmp_path / "gh_fullname_dedup.db")

    def fake_http_get(_url: str, _headers: dict):
        return {
            "items": [
                {"full_name": "QuantDev/AlphaBot", "name": "AlphaBot", "owner": {"login": "QuantDev", "id": 1}},
                {"full_name": " quantdev/alphabot ", "name": "AlphaBot", "owner": {"login": "QuantDev", "id": 1}},
                {"full_name": "QuantDev/BetaBot", "name": "BetaBot", "owner": {"login": "QuantDev", "id": 1}},
            ]
        }

    adapter = GitHubDiscoveryAdapter(repo=repo, http_get=fake_http_get)
    items = adapter.search_quant_repositories("quant", limit=10)

    assert [it["name"] for it in items] == ["AlphaBot", "BetaBot"]


def test_text_analyzer_strip_html_true_on_plain_multiline_text():
    plain_text = "Quant   research.\r\n\tOpen\n\nfor   collaborations:   team@quant.io   "
    stmt, proof = TextAnalyzer.extract_normalized_statement_and_proof(plain_text, strip_html=True)
    assert "\n" not in stmt and "\r" not in stmt and "\t" not in stmt
    assert "  " not in stmt
    assert "Open for collaborations:" in stmt
    assert "\n" not in proof and "\r" not in proof and "\t" not in proof
    assert "  " not in proof
    assert "team@quant.io" in proof
