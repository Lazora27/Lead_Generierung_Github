"""Tests for LU15 improvements:
1. ui/dashboard.html differentiated fallback error diagnostics (Timeout, status 0 / CORS, Serverfehler, Fallback-Datei fehlerhaft),
   sequential telemetry loading, safe lead.id serialization in filterData(), safe score coercion, and ARIA attributes
2. Playwright-based real browser integration test against cli.cmd_serve() (runs when playwright is installed)
"""

import json
import shutil
import subprocess
import threading
from http.server import HTTPServer
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

import cli


def test_dashboard_html_robust_fallback_diagnostics_and_xss_safe_ids():
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js not available for JS DOM rendering check")

    dashboard_path = Path(__file__).resolve().parent.parent / "ui" / "dashboard.html"
    html = dashboard_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")

    session_hint = soup.find("span", id="telemetrySessionHint")
    assert session_hint is not None
    assert session_hint.get("role") == "status"
    assert session_hint.get("aria-live") == "polite"
    assert session_hint.get("aria-atomic") == "true"

    data_hint = soup.find("div", id="dataSourceHint")
    assert data_hint is not None
    assert data_hint.get("role") == "status"
    assert data_hint.get("aria-live") == "polite"
    assert data_hint.get("aria-atomic") == "true"

    audit_modal = soup.find("div", id="auditModal")
    assert audit_modal is not None
    assert audit_modal.get("role") == "dialog"
    assert audit_modal.get("aria-modal") == "true"
    assert audit_modal.get("aria-labelledby") == "modalTitle"

    script_text = "\n".join(
        s.string or "" for s in soup.find_all("script") if "loadSampleData" in (s.string or "")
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
        classList: {{
            _set: new Set(),
            add(c) {{ this._set.add(c); }},
            remove(c) {{ this._set.delete(c); }},
            contains(c) {{ return this._set.has(c); }},
        }},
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
    dataSourceHint: makeElement('div', 'dataSourceHint'),
    truncationBanner: makeElement('div', 'truncationBanner'),
    searchInput: makeElement('input', 'searchInput'),
    tableBody: makeElement('tbody', 'tableBody'),
    modalTitle: makeElement('h3', 'modalTitle'),
    modalBody: makeElement('div', 'modalBody'),
    auditModal: makeElement('div', 'auditModal'),
    'stat-total': makeElement('div', 'stat-total'),
    'stat-green': makeElement('div', 'stat-green'),
    'stat-yellow': makeElement('div', 'stat-yellow'),
    'stat-red': makeElement('div', 'stat-red'),
    'stat-avg': makeElement('div', 'stat-avg'),
}};

const filterBtnAll = makeElement('button');
filterBtnAll.classList.add('active');
const refreshBtn = makeElement('button');
refreshBtn.classList.add('active');

let scenario = 'timeout_and_network';
const fetchLog = [];

const ctx = {{
    window: {{}},
    encodeURIComponent,
    document: {{
        createElement: (tag) => makeElement(tag),
        getElementById: (id) => elements[id] || null,
        querySelectorAll: (sel) => (sel === '.btn-filter[data-filter]' ? [filterBtnAll] : []),
    }},
    fetch: async (url) => {{
        fetchLog.push(url);
        if (url === '/api/telemetry/sessions') {{
            if (scenario === 'status_zero') {{
                return {{ ok: false, status: 0, json: async () => ({{}}) }};
            }}
            await new Promise(r => setTimeout(r, 15));
            return {{ ok: true, status: 200, json: async () => ({{ sessions: ['s-latest'] }}) }};
        }}
        if (url.startsWith('/api/telemetry')) {{
            return {{ ok: true, status: 200, json: async () => ({{ pagination_truncated: false, truncated_platforms: [] }}) }};
        }}
        if (url === '/api/leads') {{
            if (scenario === 'timeout_and_network') {{
                const err = new Error('The operation was aborted');
                err.name = 'AbortError';
                throw err;
            }}
            if (scenario === 'status_zero') {{
                return {{ ok: false, status: 0, json: async () => ({{}}) }};
            }}
            if (scenario === 'server_and_json') {{
                return {{ ok: false, status: 502, json: async () => ({{}}) }};
            }}
            if (scenario === 'not_found_and_format') {{
                return {{ ok: false, status: 404, json: async () => ({{}}) }};
            }}
            if (scenario === 'string_ids_and_bad_score') {{
                return {{
                    ok: true,
                    status: 200,
                    json: async () => ({{
                        leads: [
                            {{
                                id: 'yt-123',
                                creator_name: 'String ID Creator',
                                platform: 'YouTube',
                                business_email: 'c@example.com',
                                partnership_statement: 'Collab',
                                partnership_intent_score: '<script>alert(1)</script>',
                                legal_category: 'GREEN',
                            }},
                            {{
                                id: '1);alert(1);//',
                                creator_name: 'Injection Attempt',
                                platform: 'GitHub',
                                business_email: 'x@example.com',
                                partnership_statement: 'Test',
                                partnership_intent_score: null,
                                legal_category: 'RED',
                            }},
                        ],
                    }}),
                }};
            }}
        }}
        if (url === '../data/leads.json') {{
            if (scenario === 'timeout_and_network') {{
                throw new TypeError('Failed to fetch');
            }}
            if (scenario === 'status_zero') {{
                return {{ ok: false, status: 0, json: async () => ({{}}) }};
            }}
            if (scenario === 'server_and_json') {{
                return {{ ok: true, status: 200, json: async () => {{ throw new SyntaxError('bad json'); }} }};
            }}
            if (scenario === 'not_found_and_format') {{
                return {{ ok: true, status: 200, json: async () => ({{ not_leads: true }}) }};
            }}
        }}
        return {{ ok: false, status: 404, json: async () => ({{}}) }};
    }},
    console,
}};
vm.createContext(ctx);
vm.runInContext({json.dumps(script_text)}, ctx);

(async () => {{
    scenario = 'timeout_and_network';
    await ctx.loadSampleData();
    const timeoutHint = elements.dataSourceHint.textContent;
    const telemetryOrderOk =
        fetchLog.indexOf('/api/telemetry/sessions') !== -1 &&
        fetchLog.indexOf('/api/telemetry') !== -1 &&
        fetchLog.indexOf('/api/telemetry/sessions') < fetchLog.indexOf('/api/telemetry');

    scenario = 'status_zero';
    await ctx.loadSampleData();
    const statusZeroHint = elements.dataSourceHint.textContent;
    const statusZeroSessionHint = elements.telemetrySessionHint.textContent;

    scenario = 'server_and_json';
    await ctx.loadSampleData();
    const serverAndJsonHint = elements.dataSourceHint.textContent;

    scenario = 'not_found_and_format';
    await ctx.loadSampleData();
    const notFoundAndFormatHint = elements.dataSourceHint.textContent;

    scenario = 'string_ids_and_bad_score';
    await ctx.loadSampleData();
    const rowsHtml = elements.tableBody.children.map(r => r.innerHTML);
    ctx.setCategoryFilter('GREEN', filterBtnAll);
    const refreshStillActive = refreshBtn.classList.contains('active');

    ctx.showAuditModal('yt-123');
    const modalTitleForStringId = elements.modalTitle.innerText;

    console.log(JSON.stringify({{
        timeoutHint,
        telemetryOrderOk,
        statusZeroHint,
        statusZeroSessionHint,
        serverAndJsonHint,
        notFoundAndFormatHint,
        rowsHtml,
        refreshStillActive,
        modalTitleForStringId,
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

    assert "Timeout" in res["timeoutHint"]
    assert "Netzwerkfehler" in res["timeoutHint"]
    assert "Netzwerk-/Verbindungsproblem" in res["timeoutHint"]
    assert res["telemetryOrderOk"] is True

    assert "Netzwerk-/CORS-Blockade" in res["statusZeroHint"]
    assert "Netzwerk-/CORS-Blockade" in res["statusZeroSessionHint"]

    assert "HTTP 502" in res["serverAndJsonHint"]
    assert "JSON-Fehler" in res["serverAndJsonHint"]
    assert "Serverfehler beim Laden" in res["serverAndJsonHint"]

    assert "HTTP 404" in res["notFoundAndFormatHint"]
    assert "ungültiges Format" in res["notFoundAndFormatHint"]
    assert "Fallback-Datei fehlerhaft" in res["notFoundAndFormatHint"]

    assert len(res["rowsHtml"]) == 2
    assert "<script>" not in res["rowsHtml"][0]
    assert 'showAuditModal(&quot;yt-123&quot;)' in res["rowsHtml"][0]
    assert 'showAuditModal(&quot;1);alert(1);//&quot;)' in res["rowsHtml"][1]
    assert res["refreshStillActive"] is True
    assert "String ID Creator" in res["modalTitleForStringId"]


def test_cmd_serve_playwright_browser_integration(monkeypatch):
    """Real browser integration test against cli.cmd_serve() using Playwright."""
    sync_api = pytest.importorskip("playwright.sync_api")

    class FakeLead:
        def to_dict(self):
            return {
                "id": "pw-1",
                "creator_name": "Playwright Creator",
                "platform": "YOUTUBE",
                "business_email": "pw@example.com",
                "partnership_statement": "Email us for partnerships",
                "partnership_intent_score": 91,
                "legal_category": "GREEN",
            }

    class FakeLeadRepo:
        def list_leads(self, category=None, min_score=0, limit=1000):
            return [FakeLead()]

    class FakeTelemetryRepo:
        def list_discovery_telemetry_sessions(self):
            return ["session-pw-1"]

        def get_latest_discovery_telemetry(self, session_id=None):
            return {"pagination_truncated": False, "truncated_platforms": []}

    started_server = {}
    ready_event = threading.Event()

    def threaded_server_factory(addr, handler_cls):
        srv = HTTPServer(addr, handler_cls)
        started_server["server"] = srv
        ready_event.set()
        return srv

    monkeypatch.setattr(cli, "cmd_export", lambda: None)
    monkeypatch.setattr(cli, "MasterLeadRepository", FakeTelemetryRepo)
    monkeypatch.setattr(cli, "LeadRepository", FakeLeadRepo)
    monkeypatch.setattr(cli.console, "print", lambda *a, **kw: None)

    thread = threading.Thread(
        target=cli.cmd_serve,
        kwargs={"port": 0, "open_browser": False, "server_factory": threaded_server_factory},
        daemon=True,
    )
    thread.start()
    assert ready_event.wait(timeout=5)
    srv = started_server["server"]
    port = srv.server_address[1]
    base_url = f"http://127.0.0.1:{port}"

    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(f"{base_url}/dashboard.html", wait_until="networkidle")

            page.wait_for_selector("#tableBody tr")
            assert "Playwright Creator" in page.locator("#tableBody").inner_text()
            assert not page.locator("#dataSourceHint").is_visible()
            assert not page.locator("#telemetrySessionHint").is_visible()

            # Simulate both lead sources + telemetry sessions failing to verify real visibility & ARIA
            page.route("**/api/leads", lambda route: route.fulfill(status=500, body="{}"))
            page.route("**/data/leads.json", lambda route: route.abort("failed"))
            page.route("**/api/telemetry/sessions", lambda route: route.fulfill(status=404, body="{}"))

            page.evaluate("loadSampleData()")

            data_hint = page.locator("#dataSourceHint")
            session_hint = page.locator("#telemetrySessionHint")
            data_hint.wait_for(state="visible")
            session_hint.wait_for(state="visible")

            assert data_hint.get_attribute("role") == "status"
            assert data_hint.get_attribute("aria-live") == "polite"
            assert data_hint.get_attribute("aria-atomic") == "true"
            assert "HTTP 500" in data_hint.inner_text()

            assert session_hint.get_attribute("role") == "status"
            assert session_hint.get_attribute("aria-live") == "polite"
            assert session_hint.get_attribute("aria-atomic") == "true"
            assert "404" in session_hint.inner_text()

            browser.close()
    finally:
        srv.shutdown()
        thread.join(timeout=5)
