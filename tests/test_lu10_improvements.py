"""
Tests for LU10 improvements:
1. cli.py export-master --session-id flag and cmd_export_master(session_id=...)
2. database/storage_master.py list_discovery_telemetry_sessions() deduplicates session_ids and escapes LIKE wildcards
3. exports/master_exporter.py export_excel(..., session_id=...) with truncated_platforms=None and non-list values
4. ui/dashboard.html loadDiscoveryTelemetry rejects non-plain objects (Date, RegExp, Array, etc.)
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

import cli
from database.storage_master import MasterLeadRepository
from exports.master_exporter import MasterExporter


def test_cli_export_master_passes_session_id(tmp_path, monkeypatch):
    repo = MasterLeadRepository(db_path=tmp_path / "lu10_cli.db")
    repo.save_discovery_telemetry(
        "sess_one",
        {
            "pagination_truncated": True,
            "truncated_platforms": [{"platform": "GITHUB", "max_pages": 2, "limit": 10, "collected": 10}],
        },
    )
    repo.save_discovery_telemetry(
        "sess_two",
        {
            "pagination_truncated": False,
            "truncated_platforms": [],
        },
    )

    class TempMasterExporter(MasterExporter):
        def __init__(self):
            super().__init__(repo=repo)
            self.exports_dir = tmp_path / "exports"
            self.exports_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(cli, "MasterExporter", TempMasterExporter)
    monkeypatch.setattr(sys, "argv", ["cli.py", "export-master", "--session-id", "sess_one"])

    cli.main()

    telemetry_json = tmp_path / "exports" / "discovery_telemetry.json"
    excel_file = tmp_path / "exports" / "omni_creators_master.xlsx"
    assert telemetry_json.exists()
    assert excel_file.exists()

    exported_tel = json.loads(telemetry_json.read_text(encoding="utf-8"))
    assert exported_tel["session_id"] == "sess_one"
    assert exported_tel["pagination_truncated"] is True

    df_tel = pd.read_excel(excel_file, sheet_name="Discovery Telemetry")
    assert len(df_tel) == 1
    assert df_tel.iloc[0]["session_id"] == "sess_one"
    assert df_tel.iloc[0]["platform"] == "GITHUB"


def test_list_discovery_telemetry_sessions_deduplicates_and_escapes(tmp_path):
    repo = MasterLeadRepository(db_path=tmp_path / "lu10_sessions.db")

    repo.save_checkpoint(
        platform=f"{repo.TELEMETRY_CHECKPOINT_PLATFORM}:sess_dup",
        last_identifier="sess_dup",
        processed_count=1,
        state_json=json.dumps({"session_id": "sess_dup"}),
    )
    repo.save_checkpoint(
        platform=f"{repo.TELEMETRY_CHECKPOINT_PLATFORM}:sess_dup:extra",
        last_identifier="sess_dup",
        processed_count=2,
        state_json=json.dumps({"session_id": "sess_dup"}),
    )
    repo.save_checkpoint(
        platform=f"{repo.TELEMETRY_CHECKPOINT_PLATFORM}:sess_other",
        last_identifier="sess_other",
        processed_count=0,
        state_json=json.dumps({"session_id": "sess_other"}),
    )
    # Wildcard '_' in 'discovery_telemetry:' must not match 'discoveryXtelemetry:'
    repo.save_checkpoint(
        platform="discoveryXtelemetry:sess_fake",
        last_identifier="sess_fake",
        processed_count=0,
        state_json=json.dumps({"session_id": "sess_fake"}),
    )

    with repo._get_connection() as conn:
        conn.execute(
            "UPDATE checkpoints SET updated_at = ? WHERE platform = ?",
            ("2026-11-26 10:00:00", f"{repo.TELEMETRY_CHECKPOINT_PLATFORM}:sess_dup"),
        )
        conn.execute(
            "UPDATE checkpoints SET updated_at = ? WHERE platform = ?",
            ("2026-11-26 12:00:00", f"{repo.TELEMETRY_CHECKPOINT_PLATFORM}:sess_dup:extra"),
        )
        conn.execute(
            "UPDATE checkpoints SET updated_at = ? WHERE platform = ?",
            ("2026-11-26 11:00:00", f"{repo.TELEMETRY_CHECKPOINT_PLATFORM}:sess_other"),
        )

    sessions = repo.list_discovery_telemetry_sessions()
    assert sessions.count("sess_dup") == 1
    assert set(sessions) == {"sess_dup", "sess_other"}
    assert sessions == ["sess_dup", "sess_other"]
    assert "sess_fake" not in sessions


@pytest.mark.parametrize("bad_truncated", [None, "YOUTUBE", 123, {"platform": "GITHUB"}])
def test_export_excel_session_id_handles_none_and_non_list_truncated_platforms(tmp_path, bad_truncated):
    repo = MasterLeadRepository(db_path=tmp_path / "lu10_excel_bad_trunc.db")
    exporter = MasterExporter(repo=repo)
    exporter.exports_dir = tmp_path / "exports"

    # Bypass save_discovery_telemetry normalization to store None / non-list directly
    repo.save_checkpoint(
        platform=repo._telemetry_checkpoint_platform("sess_edge"),
        last_identifier="sess_edge",
        processed_count=0,
        state_json=json.dumps(
            {
                "session_id": "sess_edge",
                "pagination_truncated": True,
                "truncated_platforms": bad_truncated,
            }
        ),
    )

    excel_path = exporter.export_excel(
        output_path=tmp_path / "edge.xlsx", session_id="sess_edge"
    )
    df_tel = pd.read_excel(excel_path, sheet_name="Discovery Telemetry")
    assert len(df_tel) == 1
    assert df_tel.iloc[0]["session_id"] == "sess_edge"
    assert bool(df_tel.iloc[0]["pagination_truncated"]) is True
    assert pd.isna(df_tel.iloc[0]["platform"])


def test_dashboard_html_rejects_non_plain_objects():
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js not available for JS DOM rendering check")

    dashboard_path = Path(__file__).resolve().parent.parent / "ui" / "dashboard.html"
    html = dashboard_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")
    script_text = "\n".join(
        s.string or "" for s in soup.find_all("script") if "loadDiscoveryTelemetry" in (s.string or "")
    )
    assert "Object.prototype.toString.call(e) === '[object Object]'" in script_text

    harness = f"""
const vm = require('vm');

const banner = {{ style: {{ display: 'none' }}, textContent: '' }};
const ctx = {{
    window: {{}},
    document: {{
        getElementById: (id) => (id === 'truncationBanner' ? banner : null),
    }},
    fetch: async () => ({{
        ok: true,
        json: async () => ({{
            pagination_truncated: true,
            truncated_platforms: [
                null,
                "YOUTUBE",
                123,
                ["arr"],
                new Date(),
                /regex/,
                {{ platform: "BLUESKY", max_pages: 3, limit: 20, collected: 15 }}
            ]
        }})
    }}),
    console,
}};
vm.createContext(ctx);
vm.runInContext({json.dumps(script_text)}, ctx);

(async () => {{
    await ctx.loadDiscoveryTelemetry();
    console.log(JSON.stringify({{
        display: banner.style.display,
        text: banner.textContent,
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
    assert result["display"] == "block"
    assert "1 gekürzt" in result["text"]
    assert "BLUESKY max_pages=3 limit=20 collected=15" in result["text"]
