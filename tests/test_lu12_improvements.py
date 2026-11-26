"""
Tests for LU12 improvements:
1. cli.py create_dashboard_handler() /api/leads endpoint (SQLite-backed, filtering & validation)
2. cli.py cmd_serve() integration with HTTPServer serving dashboard.html, /api/leads, and /api/telemetry/*
3. ui/dashboard.html loadTelemetrySessions() non-blocking UI hint on error, loadSampleData() /api/leads + fallback, and null-safe filterData()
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
from core.models import (
    Lead,
    LegalCategory,
    LegalReviewStatus,
    PartnershipType,
    Platform,
)
from database.storage import LeadRepository
from database.storage_master import MasterLeadRepository


def _make_lead(
    name: str,
    email: str,
    score: int,
    category: LegalCategory,
    review_status: LegalReviewStatus,
) -> Lead:
    return Lead(
        creator_name=name,
        platform=Platform.YOUTUBE,
        channel_or_profile_url=f"https://youtube.com/@{name.lower().replace(' ', '')}",
        business_email=email,
        partnership_statement="Please email partnership proposals.",
        source_url=f"https://youtube.com/@{name.lower().replace(' ', '')}/about",
        proof_snippet="...Please email partnership proposals...",
        discovery_date="2026-11-26",
        partnership_type=PartnershipType.CONTENT,
        partnership_intent_score=score,
        legal_category=category,
        legal_review_status=review_status,
    )


def test_dashboard_handler_api_leads_endpoint(tmp_path):
    telemetry_repo = MasterLeadRepository(db_path=tmp_path / "lu12_master.db")
    lead_repo = LeadRepository(db_path=tmp_path / "lu12_leads.db")

    lead_repo.save_lead(
        _make_lead(
            "Alpha Trader",
            "partnerships@alpha.example",
            85,
            LegalCategory.GREEN,
            LegalReviewStatus.APPROVED,
        )
    )
    lead_repo.save_lead(
        _make_lead(
            "Beta Charts",
            "info@beta.example",
            50,
            LegalCategory.YELLOW,
            LegalReviewStatus.PENDING,
        )
    )
    lead_repo.save_lead(
        _make_lead(
            "Gamma Dev",
            "jobs@gamma.example",
            15,
            LegalCategory.RED,
            LegalReviewStatus.REJECTED,
        )
    )

    ui_dir = Path(__file__).resolve().parent.parent / "ui"
    handler_cls = cli.create_dashboard_handler(ui_dir=ui_dir, repo=telemetry_repo, lead_repo=lead_repo)
    server = HTTPServer(("127.0.0.1", 0), handler_cls)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        with urlopen(f"http://127.0.0.1:{port}/api/leads") as resp:
            assert resp.status == 200
            payload = json.loads(resp.read().decode("utf-8"))
            assert payload["count"] == 3
            assert [item["creator_name"] for item in payload["leads"]] == [
                "Alpha Trader",
                "Beta Charts",
                "Gamma Dev",
            ]

        with urlopen(f"http://127.0.0.1:{port}/api/leads?category=green&min_score=70&limit=1") as resp:
            assert resp.status == 200
            filtered = json.loads(resp.read().decode("utf-8"))
            assert filtered["count"] == 1
            assert filtered["leads"][0]["creator_name"] == "Alpha Trader"

        for bad_query in ["category=INVALID", "min_score=abc", "min_score=150", "limit=0", "limit=xyz"]:
            with pytest.raises(HTTPError) as exc_info:
                urlopen(f"http://127.0.0.1:{port}/api/leads?{bad_query}")
            assert exc_info.value.code == 400
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_cmd_serve_integration_serves_ui_and_apis(tmp_path, monkeypatch):
    master_db = tmp_path / "serve_master.db"
    leads_db = tmp_path / "serve_leads.db"

    master_repo = MasterLeadRepository(db_path=master_db)
    master_repo.save_discovery_telemetry(
        "serve_sess_1",
        {"pagination_truncated": True, "truncated_platforms": [{"platform": "BLUESKY", "max_pages": 1, "limit": 5, "collected": 5}]},
    )

    lead_repo = LeadRepository(db_path=leads_db)
    lead_repo.save_lead(
        _make_lead(
            "Serve Creator",
            "collab@servecreator.example",
            92,
            LegalCategory.GREEN,
            LegalReviewStatus.APPROVED,
        )
    )

    monkeypatch.setattr(cli, "cmd_export", lambda: None)
    monkeypatch.setattr(cli, "MasterLeadRepository", lambda: MasterLeadRepository(db_path=master_db))
    monkeypatch.setattr(cli, "LeadRepository", lambda: LeadRepository(db_path=leads_db))

    created_servers = []
    ready_event = threading.Event()

    def fake_server_factory(addr, handler_cls):
        srv = HTTPServer(addr, handler_cls)
        created_servers.append(srv)
        ready_event.set()
        return srv

    thread = threading.Thread(
        target=cli.cmd_serve,
        kwargs={"port": 0, "open_browser": False, "server_factory": fake_server_factory},
        daemon=True,
    )
    thread.start()
    assert ready_event.wait(timeout=3)
    srv = created_servers[0]
    port = srv.server_address[1]

    try:
        with urlopen(f"http://127.0.0.1:{port}/dashboard.html") as resp:
            assert resp.status == 200
            html = resp.read().decode("utf-8")
            assert "telemetrySessionHint" in html

        with urlopen(f"http://127.0.0.1:{port}/api/leads") as resp:
            assert resp.status == 200
            leads_payload = json.loads(resp.read().decode("utf-8"))
            assert leads_payload["count"] == 1
            assert leads_payload["leads"][0]["creator_name"] == "Serve Creator"

        with urlopen(f"http://127.0.0.1:{port}/api/telemetry/sessions") as resp:
            assert resp.status == 200
            assert json.loads(resp.read().decode("utf-8")) == {"sessions": ["serve_sess_1"]}

        with urlopen(f"http://127.0.0.1:{port}/api/telemetry?session_id=serve_sess_1") as resp:
            assert resp.status == 200
            t_payload = json.loads(resp.read().decode("utf-8"))
            assert t_payload["pagination_truncated"] is True
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=2)


def test_dashboard_html_session_hint_api_leads_and_null_safe_filter():
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js not available for JS DOM rendering check")

    dashboard_path = Path(__file__).resolve().parent.parent / "ui" / "dashboard.html"
    html = dashboard_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")

    hint_el = soup.find("span", id="telemetrySessionHint")
    assert hint_el is not None
    assert hint_el.get("role") == "status"

    script_text = "\n".join(
        s.string or "" for s in soup.find_all("script") if "loadTelemetrySessions" in (s.string or "")
    )

    harness = f"""
const vm = require('vm');

function makeElement(tagName, id = null) {{
    return {{
        tagName: tagName.toUpperCase(),
        id,
        children: [],
        style: {{ display: 'none' }},
        textContent: '',
        innerText: '',
        _innerHTML: '',
        _value: '',
        classList: {{ add() {{}}, remove() {{}} }},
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
}}

const elements = {{
    telemetrySessionSelect: makeElement('select', 'telemetrySessionSelect'),
    telemetrySessionHint: makeElement('span', 'telemetrySessionHint'),
    truncationBanner: makeElement('div', 'truncationBanner'),
    searchInput: makeElement('input', 'searchInput'),
    tableBody: makeElement('tbody', 'tableBody'),
    'stat-total': makeElement('div', 'stat-total'),
    'stat-green': makeElement('div', 'stat-green'),
    'stat-yellow': makeElement('div', 'stat-yellow'),
    'stat-red': makeElement('div', 'stat-red'),
    'stat-avg': makeElement('div', 'stat-avg'),
}};

let failSessions = true;
let failApiLeads = false;
const fetchCalls = [];

const ctx = {{
    window: {{}},
    encodeURIComponent,
    document: {{
        createElement: (tag) => makeElement(tag),
        getElementById: (id) => elements[id] || null,
        querySelectorAll: () => [],
    }},
    fetch: async (url) => {{
        fetchCalls.push(url);
        if (url === '/api/telemetry/sessions') {{
            if (failSessions) {{
                throw new Error('network down');
            }}
            return {{ ok: true, json: async () => ({{ sessions: ['s1'] }}) }};
        }}
        if (url === '/api/leads') {{
            if (failApiLeads) {{
                return {{ ok: false, json: async () => ({{}}) }};
            }}
            return {{
                ok: true,
                json: async () => ({{
                    leads: [
                        {{
                            id: 1,
                            creator_name: 'API Lead',
                            platform: 'YOUTUBE',
                            business_email: null,
                            partnership_statement: null,
                            partnership_intent_score: 80,
                            legal_category: 'GREEN',
                        }},
                    ],
                    count: 1,
                }}),
            }};
        }}
        if (url === '../data/leads.json') {{
            return {{
                ok: true,
                json: async () => ([
                    {{
                        id: 2,
                        creator_name: 'Fallback Lead',
                        platform: 'GITHUB',
                        business_email: 'fb@example.com',
                        partnership_statement: 'Collab',
                        partnership_intent_score: 60,
                        legal_category: 'YELLOW',
                    }},
                ]),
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
    const hintDisplayOnError = elements.telemetrySessionHint.style.display;
    const hintTextOnError = elements.telemetrySessionHint.textContent;

    failSessions = false;
    await ctx.loadSampleData();
    const hintDisplayOnSuccess = elements.telemetrySessionHint.style.display;
    const hintTextOnSuccess = elements.telemetrySessionHint.textContent;
    const totalAfterApi = elements['stat-total'].innerText;

    // Filter with non-empty search term on lead having null email & statement
    elements.searchInput.value = 'api';
    ctx.filterData();
    const filteredRowCount = elements.tableBody.children.length;

    // Fallback to ../data/leads.json when /api/leads fails
    failApiLeads = true;
    elements.searchInput.value = '';
    await ctx.loadSampleData();
    const totalAfterFallback = elements['stat-total'].innerText;

    console.log(JSON.stringify({{
        hintDisplayOnError,
        hintTextOnError,
        hintDisplayOnSuccess,
        hintTextOnSuccess,
        totalAfterApi,
        filteredRowCount,
        totalAfterFallback,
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
    res = json.loads(proc.stdout.strip())
    assert res["hintDisplayOnError"] == "inline"
    assert "Offline-Modus" in res["hintTextOnError"]
    assert res["hintDisplayOnSuccess"] == "none"
    assert res["hintTextOnSuccess"] == ""
    assert res["totalAfterApi"] == 1
    assert res["filteredRowCount"] == 1
    assert res["totalAfterFallback"] == 1
    assert "/api/leads" in res["fetchCalls"]
    assert "../data/leads.json" in res["fetchCalls"]
