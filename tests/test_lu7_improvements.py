"""
Regression tests for LU7 improvements:
1. paginate_search_results rejects generator and custom-iterable returns with TypeError
2. Bluesky, Substack, Reddit, Podcast, and YouTube adapters adopt paginate_search_results + on_truncated
3. UniversalDiscoveryEngine wires on_truncated for all discovery platforms and persists telemetry
4. MasterExporter surfaces pagination_truncated and truncated_platforms in Excel & JSON
5. CLI _print_truncation_warning surfaces count and max_pages/limit/collected details
"""
import json
import pandas as pd
import pytest

import cli
from database.storage_master import MasterLeadRepository
from discovery.bluesky_adapter import BlueskyDiscoveryAdapter
from discovery.pagination import paginate_search_results
from discovery.podcast_adapter import PodcastDiscoveryAdapter
from discovery.reddit_adapter import RedditDiscoveryAdapter
from discovery.substack_adapter import SubstackDiscoveryAdapter
from discovery.youtube_discovery_engine import YouTubeDiscoveryEngine
from exports.master_exporter import MasterExporter
from pipeline.universal_discovery_engine import UniversalDiscoveryEngine


class _CustomIterablePair:
    def __init__(self, items, rate_limited):
        self._data = (items, rate_limited)

    def __iter__(self):
        return iter(self._data)

    def __len__(self):
        return 2


def test_paginate_search_results_rejects_generator_and_custom_iterable():
    with pytest.raises(TypeError, match="2-tuple"):
        paginate_search_results(
            limit=5,
            max_page_size=2,
            max_pages=2,
            fetch_page=lambda _p, _o, _s: (x for x in ([], False)),  # type: ignore[return-value,arg-type]
        )

    with pytest.raises(TypeError, match="2-tuple"):
        paginate_search_results(
            limit=5,
            max_page_size=2,
            max_pages=2,
            fetch_page=lambda _p, _o, _s: _CustomIterablePair([], False),  # type: ignore[return-value,arg-type]
        )


def test_bluesky_adapter_paginates_and_reports_truncation(tmp_path, monkeypatch):
    repo = MasterLeadRepository(db_path=tmp_path / "bsky.db")
    calls = []

    def fake_fetch(url: str, _headers: dict):
        calls.append(url)
        if "cursor=c2" not in url:
            return {
                "actors": [
                    {"did": "did:plc:1", "handle": "a1.bsky.social"},
                    {"did": "did:plc:2", "handle": "a2.bsky.social"},
                ],
                "cursor": "c2",
            }, False
        return {
            "actors": [
                {"did": "did:plc:3", "handle": "a3.bsky.social"},
                {"did": "did:plc:4", "handle": "a4.bsky.social"},
            ],
            "cursor": "c3",
        }, False

    adapter = BlueskyDiscoveryAdapter(repo=repo, http_fetcher=fake_fetch)
    monkeypatch.setattr(adapter, "MAX_PAGE_LIMIT", 2)
    monkeypatch.setattr(adapter, "MAX_SEARCH_PAGES", 2)

    events = []
    actors = adapter.search_actors(
        "quant",
        limit=5,
        on_truncated=lambda mp, lim, col: events.append((mp, lim, col)),
    )
    assert [a["did"] for a in actors] == ["did:plc:1", "did:plc:2", "did:plc:3", "did:plc:4"]
    assert len(calls) == 2
    assert events == [(2, 5, 4)]


def test_substack_adapter_paginates_and_reports_truncation(tmp_path, monkeypatch):
    repo = MasterLeadRepository(db_path=tmp_path / "sub.db")

    def fake_fetch(url: str, _headers: dict):
        page = 0 if "page=0" in url else 1
        return {
            "results": [
                {"id": page * 10 + 1, "subdomain": f"pub{page}1"},
                {"id": page * 10 + 2, "subdomain": f"pub{page}2"},
            ]
        }, False

    adapter = SubstackDiscoveryAdapter(repo=repo, http_fetcher=fake_fetch)
    monkeypatch.setattr(adapter, "MAX_PAGE_LIMIT", 2)
    monkeypatch.setattr(adapter, "MAX_SEARCH_PAGES", 2)

    events = []
    pubs = adapter.search_publications(
        "trading",
        limit=5,
        on_truncated=lambda mp, lim, col: events.append((mp, lim, col)),
    )
    assert len(pubs) == 4
    assert events == [(2, 5, 4)]


def test_reddit_and_podcast_adapters_paginate_and_report_truncation(tmp_path, monkeypatch):
    repo = MasterLeadRepository(db_path=tmp_path / "red_pod.db")

    def fake_reddit(url: str, _headers: dict):
        if "after=t5_next" not in url:
            return {
                "data": {
                    "after": "t5_next",
                    "children": [
                        {"data": {"id": "s1", "display_name": "quant1"}},
                        {"data": {"id": "s2", "display_name": "quant2"}},
                    ],
                }
            }, False
        return {
            "data": {
                "after": "t5_more",
                "children": [
                    {"data": {"id": "s3", "display_name": "quant3"}},
                    {"data": {"id": "s4", "display_name": "quant4"}},
                ],
            }
        }, False

    reddit = RedditDiscoveryAdapter(repo=repo, http_fetcher=fake_reddit)
    monkeypatch.setattr(reddit, "MAX_PAGE_LIMIT", 2)
    monkeypatch.setattr(reddit, "MAX_SEARCH_PAGES", 2)
    reddit_events = []
    subs = reddit.search_subreddits(
        "quant",
        limit=5,
        on_truncated=lambda mp, lim, col: reddit_events.append((mp, lim, col)),
    )
    assert [s["id"] for s in subs] == ["s1", "s2", "s3", "s4"]
    assert reddit_events == [(2, 5, 4)]

    def fake_podcast(url: str, _headers: dict):
        offset = 2 if "offset=2" in url else 0
        return {
            "results": [
                {"collectionId": offset + 1, "collectionName": f"Pod {offset + 1}"},
                {"collectionId": offset + 2, "collectionName": f"Pod {offset + 2}"},
            ]
        }, False

    podcast = PodcastDiscoveryAdapter(repo=repo, http_fetcher=fake_podcast)
    monkeypatch.setattr(podcast, "MAX_PAGE_LIMIT", 2)
    monkeypatch.setattr(podcast, "MAX_SEARCH_PAGES", 2)
    pod_events = []
    pods = podcast.search_podcasts(
        "trading",
        limit=5,
        on_truncated=lambda mp, lim, col: pod_events.append((mp, lim, col)),
    )
    assert [p["collectionId"] for p in pods] == [1, 2, 3, 4]
    assert pod_events == [(2, 5, 4)]


def test_youtube_search_channels_reports_truncation(tmp_path, monkeypatch):
    repo = MasterLeadRepository(db_path=tmp_path / "yt.db")
    yt = YouTubeDiscoveryEngine(repo=repo)
    monkeypatch.setattr(yt, "MAX_PAGE_LIMIT", 2)
    monkeypatch.setattr(yt, "MAX_SEARCH_PAGES", 1)

    class FakeYDL:
        def __init__(self, _opts):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def extract_info(self, _target, download=False):
            return {
                "entries": [
                    {"channel_url": "https://youtube.com/@c1", "channel": "C1", "channel_id": "UC1", "title": "V1"},
                    {"channel_url": "https://youtube.com/@c2", "channel": "C2", "channel_id": "UC2", "title": "V2"},
                ]
            }

    monkeypatch.setattr("discovery.youtube_discovery_engine.yt_dlp.YoutubeDL", FakeYDL)
    events = []
    channels = yt.search_channels(
        "futures",
        max_results=5,
        on_truncated=lambda mp, lim, col: events.append((mp, lim, col)),
    )
    assert len(channels) == 2
    assert events == [(1, 5, 2)]


def test_universal_engine_persists_and_exporter_surfaces_truncation_telemetry(tmp_path, monkeypatch):
    repo = MasterLeadRepository(db_path=tmp_path / "lu7_telemetry.db")
    engine = UniversalDiscoveryEngine(repo=repo)

    monkeypatch.setattr(engine.bluesky_adapter, "MAX_PAGE_LIMIT", 2)
    monkeypatch.setattr(engine.bluesky_adapter, "MAX_SEARCH_PAGES", 2)
    engine.bluesky_adapter.http_fetcher = lambda url, _h: (
        {
            "actors": [
                {
                    "did": f"did:plc:{'a' if 'cursor=p2' not in url else 'b'}{i}",
                    "handle": f"user{'a' if 'cursor=p2' not in url else 'b'}{i}.bsky.social",
                    "displayName": f"User {i}",
                    "description": "Open to research partnerships. Email: collab@example.com",
                }
                for i in range(2)
            ],
            "cursor": "p2" if "cursor=p2" not in url else "p3",
        },
        False,
    )

    res = engine.run_multi_platform_query(
        query="quant",
        platforms=["BLUESKY"],
        limit_per_platform=5,
        session_id="lu7_bsky_session",
    )
    assert res["telemetry"]["pagination_truncated"] is True
    assert res["telemetry"]["truncated_platforms"] == [
        {"platform": "BLUESKY", "max_pages": 2, "limit": 5, "collected": 4}
    ]

    persisted = repo.get_latest_discovery_telemetry()
    assert persisted is not None
    assert persisted["session_id"] == "lu7_bsky_session"
    assert persisted["pagination_truncated"] is True
    assert persisted["truncated_platforms"] == [
        {"platform": "BLUESKY", "max_pages": 2, "limit": 5, "collected": 4}
    ]

    exporter = MasterExporter(repo=repo)
    xlsx_path = exporter.export_excel(output_path=tmp_path / "master.xlsx")
    df_tel = pd.read_excel(xlsx_path, sheet_name="Discovery Telemetry")
    assert len(df_tel) == 1
    assert bool(df_tel.loc[0, "pagination_truncated"]) is True
    assert df_tel.loc[0, "platform"] == "BLUESKY"
    assert int(df_tel.loc[0, "max_pages"]) == 2
    assert int(df_tel.loc[0, "limit"]) == 5
    assert int(df_tel.loc[0, "collected"]) == 4

    json_path = exporter.export_telemetry_json(output_path=tmp_path / "telemetry.json")
    assert json_path is not None and json_path.exists()
    exported_json = json.loads(json_path.read_text(encoding="utf-8"))
    assert exported_json["pagination_truncated"] is True
    assert exported_json["truncated_platforms"][0]["platform"] == "BLUESKY"


def test_cli_truncation_warning_includes_count_and_limits(monkeypatch):
    printed = []
    monkeypatch.setattr(cli.console, "print", lambda msg, *a, **kw: printed.append(str(msg)))

    cli._print_truncation_warning({
        "telemetry": {
            "pagination_truncated": True,
            "truncated_platforms": [
                {"platform": "GITHUB", "max_pages": 2, "limit": 5, "collected": 4},
                {"platform": "BLUESKY", "max_pages": 3, "limit": 10, "collected": 6},
            ],
        }
    })
    assert len(printed) == 1
    msg = printed[0]
    assert "2 gekürzt" in msg
    assert "BLUESKY, GITHUB" in msg
    assert "max_pages=2" in msg
    assert "limit=5" in msg
    assert "collected=4" in msg
