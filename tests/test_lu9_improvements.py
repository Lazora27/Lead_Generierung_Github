"""
Tests for LU9 improvements:
1. Multi-session discovery telemetry (save/get by session_id, list sessions, exporter session_id selection)
2. ui/dashboard.html loadDiscoveryTelemetry filters non-object entries in truncated_platforms
3. ui/dashboard.html DOM & JS rendering check via BeautifulSoup + Node.js execution
4. MasterExporter.export_telemetry_json default-path & custom-path stale-file cleanup and session filtering,
   plus export_excel fallback when truncated_platforms contains only non-dict entries
5. save_discovery_telemetry / get_latest_discovery_telemetry with missing optional fields
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from database.storage_master import MasterLeadRepository
from exports.master_exporter import MasterExporter


def test_multi_session_telemetry_roundtrip_and_exporter_selection(tmp_path):
    repo = MasterLeadRepository(db_path=tmp_path / "lu9_multisess.db")
    exporter = MasterExporter(repo=repo)
    exporter.exports_dir = tmp_path / "exports"

    repo.save_discovery_telemetry(
        "sess_alpha",
        {
            "pagination_truncated": True,
            "truncated_platforms": [{"platform": "GITHUB", "max_pages": 2, "limit": 10, "collected": 10}],
        },
    )
    repo.save_discovery_telemetry(
        "sess_beta",
        {
            "pagination_truncated": False,
            "truncated_platforms": [],
        },
    )

    # Without session_id -> returns latest ("sess_beta")
    latest = repo.get_latest_discovery_telemetry()
    assert latest is not None
    assert latest["session_id"] == "sess_beta"
    assert latest["pagination_truncated"] is False

    # With explicit session_id -> returns earlier session ("sess_alpha")
    alpha = repo.get_latest_discovery_telemetry(session_id="sess_alpha")
    assert alpha is not None
    assert alpha["session_id"] == "sess_alpha"
    assert alpha["pagination_truncated"] is True
    assert alpha["truncated_platforms"][0]["platform"] == "GITHUB"

    # Unknown session_id -> None
    assert repo.get_latest_discovery_telemetry(session_id="sess_unknown") is None

    # Session listing includes both sessions
    sessions = repo.list_discovery_telemetry_sessions()
    assert set(sessions) == {"sess_alpha", "sess_beta"}

    # Exporter can target specific session_id for JSON and Excel
    alpha_json = exporter.export_telemetry_json(
        output_path=tmp_path / "alpha.json", session_id="sess_alpha"
    )
    assert alpha_json is not None
    assert json.loads(alpha_json.read_text(encoding="utf-8"))["session_id"] == "sess_alpha"

    excel_path = exporter.export_excel(
        output_path=tmp_path / "alpha.xlsx", session_id="sess_alpha"
    )
    df_tel = pd.read_excel(excel_path, sheet_name="Discovery Telemetry")
    assert len(df_tel) == 1
    assert df_tel.iloc[0]["session_id"] == "sess_alpha"
    assert df_tel.iloc[0]["platform"] == "GITHUB"


def test_export_telemetry_json_default_path_cleanup_and_excel_non_dict_fallback(tmp_path):
    repo = MasterLeadRepository(db_path=tmp_path / "lu9_default_path.db")
    exporter = MasterExporter(repo=repo)
    exporter.exports_dir = tmp_path / "exports"
    exporter.exports_dir.mkdir(parents=True, exist_ok=True)
    default_json = exporter.exports_dir / "discovery_telemetry.json"

    # Stale file at default exports_dir path should be deleted when no telemetry exists
    default_json.write_text('{"stale": true}', encoding="utf-8")
    assert exporter.export_telemetry_json() is None
    assert not default_json.exists()

    # Save telemetry with only non-dict entries in truncated_platforms
    repo.save_discovery_telemetry(
        "sess_nondict",
        {
            "pagination_truncated": True,
            "truncated_platforms": [None, "YOUTUBE", 42],
        },
    )

    # Default path export succeeds
    exported_default = exporter.export_telemetry_json()
    assert exported_default == default_json
    assert default_json.exists()
    assert json.loads(default_json.read_text(encoding="utf-8"))["session_id"] == "sess_nondict"

    # Requesting non-existent session removes default_json as stale
    assert exporter.export_telemetry_json(session_id="missing_sess") is None
    assert not default_json.exists()

    # Excel export falls back to single summary row instead of empty DataFrame
    excel_path = exporter.export_excel(output_path=tmp_path / "nondict.xlsx")
    df_tel = pd.read_excel(excel_path, sheet_name="Discovery Telemetry")
    assert len(df_tel) == 1
    assert df_tel.iloc[0]["session_id"] == "sess_nondict"
    assert bool(df_tel.iloc[0]["pagination_truncated"]) is True


def test_discovery_telemetry_missing_optional_fields(tmp_path):
    repo = MasterLeadRepository(db_path=tmp_path / "lu9_partial.db")

    # Minimal dict passed to save_discovery_telemetry defaults optional fields
    repo.save_discovery_telemetry("sess_minimal", {})
    loaded_minimal = repo.get_latest_discovery_telemetry()
    assert loaded_minimal == {
        "session_id": "sess_minimal",
        "pagination_truncated": False,
        "truncated_platforms": [],
    }

    # Direct checkpoint with missing optional fields (legacy/manual payload)
    repo.save_checkpoint(
        platform=repo.TELEMETRY_CHECKPOINT_PLATFORM,
        last_identifier="sess_legacy",
        processed_count=0,
        state_json=json.dumps({"session_id": "sess_legacy"}),
    )
    loaded_legacy = repo.get_latest_discovery_telemetry()
    assert loaded_legacy == {"session_id": "sess_legacy"}
    # Session filter falls back to latest checkpoint when session_id matches
    assert repo.get_latest_discovery_telemetry(session_id="sess_legacy") == {"session_id": "sess_legacy"}


def test_dashboard_html_truncation_banner_dom_and_non_object_filtering():
    dashboard_path = Path(__file__).resolve().parent.parent / "ui" / "dashboard.html"
    html = dashboard_path.read_text(encoding="utf-8")

    # Structural DOM check via BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    banner = soup.find(id="truncationBanner")
    assert banner is not None
    assert banner.name == "div"
    assert "display:none" in (banner.get("style") or "").replace(" ", "")

    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js not available for JS DOM rendering check")

    # Extract script tag containing loadDiscoveryTelemetry
    script_text = "\n".join(s.string or "" for s in soup.find_all("script") if "loadDiscoveryTelemetry" in (s.string or ""))
    assert "async function loadDiscoveryTelemetry()" in script_text

    harness = f"""
const vm = require('vm');

function makeEnv(fetchImpl) {{
    const banner = {{ style: {{ display: 'none' }}, textContent: '' }};
    const ctx = {{
        window: {{}},
        document: {{
            getElementById: (id) => (id === 'truncationBanner' ? banner : null),
        }},
        fetch: fetchImpl,
        console,
    }};
    vm.createContext(ctx);
    vm.runInContext({json.dumps(script_text)}, ctx);
    return {{ ctx, banner }};
}}

(async () => {{
    // 1. Truncated telemetry with non-object entries (null, string, number, array)
    const env1 = makeEnv(async () => ({{
        ok: true,
        json: async () => ({{
            pagination_truncated: true,
            truncated_platforms: [
                null,
                "YOUTUBE",
                123,
                ["arr"],
                {{ platform: "GITHUB", max_pages: 2, limit: 5, collected: 4 }}
            ]
        }})
    }}));
    await env1.ctx.loadDiscoveryTelemetry();

    // 2. Non-truncated telemetry hides banner
    const env2 = makeEnv(async () => ({{
        ok: true,
        json: async () => ({{ pagination_truncated: false, truncated_platforms: [] }})
    }}));
    env2.banner.style.display = 'block';
    await env2.ctx.loadDiscoveryTelemetry();

    // 3. HTTP 404 leaves banner hidden
    const env3 = makeEnv(async () => ({{ ok: false }}));
    await env3.ctx.loadDiscoveryTelemetry();

    console.log(JSON.stringify({{
        t1_display: env1.banner.style.display,
        t1_text: env1.banner.textContent,
        t2_display: env2.banner.style.display,
        t3_display: env3.banner.style.display,
    }}));
}})();
"""
    proc = subprocess.run(
        [node_bin, "-e", harness],
        capture_output=True,
        text=True,
        check=True,
        encoding="utf-8",
    )
    result = json.loads(proc.stdout.strip())
    assert result["t1_display"] == "block"
    assert "1 gekürzt" in result["t1_text"]
    assert "GITHUB max_pages=2 limit=5 collected=4" in result["t1_text"]
    assert result["t2_display"] == "none"
    assert result["t3_display"] == "none"
