"""
Offline regression and edge-case tests for LU4 improvements:
1. GitHub page-based pagination with very small limit (limit=1)
2. Shared pagination helper offset progress preservation under heavy item_key deduplication
3. Lightweight warning log when max_pages truncates pagination before reaching limit
4. GitHub _repo_item_key() fallback via owner.login + name when id and full_name are absent
"""
import logging
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from database.storage_master import MasterLeadRepository
from discovery.github_adapter import GitHubDiscoveryAdapter
from discovery.pagination import paginate_search_results


def test_github_pagination_small_limit_one(tmp_path: Path):
    repo = MasterLeadRepository(db_path=tmp_path / "gh_limit_one.db")
    seen_params = []

    def fake_http_get(url: str, _headers: dict):
        qs = parse_qs(urlparse(url).query)
        seen_params.append((int(qs["page"][0]), int(qs["per_page"][0])))
        return {
            "items": [
                {"id": 1, "name": "repo_1", "owner": {"login": "dev_1", "id": 11}},
                {"id": 2, "name": "repo_2", "owner": {"login": "dev_2", "id": 12}},
            ]
        }

    adapter = GitHubDiscoveryAdapter(repo=repo, http_get=fake_http_get)
    items = adapter.search_quant_repositories("quant", limit=1)

    assert len(items) == 1
    assert items[0]["id"] == 1
    assert seen_params == [(1, 1)]


def test_paginate_search_results_offset_progress_with_heavy_dedup():
    calls = []
    pages = {
        0: [{"id": "a"}, {"id": "b"}, {"id": "a"}, {"id": "b"}],
        4: [{"id": "a"}, {"id": "c"}, {"id": "d"}],
        7: [{"id": "e"}],
    }

    def fetch_page(page: int, offset: int, page_size: int):
        calls.append((page, offset, page_size))
        return pages.get(offset, []), False

    items = paginate_search_results(
        limit=5,
        max_page_size=4,
        max_pages=5,
        fetch_page=fetch_page,
        item_key=lambda item: item["id"],
        page_based=False,
    )

    assert [item["id"] for item in items] == ["a", "b", "c", "d", "e"]
    assert calls == [(1, 0, 4), (2, 4, 3), (3, 7, 1)]


def test_paginate_search_results_logs_warning_on_max_pages_truncation(caplog):
    def fetch_full_page(page: int, _offset: int, page_size: int):
        base = (page - 1) * page_size
        return [{"id": base + i} for i in range(page_size)], False

    with caplog.at_level(logging.WARNING, logger="DiscoveryPagination"):
        caplog.clear()
        truncated = paginate_search_results(
            limit=10,
            max_page_size=2,
            max_pages=3,
            fetch_page=fetch_full_page,
            item_key=lambda item: str(item["id"]),
            page_based=True,
        )
        assert len(truncated) == 6
        assert any("max_pages=3" in rec.message for rec in caplog.records)

        # Reaching exact limit on max_pages must not log a truncation warning
        caplog.clear()
        exact = paginate_search_results(
            limit=6,
            max_page_size=2,
            max_pages=3,
            fetch_page=fetch_full_page,
            item_key=lambda item: str(item["id"]),
            page_based=True,
        )
        assert len(exact) == 6
        assert not caplog.records

        # Partial final page on max_pages means API exhausted, not max_pages truncation
        caplog.clear()

        def fetch_exhausted_on_last(page: int, _offset: int, page_size: int):
            if page < 3:
                return [{"id": f"{page}_{i}"} for i in range(page_size)], False
            return [{"id": "3_0"}], False

        exhausted = paginate_search_results(
            limit=10,
            max_page_size=2,
            max_pages=3,
            fetch_page=fetch_exhausted_on_last,
            item_key=lambda item: item["id"],
            page_based=True,
        )
        assert len(exhausted) == 5
        assert not caplog.records


def test_github_hits_max_search_pages_logs_warning(tmp_path: Path, caplog):
    repo = MasterLeadRepository(db_path=tmp_path / "gh_max_pages.db")

    def fake_http_get(url: str, _headers: dict):
        qs = parse_qs(urlparse(url).query)
        page = int(qs["page"][0])
        per_page = int(qs["per_page"][0])
        base = (page - 1) * per_page
        return {
            "items": [
                {"id": base + i, "name": f"repo_{base + i}", "owner": {"login": f"dev_{base + i}", "id": base + i}}
                for i in range(per_page)
            ]
        }

    adapter = GitHubDiscoveryAdapter(repo=repo, http_get=fake_http_get)
    over_limit = GitHubDiscoveryAdapter.MAX_SEARCH_PAGES * GitHubDiscoveryAdapter.MAX_PER_PAGE + 10

    with caplog.at_level(logging.WARNING, logger="DiscoveryPagination"):
        items = adapter.search_quant_repositories("quant", limit=over_limit)

    assert len(items) == GitHubDiscoveryAdapter.MAX_SEARCH_PAGES * GitHubDiscoveryAdapter.MAX_PER_PAGE
    assert any(f"max_pages={GitHubDiscoveryAdapter.MAX_SEARCH_PAGES}" in rec.message for rec in caplog.records)


def test_github_dedup_by_owner_login_and_name_fallback(tmp_path: Path):
    repo = MasterLeadRepository(db_path=tmp_path / "gh_owner_name_dedup.db")

    def fake_http_get(_url: str, _headers: dict):
        return {
            "items": [
                {"name": "AlphaBot", "owner": {"login": "QuantDev", "id": 1}},
                {"name": " alphabot ", "owner": {"login": " quantdev ", "id": 1}},
                {"name": "BetaBot", "owner": {"login": "QuantDev", "id": 1}},
            ]
        }

    adapter = GitHubDiscoveryAdapter(repo=repo, http_get=fake_http_get)
    items = adapter.search_quant_repositories("quant", limit=10)

    assert [it["name"] for it in items] == ["AlphaBot", "BetaBot"]
