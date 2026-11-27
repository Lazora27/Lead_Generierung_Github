"""
Offline regression and edge-case tests for LU5 improvements:
1. Pagination with item_key=None and missing/None item keys during offset pagination
2. Optional on_truncated callback when max_pages truncates pagination before reaching limit
3. Page-based vs offset-based page_size capping behavior
"""
import logging

import pytest

from database.storage_master import MasterLeadRepository
from discovery.pagination import paginate_search_results
from pipeline.universal_discovery_engine import UniversalDiscoveryEngine


def test_paginate_search_results_item_key_none_and_missing_keys():
    # Case 1: item_key=None collects all dict items without deduplication
    calls_no_key = []
    pages_no_key = {
        0: [{"id": "a"}, {"id": "a"}],
        2: [{"id": "a"}, {"id": "b"}],
    }

    def fetch_no_key(page: int, offset: int, page_size: int):
        calls_no_key.append((page, offset, page_size))
        return pages_no_key.get(offset, []), False

    items_no_key = paginate_search_results(
        limit=3,
        max_page_size=2,
        max_pages=5,
        fetch_page=fetch_no_key,
        item_key=None,
        page_based=False,
    )
    assert items_no_key == [{"id": "a"}, {"id": "a"}, {"id": "a"}]
    assert calls_no_key == [(1, 0, 2), (2, 2, 1)]

    # Case 2: item_key returning None for missing/None keys preserves those items
    # while still deduplicating items with non-None keys
    calls_missing = []
    pages_missing = {
        0: [{"id": "a"}, {"name": "no_id_1"}, {"id": None, "name": "none_id"}],
        3: [{"id": "a"}, {"name": "no_id_2"}, {"id": "b"}],
    }

    def fetch_missing(page: int, offset: int, page_size: int):
        calls_missing.append((page, offset, page_size))
        return pages_missing.get(offset, []), False

    items_missing = paginate_search_results(
        limit=5,
        max_page_size=3,
        max_pages=5,
        fetch_page=fetch_missing,
        item_key=lambda item: item.get("id"),
        page_based=False,
    )
    assert items_missing == [
        {"id": "a"},
        {"name": "no_id_1"},
        {"id": None, "name": "none_id"},
        {"name": "no_id_2"},
        {"id": "b"},
    ]
    assert calls_missing == [(1, 0, 3), (2, 3, 2)]


def test_paginate_search_results_on_truncated_callback(caplog):
    def fetch_full_page(page: int, _offset: int, page_size: int):
        base = (page - 1) * page_size
        return [{"id": base + i} for i in range(page_size)], False

    events = []
    with caplog.at_level(logging.WARNING, logger="DiscoveryPagination"):
        caplog.clear()
        truncated = paginate_search_results(
            limit=10,
            max_page_size=2,
            max_pages=3,
            fetch_page=fetch_full_page,
            item_key=lambda item: str(item["id"]),
            page_based=True,
            on_truncated=lambda mp, lim, col: events.append((mp, lim, col)),
        )
    assert len(truncated) == 6
    assert events == [(3, 10, 6)]
    assert any("max_pages=3" in rec.message for rec in caplog.records)

    # Exact limit reached on max_pages: callback must not fire
    exact_events = []
    exact = paginate_search_results(
        limit=6,
        max_page_size=2,
        max_pages=3,
        fetch_page=fetch_full_page,
        item_key=lambda item: str(item["id"]),
        page_based=True,
        on_truncated=lambda mp, lim, col: exact_events.append((mp, lim, col)),
    )
    assert len(exact) == 6
    assert exact_events == []

    # Partial final page on max_pages (exhausted API): callback must not fire
    exhausted_events = []

    def fetch_exhausted(page: int, _offset: int, page_size: int):
        if page < 3:
            return [{"id": f"{page}_{i}"} for i in range(page_size)], False
        return [{"id": "3_0"}], False

    exhausted = paginate_search_results(
        limit=10,
        max_page_size=2,
        max_pages=3,
        fetch_page=fetch_exhausted,
        item_key=lambda item: item["id"],
        page_based=True,
        on_truncated=lambda mp, lim, col: exhausted_events.append((mp, lim, col)),
    )
    assert len(exhausted) == 5
    assert exhausted_events == []


def test_paginate_search_results_page_based_vs_offset_caps():
    page_based_calls = []

    def fetch_page_based(page: int, _offset: int, page_size: int):
        page_based_calls.append((page, page_size))
        base = (page - 1) * page_size
        return [{"id": base + i} for i in range(page_size)], False

    res_page_based = paginate_search_results(
        limit=5,
        max_page_size=2,
        max_pages=5,
        fetch_page=fetch_page_based,
        item_key=lambda item: str(item["id"]),
        page_based=True,
    )
    assert [item["id"] for item in res_page_based] == [0, 1, 2, 3, 4]
    assert page_based_calls == [(1, 2), (2, 2), (3, 2)]

    offset_calls = []

    def fetch_offset(page: int, offset: int, page_size: int):
        offset_calls.append((page, offset, page_size))
        return [{"id": offset + i} for i in range(page_size)], False

    res_offset = paginate_search_results(
        limit=5,
        max_page_size=2,
        max_pages=5,
        fetch_page=fetch_offset,
        item_key=lambda item: str(item["id"]),
        page_based=False,
    )
    assert [item["id"] for item in res_offset] == [0, 1, 2, 3, 4]
    assert offset_calls == [(1, 0, 2), (2, 2, 2), (3, 4, 1)]


def test_paginate_search_results_rate_limited_suppresses_on_truncated(caplog):
    events = []

    def fetch_rate_limited_on_last_page(page: int, _offset: int, page_size: int):
        if page < 3:
            return [{"id": f"{page}_{i}"} for i in range(page_size)], False
        # Rate limit hit on the max_pages-th page before reaching limit
        return None, True

    with caplog.at_level(logging.WARNING, logger="DiscoveryPagination"):
        caplog.clear()
        items = paginate_search_results(
            limit=10,
            max_page_size=2,
            max_pages=3,
            fetch_page=fetch_rate_limited_on_last_page,
            item_key=lambda item: item["id"],
            page_based=True,
            on_truncated=lambda mp, lim, col: events.append((mp, lim, col)),
        )

    assert len(items) == 4
    assert events == []
    assert not any("reached max_pages" in rec.message for rec in caplog.records)


def test_paginate_search_results_invalid_fetch_page_return_values():
    events = []

    # Non-list items (e.g. None or dict) stop pagination cleanly without triggering on_truncated
    items_none = paginate_search_results(
        limit=10,
        max_page_size=2,
        max_pages=2,
        fetch_page=lambda _p, _o, _s: (None, False),
        on_truncated=lambda mp, lim, col: events.append((mp, lim, col)),
    )
    assert items_none == []
    assert events == []

    items_dict = paginate_search_results(
        limit=10,
        max_page_size=2,
        max_pages=2,
        fetch_page=lambda _p, _o, _s: ({"unexpected": "dict"}, False),  # type: ignore[arg-type]
        on_truncated=lambda mp, lim, col: events.append((mp, lim, col)),
    )
    assert items_dict == []
    assert events == []

    # Non-tuple return (e.g. None instead of (items, rate_limited)) fails fast with TypeError
    with pytest.raises(TypeError):
        paginate_search_results(
            limit=5,
            max_page_size=2,
            max_pages=2,
            fetch_page=lambda _p, _o, _s: None,  # type: ignore[return-value,arg-type]
        )


def test_universal_discovery_engine_records_pagination_truncation_telemetry(tmp_path, monkeypatch):
    repo = MasterLeadRepository(db_path=tmp_path / "lu5_telemetry.db")
    engine = UniversalDiscoveryEngine(repo=repo)

    # Force GitHub pagination to truncate at max_pages=2 before reaching limit=5
    monkeypatch.setattr(engine.github_adapter, "MAX_PER_PAGE", 2)
    monkeypatch.setattr(engine.github_adapter, "MAX_SEARCH_PAGES", 2)
    engine.github_adapter.user_profile_fetcher = lambda _login: None

    def fake_github_http(url: str, _headers: dict):
        # Return 2 distinct repos per page so max_pages=2 collects 4 < limit=5
        page = 1 if "page=1" in url else 2
        return {
            "items": [
                {
                    "id": page * 10 + i,
                    "name": f"repo-{page}-{i}",
                    "full_name": f"quantuser{page}{i}/repo-{page}-{i}",
                    "description": "Quantitative trading backtesting. Contact: collab@quant.dev",
                    "stargazers_count": 50,
                    "html_url": f"https://github.com/quantuser{page}{i}/repo-{page}-{i}",
                    "owner": {
                        "login": f"quantuser{page}{i}",
                        "id": page * 100 + i,
                        "html_url": f"https://github.com/quantuser{page}{i}",
                    },
                }
                for i in range(2)
            ]
        }, False

    engine.github_adapter.http_fetcher = fake_github_http

    res = engine.run_multi_platform_query(
        query="quant",
        platforms=["GITHUB"],
        limit_per_platform=5,
        session_id="lu5_trunc_test",
    )

    assert res["raw_results_discovered"] == 4
    assert res["telemetry"]["pagination_truncated"] is True
    assert res["telemetry"]["truncated_platforms"] == [
        {
            "platform": "GITHUB",
            "max_pages": 2,
            "limit": 5,
            "collected": 4,
        }
    ]

    # When limit is satisfied within max_pages, truncation telemetry remains False / empty
    res_ok = engine.run_multi_platform_query(
        query="quant",
        platforms=["GITHUB"],
        limit_per_platform=4,
        session_id="lu5_ok_test",
    )
    assert res_ok["telemetry"]["pagination_truncated"] is False
    assert res_ok["telemetry"]["truncated_platforms"] == []
