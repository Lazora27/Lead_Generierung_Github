"""
Regression tests for LU6 improvements:
1. Explicit TypeError with descriptive message for non-2-tuple fetch_page returns
2. Callback exception propagation (fetch_page and on_truncated)
3. Pagination truncation telemetry aggregation in run_brand_discovery_matrix
4. CLI truncation warning surfacing in cmd_discover_universal and cmd_discover_brand_matrix
"""
import pytest

import cli
from database.storage_master import MasterLeadRepository
from discovery.pagination import paginate_search_results
from pipeline.universal_discovery_engine import UniversalDiscoveryEngine


@pytest.mark.parametrize("bad_return", [None, [], {}, (1,), (1, False, "extra")])
def test_paginate_search_results_rejects_non_two_tuple_with_clear_type_error(bad_return):
    with pytest.raises(TypeError, match="2-tuple"):
        paginate_search_results(
            limit=5,
            max_page_size=2,
            max_pages=2,
            fetch_page=lambda _p, _o, _s: bad_return,  # type: ignore[return-value,arg-type]
        )


def test_paginate_search_results_propagates_callback_exceptions():
    def failing_fetch_page(_p: int, _o: int, _s: int):
        raise RuntimeError("upstream fetch failure")

    with pytest.raises(RuntimeError, match="upstream fetch failure"):
        paginate_search_results(
            limit=5,
            max_page_size=2,
            max_pages=2,
            fetch_page=failing_fetch_page,
        )

    def failing_on_truncated(_mp: int, _lim: int, _col: int) -> None:
        raise RuntimeError("telemetry sink failure")

    # Not triggered when limit is satisfied before max_pages
    ok_items = paginate_search_results(
        limit=2,
        max_page_size=2,
        max_pages=2,
        fetch_page=lambda page, _o, size: ([{"id": f"{page}_{i}"} for i in range(size)], False),
        item_key=lambda item: item["id"],
        page_based=True,
        on_truncated=failing_on_truncated,
    )
    assert len(ok_items) == 2

    # Propagates when max_pages truncates before reaching limit
    with pytest.raises(RuntimeError, match="telemetry sink failure"):
        paginate_search_results(
            limit=10,
            max_page_size=2,
            max_pages=2,
            fetch_page=lambda page, _o, size: ([{"id": f"{page}_{i}"} for i in range(size)], False),
            item_key=lambda item: item["id"],
            page_based=True,
            on_truncated=failing_on_truncated,
        )


def test_brand_discovery_matrix_aggregates_truncation_telemetry(tmp_path, monkeypatch):
    repo = MasterLeadRepository(db_path=tmp_path / "lu6_brand_matrix.db")
    engine = UniversalDiscoveryEngine(repo=repo)

    monkeypatch.setattr(
        engine.brand_engine,
        "generate_brand_queries",
        lambda max_per_brand=2: [{"query": "AlphaFirm"}, {"query": "BetaFirm"}],
    )
    monkeypatch.setattr("pipeline.universal_discovery_engine.time.sleep", lambda _sec: None)

    def fake_multi_query(query: str, platforms=None, limit_per_platform: int = 5, session_id=None):
        truncated = (
            [{"platform": "GITHUB", "max_pages": 2, "limit": limit_per_platform, "collected": 4}]
            if query == "AlphaFirm"
            else []
        )
        return {
            "query": query,
            "session_id": session_id,
            "duration_seconds": 0.1,
            "raw_results_discovered": 4,
            "new_creators_persisted": 2,
            "contacts_found": 1,
            "partnership_invitations_found": 1,
            "telemetry": {
                "unique_creators_per_minute": 10.0,
                "business_contacts_per_hour": 60.0,
                "pagination_truncated": len(truncated) > 0,
                "truncated_platforms": truncated,
            },
        }

    monkeypatch.setattr(engine, "run_multi_platform_query", fake_multi_query)

    res = engine.run_brand_discovery_matrix(max_brands=1, limit_per_platform=5)
    assert res["queries_executed"] == 2
    assert res["total_new_creators"] == 4
    assert res["total_contacts"] == 2
    assert res["telemetry"]["pagination_truncated"] is True
    assert res["telemetry"]["truncated_platforms"] == [
        {
            "platform": "GITHUB",
            "max_pages": 2,
            "limit": 5,
            "collected": 4,
            "query": "AlphaFirm",
        }
    ]


def test_cli_surfaces_pagination_truncation_warning(monkeypatch):
    printed = []
    monkeypatch.setattr(cli.console, "print", lambda msg, *a, **kw: printed.append(str(msg)))
    monkeypatch.setattr(cli, "cmd_master_stats", lambda: None)

    class FakeEngine:
        def run_multi_platform_query(self, query: str, limit_per_platform: int = 5):
            return {
                "duration_seconds": 0.2,
                "raw_results_discovered": 4,
                "new_creators_persisted": 2,
                "contacts_found": 1,
                "partnership_invitations_found": 0,
                "telemetry": {
                    "pagination_truncated": True,
                    "truncated_platforms": [{"platform": "GITHUB"}, {"platform": "MASTODON"}],
                },
            }

        def run_brand_discovery_matrix(self, max_brands: int = 5, limit_per_platform: int = 5):
            return {
                "queries_executed": 2,
                "total_new_creators": 3,
                "total_contacts": 1,
                "telemetry": {
                    "pagination_truncated": True,
                    "truncated_platforms": [{"platform": "GITHUB", "query": "BrandA"}],
                },
            }

    monkeypatch.setattr(cli, "UniversalDiscoveryEngine", FakeEngine)

    cli.cmd_discover_universal("quant", limit=5)
    assert any("Pagination-Limit erreicht" in line and "GITHUB, MASTODON" in line for line in printed)

    printed.clear()
    cli.cmd_discover_brand_matrix(brands=1, limit=5)
    assert any("Pagination-Limit erreicht" in line and "GITHUB" in line for line in printed)
