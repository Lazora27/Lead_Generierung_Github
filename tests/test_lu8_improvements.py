"""
Tests for LU8 improvements:
1. Lightweight HTML/UI check for ui/dashboard.html (#truncationBanner + loadDiscoveryTelemetry)
2. MasterExporter.export_telemetry_json stale-file cleanup and overwrite on non-truncated runs
3. Repo/DB roundtrip for save_discovery_telemetry / get_latest_discovery_telemetry (missing checkpoint & invalid JSON)
4. CLI _print_truncation_warning edge cases with missing max_pages/limit/collected or None values
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cli
from database.storage_master import MasterLeadRepository
from exports.master_exporter import MasterExporter


def test_dashboard_html_includes_truncation_banner_and_telemetry_loader():
    dashboard_path = Path(__file__).resolve().parent.parent / "ui" / "dashboard.html"
    html = dashboard_path.read_text(encoding="utf-8")

    assert 'id="truncationBanner"' in html
    assert "async function loadDiscoveryTelemetry()" in html
    assert "fetch('../data/discovery_telemetry.json')" in html
    assert "telemetry.pagination_truncated" in html
    assert "telemetry.truncated_platforms" in html
    assert "loadDiscoveryTelemetry();" in html


def test_export_telemetry_json_clears_stale_file_and_overwrites_on_new_run(tmp_path):
    repo = MasterLeadRepository(db_path=tmp_path / "lu8_exporter.db")
    exporter = MasterExporter(repo=repo)
    telemetry_path = tmp_path / "discovery_telemetry.json"

    # Stale file on disk when DB has no telemetry should be removed
    telemetry_path.write_text('{"pagination_truncated": true}', encoding="utf-8")
    result_none = exporter.export_telemetry_json(output_path=telemetry_path)
    assert result_none is None
    assert not telemetry_path.exists()

    # Truncated run writes telemetry JSON
    repo.save_discovery_telemetry(
        "sess_truncated",
        {
            "pagination_truncated": True,
            "truncated_platforms": [{"platform": "GITHUB", "max_pages": 2, "limit": 5, "collected": 4}],
        },
    )
    exported = exporter.export_telemetry_json(output_path=telemetry_path)
    assert exported == telemetry_path
    assert json.loads(telemetry_path.read_text(encoding="utf-8"))["pagination_truncated"] is True

    # Subsequent non-truncated run overwrites the stale truncated telemetry JSON
    repo.save_discovery_telemetry(
        "sess_clean",
        {
            "pagination_truncated": False,
            "truncated_platforms": [],
        },
    )
    exported_clean = exporter.export_telemetry_json(output_path=telemetry_path)
    assert exported_clean == telemetry_path
    payload = json.loads(telemetry_path.read_text(encoding="utf-8"))
    assert payload["session_id"] == "sess_clean"
    assert payload["pagination_truncated"] is False
    assert payload["truncated_platforms"] == []


def test_discovery_telemetry_repo_roundtrip_and_invalid_json(tmp_path):
    repo = MasterLeadRepository(db_path=tmp_path / "lu8_repo.db")

    # Missing checkpoint -> None
    assert repo.get_latest_discovery_telemetry() is None

    # Invalid JSON in checkpoint -> None
    repo.save_checkpoint(
        platform=repo.TELEMETRY_CHECKPOINT_PLATFORM,
        last_identifier="broken",
        processed_count=0,
        state_json="{not-valid-json",
    )
    assert repo.get_latest_discovery_telemetry() is None

    # Non-dict JSON in checkpoint -> None
    repo.save_checkpoint(
        platform=repo.TELEMETRY_CHECKPOINT_PLATFORM,
        last_identifier="list_payload",
        processed_count=0,
        state_json="[1, 2, 3]",
    )
    assert repo.get_latest_discovery_telemetry() is None

    # Valid roundtrip with None truncated_platforms and extra metric
    repo.save_discovery_telemetry(
        "sess_valid",
        {
            "session_id": "should_not_override",
            "pagination_truncated": False,
            "truncated_platforms": None,
            "unique_creators_per_minute": 12.5,
        },
    )
    loaded = repo.get_latest_discovery_telemetry()
    assert loaded == {
        "session_id": "sess_valid",
        "pagination_truncated": False,
        "truncated_platforms": [],
        "unique_creators_per_minute": 12.5,
    }


def test_cli_truncation_warning_handles_missing_detail_fields(monkeypatch):
    printed = []
    monkeypatch.setattr(cli.console, "print", lambda msg, *a, **kw: printed.append(str(msg)))

    # Missing max_pages/limit/collected completely -> no Details suffix
    cli._print_truncation_warning({
        "telemetry": {
            "pagination_truncated": True,
            "truncated_platforms": [{"platform": "YOUTUBE"}],
        }
    })
    # Partial detail fields + None platform
    cli._print_truncation_warning({
        "telemetry": {
            "pagination_truncated": True,
            "truncated_platforms": [{"platform": None, "limit": 5}],
        }
    })
    # truncated_platforms is None
    cli._print_truncation_warning({
        "telemetry": {
            "pagination_truncated": True,
            "truncated_platforms": None,
        }
    })

    assert len(printed) == 3
    assert "1 gekürzt; gekürzte Plattformen: YOUTUBE" in printed[0]
    assert "Details:" not in printed[0]
    assert "1 gekürzt; gekürzte Plattformen: UNKNOWN" in printed[1]
    assert "Details: UNKNOWN (limit=5)" in printed[1]
    assert "0 gekürzt; gekürzte Plattformen: unbekannt" in printed[2]
