"""
Tests for LU11 improvements:
1. database/storage_master.py list_discovery_telemetry_sessions() ordering by MAX(updated_at) DESC, last_identifier ASC
2. cli.py create_dashboard_handler() local API endpoints /api/telemetry/sessions and /api/telemetry
3. ui/dashboard.html session dropdown + DOM behavior for telemetry sessions & non-plain-object guards
"""

import json
import shutil
import subprocess
import sys
import threading
from http.server import HTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cli
from database.storage_master import MasterLeadRepository


def test_list_discovery_telemetry_sessions_orders_by_max_updated_at_and_tiebreaker(tmp_path):
    repo = MasterLeadRepository(db_path=tmp_path / "lu11_order.db")

    # sess_b has an older row and a newest row -> MAX(updated_at) = 15:00:00
    repo.save_checkpoint(
        platform=f"{repo.TELEMETRY_CHECKPOINT_PLATFORM}:sess_b:old",
        last_identifier="sess_b",
        processed_count=1,
        state_json=json.dumps({"session_id": "sess_b"}),
    )
    repo.save_checkpoint(
        platform=f"{repo.TELEMETRY_CHECKPOINT_PLATFORM}:sess_b:new",
        last_identifier="sess_b",
        processed_count=2,
        state_json=json.dumps({"session_id": "sess_b"}),
    )
    # sess_a and sess_c share the exact same MAX(updated_at) = 12:00:00 -> tie-breaker last_identifier ASC
    repo.save_checkpoint(
        platform=f"{repo.TELEMETRY_CHECKPOINT_PLATFORM}:sess_c",
        last_identifier="sess_c",
        processed_count=1,
        state_json=json.dumps({"session_id": "sess_c"}),
    )
    repo.save_checkpoint(
        platform=f"{repo.TELEMETRY_CHECKPOINT_PLATFORM}:sess_a",
        last_identifier="sess_a",
        processed_count=1,
        state_json=json.dumps({"session_id": "sess_a"}),
    )

    with repo._get_connection() as conn:
        conn.execute(
            "UPDATE checkpoints SET updated_at = ? WHERE platform = ?",
            ("2026-11-26 09:00:00", f"{repo.TELEMETRY_CHECKPOINT_PLATFORM}:sess_b:old"),
        )
        conn.execute(
            "UPDATE checkpoints SET updated_at = ? WHERE platform = ?",
            ("2026-11-26 15:00:00", f"{repo.TELEMETRY_CHECKPOINT_PLATFORM}:sess_b:new"),
        )
        conn.execute(
            "UPDATE checkpoints SET updated_at = ? WHERE platform = ?",
            ("2026-11-26 12:00:00", f"{repo.TELEMETRY_CHECKPOINT_PLATFORM}:sess_c"),
        )
        conn.execute(
            "UPDATE checkpoints SET updated_at = ? WHERE platform = ?",
            ("2026-11-26 12:00:00", f"{repo.TELEMETRY_CHECKPOINT_PLATFORM}:sess_a"),
        )

    assert repo.list_discovery_telemetry_sessions() == ["sess_b", "sess_a", "sess_c"]


def test_dashboard_handler_telemetry_api_endpoints(tmp_path):
    repo = MasterLeadRepository(db_path=tmp_path / "lu11_api.db")
    repo.save_discovery_telemetry(
        "sess_1",
        {
            "pagination_truncated": True,
            "truncated_platforms": [{"platform": "GITHUB", "max_pages": 2, "limit": 10, "collected": 10}],
        },
    )
    repo.save_discovery_telemetry(
        "sess_2",
        {
            "pagination_truncated": False,
            "truncated_platforms": [],
        },
    )
    with repo._get_connection() as conn:
        conn.execute(
            "UPDATE checkpoints SET updated_at = ? WHERE platform = ?",
            ("2026-11-26 10:00:00", repo._telemetry_checkpoint_platform("sess_1")),
        )
        conn.execute(
            "UPDATE checkpoints SET updated_at = ? WHERE platform = ?",
            ("2026-11-26 11:00:00", repo._telemetry_checkpoint_platform("sess_2")),
        )

    ui_dir = Path(__file__).resolve().parent.parent / "ui"
    handler_cls = cli.create_dashboard_handler(ui_dir=ui_dir, repo=repo)
    server = HTTPServer(("127.0.0.1", 0), handler_cls)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        with urlopen(f"http://127.0.0.1:{port}/api/telemetry/sessions") as resp:
            assert resp.status == 200
            sessions_payload = json.loads(resp.read().decode("utf-8"))
            assert sessions_payload == {"sessions": ["sess_2", "sess_1"]}

        with urlopen(f"http://127.0.0.1:{port}/api/telemetry") as resp:
            assert resp.status == 200
            latest_payload = json.loads(resp.read().decode("utf-8"))
            assert latest_payload["session_id"] == "sess_2"
            assert latest_payload["pagination_truncated"] is False

        with urlopen(f"http://127.0.0.1:{port}/api/telemetry?session_id=sess_1") as resp:
            assert resp.status == 200
            sess1_payload = json.loads(resp.read().decode("utf-8"))
            assert sess1_payload["session_id"] == "sess_1"
            assert sess1_payload["pagination_truncated"] is True
            assert sess1_payload["truncated_platforms"][0]["platform"] == "GITHUB"

        with pytest.raises(HTTPError) as exc_info:
            urlopen(f"http://127.0.0.1:{port}/api/telemetry?session_id=missing_sess")
        assert exc_info.value.code == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_dashboard_html_session_dropdown_and_dom_behavior():
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js not available for JS DOM rendering check")

    dashboard_path = Path(__file__).resolve().parent.parent / "ui" / "dashboard.html"
    html = dashboard_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")

    select_el = soup.find("select", id="telemetrySessionSelect")
    assert select_el is not None
    assert select_el.get("onchange") == "onTelemetrySessionChange()"

    script_text = "\n".join(
        s.string or "" for s in soup.find_all("script") if "loadDiscoveryTelemetry" in (s.string or "")
    )

    harness = f"""
const vm = require('vm');

function makeElement(tagName, id = null) {{
    const el = {{
        tagName: tagName.toUpperCase(),
        id,
        children: [],
        style: {{ display: 'none' }},
        textContent: '',
        _innerHTML: '',
        _value: '',
        appendChild(child) {{
            this.children.push(child);
            return child;
        }},
        get innerHTML() {{ return this._innerHTML; }},
        set innerHTML(v) {{
            this._innerHTML = String(v);
            if (v === '') this.children = [];
        }},
        get value() {{ return this._value; }},
        set value(v) {{
            const str = String(v);
            if (this.tagName === 'SELECT') {{
                const hasOpt = this.children.some(c => c.value === str);
                this._value = hasOpt ? str : (this.children[0] ? this.children[0].value : '');
            }} else {{
                this._value = str;
            }}
        }},
    }};
    return el;
}}

const banner = makeElement('div', 'truncationBanner');
const select = makeElement('select', 'telemetrySessionSelect');
const defaultOpt = makeElement('option');
defaultOpt.value = '';
defaultOpt.textContent = 'Aktuellste Session';
select.appendChild(defaultOpt);

const fetchCalls = [];
const ctx = {{
    window: {{}},
    encodeURIComponent,
    document: {{
        createElement: (tag) => makeElement(tag),
        getElementById: (id) => {{
            if (id === 'truncationBanner') return banner;
            if (id === 'telemetrySessionSelect') return select;
            return null;
        }},
    }},
    fetch: async (url) => {{
        fetchCalls.push(url);
        if (url === '/api/telemetry/sessions') {{
            return {{
                ok: true,
                json: async () => ({{ sessions: ['sess_latest', 'sess_<xss>'] }}),
            }};
        }}
        if (url === '/api/telemetry?session_id=sess_%3Cxss%3E') {{
            return {{
                ok: true,
                json: async () => ({{
                    session_id: 'sess_<xss>',
                    pagination_truncated: true,
                    truncated_platforms: [
                        null,
                        "YOUTUBE",
                        123,
                        ["arr"],
                        new Date(),
                        /regex/,
                        {{ platform: "GITHUB", max_pages: 2, limit: 10, collected: 10 }},
                    ],
                }}),
            }};
        }}
        if (url === '/api/telemetry' || url === '/api/telemetry?session_id=sess_latest') {{
            return {{
                ok: true,
                json: async () => ({{
                    session_id: 'sess_latest',
                    pagination_truncated: false,
                    truncated_platforms: [],
                }}),
            }};
        }}
        return {{ ok: false, json: async () => ({{}}) }};
    }},
    console,
}};
vm.createContext(ctx);
vm.runInContext({json.dumps(script_text)}, ctx);

(async () => {{
    await ctx.loadTelemetrySessions();
    const optionValues = select.children.map(c => c.value);
    const optionTexts = select.children.map(c => c.textContent);

    select.value = 'sess_<xss>';
    await ctx.onTelemetrySessionChange();
    const afterSelectDisplay = banner.style.display;
    const afterSelectText = banner.textContent;

    select.value = 'sess_latest';
    await ctx.onTelemetrySessionChange();
    const afterClearDisplay = banner.style.display;
    const afterClearText = banner.textContent;

    console.log(JSON.stringify({{
        optionValues,
        optionTexts,
        afterSelectDisplay,
        afterSelectText,
        afterClearDisplay,
        afterClearText,
        fetchCalls,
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
    assert result["optionValues"] == ["", "sess_latest", "sess_<xss>"]
    assert result["optionTexts"] == ["Aktuellste Session", "sess_latest", "sess_<xss>"]
    assert result["afterSelectDisplay"] == "block"
    assert "1 gekürzt" in result["afterSelectText"]
    assert "GITHUB max_pages=2 limit=10 collected=10" in result["afterSelectText"]
    assert result["afterClearDisplay"] == "none"
    assert result["afterClearText"] == ""
    assert "/api/telemetry/sessions" in result["fetchCalls"]
    assert "/api/telemetry?session_id=sess_%3Cxss%3E" in result["fetchCalls"]
    assert "/api/telemetry?session_id=sess_latest" in result["fetchCalls"]
