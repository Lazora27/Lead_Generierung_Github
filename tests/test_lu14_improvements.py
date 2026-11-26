"""Tests for LU14 improvements:
1. cli._resolve_server_port() strict TCP port range check (1 <= candidate <= 65535)
2. Real HTTP integration test against cli.cmd_serve() / create_dashboard_handler()
3. ui/dashboard.html prioritized primary/secondary fallback hints, JSON-error distinction, ARIA status attributes, and XSS/URL escaping
"""

import json
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from http.server import HTTPServer
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

import cli


@pytest.mark.parametrize(
    "server_address,default_port,expected_port",
    [
        (("127.0.0.1", 1), 8088, 1),
        (("127.0.0.1", 65535), 8088, 65535),
        (("127.0.0.1", 65536), 8088, 8088),
        (("127.0.0.1", 99999), 8088, 8088),
        (("127.0.0.1", -1), 8088, 8088),
        (("127.0.0.1", 0), 8088, 8088),
    ],
)
def test_resolve_server_port_range_validation(server_address, default_port, expected_port):
    class StubServer:
        pass

    server = StubServer()
    server.server_address = server_address
    assert cli._resolve_server_port(server, default_port) == expected_port


def test_cmd_serve_real_http_integration(monkeypatch):
    class FakeLead:
        def to_dict(self):
            return {
                "id": 42,
                "creator_name": "HTTP Integration Creator",
                "platform": "YOUTUBE",
                "business_email": "collab@example.com",
                "partnership_statement": "Email us for partnerships",
                "partnership_intent_score": 88,
                "legal_category": "GREEN",
            }

    class FakeLeadRepo:
        def list_leads(self, category=None, min_score=0, limit=1000):
            return [FakeLead()]

    class FakeTelemetryRepo:
        def list_discovery_telemetry_sessions(self):
            return ["session-2026-11-26"]

        def get_latest_discovery_telemetry(self, session_id=None):
            if session_id == "missing":
                return None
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
        with urllib.request.urlopen(f"{base_url}/dashboard.html", timeout=5) as resp:
            assert resp.status == 200
            html_body = resp.read().decode("utf-8")
            assert "telemetrySessionHint" in html_body
            assert "dataSourceHint" in html_body

        with urllib.request.urlopen(f"{base_url}/api/leads", timeout=5) as resp:
            assert resp.status == 200
            assert resp.headers.get("Cache-Control") == "no-store"
            data = json.loads(resp.read().decode("utf-8"))
            assert data["count"] == 1
            assert data["leads"][0]["creator_name"] == "HTTP Integration Creator"

        with urllib.request.urlopen(f"{base_url}/api/telemetry/sessions", timeout=5) as resp:
            assert resp.status == 200
            sessions_data = json.loads(resp.read().decode("utf-8"))
            assert sessions_data == {"sessions": ["session-2026-11-26"]}

        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(f"{base_url}/api/telemetry?session_id=missing", timeout=5)
        assert exc_info.value.code == 404

        with pytest.raises(urllib.error.HTTPError) as exc_bad:
            urllib.request.urlopen(f"{base_url}/api/leads?category=INVALID", timeout=5)
        assert exc_bad.value.code == 400
    finally:
        srv.shutdown()
        thread.join(timeout=5)


def test_dashboard_html_prioritized_fallback_aria_and_escaping():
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

    data_hint = soup.find("div", id="dataSourceHint")
    assert data_hint is not None
    assert data_hint.get("role") == "status"
    assert data_hint.get("aria-live") == "polite"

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

const ctx = {{
    window: {{}},
    encodeURIComponent,
    document: {{
        createElement: (tag) => makeElement(tag),
        getElementById: (id) => elements[id] || null,
        querySelectorAll: () => [],
    }},
    fetch: async (url) => {{
        if (url === '/api/leads') {{
            return {{ ok: true, status: 200, json: async () => {{ throw new SyntaxError('bad json'); }} }};
        }}
        if (url === '../data/leads.json') {{
            return {{ ok: false, status: 404, json: async () => ({{}}) }};
        }}
        if (url === '/api/telemetry/sessions') {{
            return {{ ok: true, status: 200, json: async () => ({{ sessions: [] }}) }};
        }}
        return {{ ok: false, status: 404, json: async () => ({{}}) }};
    }},
    console,
}};
vm.createContext(ctx);
vm.runInContext({json.dumps(script_text)}, ctx);

(async () => {{
    await ctx.loadSampleData();
    const fallbackHint = elements.dataSourceHint.textContent;
    const sessionHintDisplay = elements.telemetrySessionHint.style.display;
    const sessionHintText = elements.telemetrySessionHint.textContent;

    const escapedNum = ctx.escapeHtml(0);
    const escapedQuote = ctx.escapeHtml("a'b");
    const safeUrlJs = ctx.safeHttpUrl("javascript:alert(1)");
    const safeUrlHttps = ctx.safeHttpUrl("https://example.com");

    console.log(JSON.stringify({{
        fallbackHint,
        sessionHintDisplay,
        sessionHintText,
        escapedNum,
        escapedQuote,
        safeUrlJs,
        safeUrlHttps,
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
    assert "1. Primärquelle /api/leads: JSON-Fehler" in res["fallbackHint"]
    assert "2. Sekundärquelle ../data/leads.json: HTTP 404" in res["fallbackHint"]
    assert res["sessionHintDisplay"] == "inline"
    assert "Keine Discovery-Sessions" in res["sessionHintText"]
    assert res["escapedNum"] == "0"
    assert res["escapedQuote"] == "a&#39;b"
    assert res["safeUrlJs"] == "#"
    assert res["safeUrlHttps"] == "https://example.com"
