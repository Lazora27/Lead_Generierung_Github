"""Tests for LU16 improvements:
1. #auditModal Escape key closing and focus management on open/close
2. showAuditModal() & filterData() handling for lead.id = null, undefined, 0, and numeric IDs
3. loadSampleData() sequential telemetry loading order regression test with slow first request
4. Playwright browser integration test for modal Escape/focus and /api/leads status 0 -> ../data/leads.json fallback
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


def _extract_dashboard_script_and_soup():
    dashboard_path = Path(__file__).resolve().parent.parent / "ui" / "dashboard.html"
    html = dashboard_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")
    script_text = "\n".join(
        s.string or "" for s in soup.find_all("script") if "loadSampleData" in (s.string or "")
    )
    return soup, script_text


def test_dashboard_modal_escape_and_focus_management():
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js not available for JS DOM check")

    soup, script_text = _extract_dashboard_script_and_soup()
    audit_modal = soup.find("div", id="auditModal")
    assert audit_modal is not None
    assert audit_modal.get("role") == "dialog"
    assert audit_modal.get("aria-modal") == "true"
    assert audit_modal.get("tabindex") == "-1"
    close_btn = audit_modal.find("button", class_="modal-close")
    assert close_btn is not None
    assert close_btn.get("aria-label")

    harness = f"""
const vm = require('vm');

function makeElement(tagName, id = null) {{
    const el = {{
        tagName: tagName.toUpperCase(),
        id,
        children: [],
        style: {{ display: 'none' }},
        textContent: '',
        innerText: '',
        _innerHTML: '',
        _value: '',
        focusCalls: 0,
        classList: {{
            _set: new Set(),
            add(c) {{ this._set.add(c); }},
            remove(c) {{ this._set.delete(c); }},
            contains(c) {{ return this._set.has(c); }},
        }},
        appendChild(child) {{ this.children.push(child); return child; }},
        querySelector() {{ return null; }},
        focus() {{
            this.focusCalls += 1;
            doc.activeElement = this;
        }},
        get innerHTML() {{ return this._innerHTML; }},
        set innerHTML(v) {{ this._innerHTML = String(v); if (v === '') this.children = []; }},
        get value() {{ return this._value; }},
        set value(v) {{ this._value = String(v); }},
    }};
    return el;
}}

const triggerBtn = makeElement('button', 'triggerBtn');
const closeBtn = makeElement('button', 'modalCloseBtn');
const auditModal = makeElement('div', 'auditModal');
auditModal.querySelector = (sel) => (sel === '.modal-close' ? closeBtn : null);

const elements = {{
    auditModal,
    modalTitle: makeElement('h3', 'modalTitle'),
    modalBody: makeElement('div', 'modalBody'),
    searchInput: makeElement('input', 'searchInput'),
    tableBody: makeElement('tbody', 'tableBody'),
    'stat-total': makeElement('div', 'stat-total'),
    'stat-green': makeElement('div', 'stat-green'),
    'stat-yellow': makeElement('div', 'stat-yellow'),
    'stat-red': makeElement('div', 'stat-red'),
    'stat-avg': makeElement('div', 'stat-avg'),
}};

const listeners = {{}};
const doc = {{
    activeElement: triggerBtn,
    createElement: (tag) => makeElement(tag),
    getElementById: (id) => elements[id] || null,
    querySelectorAll: () => [],
    addEventListener: (ev, fn) => {{ listeners[ev] = listeners[ev] || []; listeners[ev].push(fn); }},
}};

const ctx = {{
    window: {{}},
    encodeURIComponent,
    document: doc,
    fetch: async (url) => {{
        if (url === '/api/leads') {{
            return {{
                ok: true,
                status: 200,
                json: async () => ({{
                    leads: [
                        {{
                            id: 'lead-focus-1',
                            creator_name: 'Focus Creator',
                            platform: 'YouTube',
                            business_email: 'focus@example.com',
                            partnership_statement: 'Collab',
                            partnership_intent_score: 80,
                            legal_category: 'GREEN',
                        }},
                    ],
                }}),
            }};
        }}
        return {{ ok: false, status: 404, json: async () => ({{}}) }};
    }},
    console,
}};
vm.createContext(ctx);
vm.runInContext({json.dumps(script_text)}, ctx);

(async () => {{
    await ctx.loadSampleData();

    // Escape when closed should not change focus
    (listeners.keydown || []).forEach(fn => fn({{ key: 'Escape' }}));
    const focusCountBeforeOpen = triggerBtn.focusCalls;

    ctx.showAuditModal('lead-focus-1');
    const activeAfterOpen = auditModal.classList.contains('active');
    const focusedOnOpen = doc.activeElement === closeBtn;

    (listeners.keydown || []).forEach(fn => fn({{ key: 'Escape' }}));
    const activeAfterEscape = auditModal.classList.contains('active');
    const focusedAfterEscape = doc.activeElement === triggerBtn;
    const triggerRestoredCalls = triggerBtn.focusCalls;

    console.log(JSON.stringify({{
        focusCountBeforeOpen,
        activeAfterOpen,
        focusedOnOpen,
        activeAfterEscape,
        focusedAfterEscape,
        triggerRestoredCalls,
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
    assert res["focusCountBeforeOpen"] == 0
    assert res["activeAfterOpen"] is True
    assert res["focusedOnOpen"] is True
    assert res["activeAfterEscape"] is False
    assert res["focusedAfterEscape"] is True
    assert res["triggerRestoredCalls"] == 1


def test_dashboard_show_audit_modal_null_and_numeric_ids():
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js not available for JS DOM check")

    _, script_text = _extract_dashboard_script_and_soup()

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
        appendChild(child) {{ this.children.push(child); return child; }},
        get innerHTML() {{ return this._innerHTML; }},
        set innerHTML(v) {{ this._innerHTML = String(v); if (v === '') this.children = []; }},
        get value() {{ return this._value; }},
        set value(v) {{ this._value = String(v); }},
    }};
}}

const elements = {{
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

let phase = 1;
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
            if (phase === 1) {{
                return {{
                    ok: true,
                    status: 200,
                    json: async () => ({{
                        leads: [
                            {{ id: 0, creator_name: 'Zero ID', platform: 'YouTube', partnership_intent_score: 70, legal_category: 'GREEN' }},
                            {{ id: 42, creator_name: 'Numeric 42', platform: 'GitHub', partnership_intent_score: 75, legal_category: 'GREEN' }},
                            {{ id: null, creator_name: 'Null ID', platform: 'Bluesky', partnership_intent_score: 50, legal_category: 'YELLOW' }},
                            {{ creator_name: 'Undefined ID', platform: 'Web', partnership_intent_score: 40, legal_category: 'YELLOW' }},
                        ],
                    }}),
                }};
            }}
            return {{
                ok: true,
                status: 200,
                json: async () => ({{
                    leads: [
                        {{ creator_name: 'Only Undefined ID', platform: 'Web', partnership_intent_score: 40, legal_category: 'YELLOW' }},
                    ],
                }}),
            }};
        }}
        return {{ ok: false, status: 404, json: async () => ({{}}) }};
    }},
    console,
}};
vm.createContext(ctx);
vm.runInContext({json.dumps(script_text)}, ctx);

(async () => {{
    await ctx.loadSampleData();
    const rowsHtml = elements.tableBody.children.map(r => r.innerHTML);

    ctx.showAuditModal(0);
    const titleZero = elements.modalTitle.innerText;

    ctx.showAuditModal(42);
    const title42 = elements.modalTitle.innerText;

    ctx.showAuditModal(null);
    const titleNull = elements.modalTitle.innerText;

    // Also test undefined-only lead when showAuditModal(null) is invoked
    phase = 2;
    await ctx.loadSampleData();
    ctx.showAuditModal(null);
    const titleUndefined = elements.modalTitle.innerText;

    console.log(JSON.stringify({{
        rowsHtml,
        titleZero,
        title42,
        titleNull,
        titleUndefined,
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
    assert "showAuditModal(0)" in res["rowsHtml"][0]
    assert "showAuditModal(42)" in res["rowsHtml"][1]
    assert "showAuditModal(null)" in res["rowsHtml"][2]
    assert "showAuditModal(null)" in res["rowsHtml"][3]
    assert "Zero ID" in res["titleZero"]
    assert "Numeric 42" in res["title42"]
    assert "Null ID" in res["titleNull"]
    assert "Only Undefined ID" in res["titleUndefined"]


def test_load_sample_data_sequential_telemetry_order_under_slow_first_request():
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js not available for JS DOM check")

    _, script_text = _extract_dashboard_script_and_soup()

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
        appendChild(child) {{ this.children.push(child); return child; }},
        get innerHTML() {{ return this._innerHTML; }},
        set innerHTML(v) {{ this._innerHTML = String(v); if (v === '') this.children = []; }},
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
    'stat-total': makeElement('div', 'stat-total'),
    'stat-green': makeElement('div', 'stat-green'),
    'stat-yellow': makeElement('div', 'stat-yellow'),
    'stat-red': makeElement('div', 'stat-red'),
    'stat-avg': makeElement('div', 'stat-avg'),
}};

const events = [];
const ctx = {{
    window: {{}},
    encodeURIComponent,
    document: {{
        createElement: (tag) => makeElement(tag),
        getElementById: (id) => elements[id] || null,
        querySelectorAll: () => [],
    }},
    fetch: async (url) => {{
        events.push('start:' + url);
        if (url === '/api/telemetry/sessions') {{
            await new Promise(r => setTimeout(r, 45));
            events.push('end:' + url);
            return {{ ok: true, status: 200, json: async () => ({{ sessions: ['slow-sess-1'] }}) }};
        }}
        if (url.startsWith('/api/telemetry')) {{
            events.push('end:' + url);
            return {{ ok: true, status: 200, json: async () => ({{ pagination_truncated: false, truncated_platforms: [] }}) }};
        }}
        if (url === '/api/leads') {{
            events.push('end:' + url);
            return {{ ok: true, status: 200, json: async () => ({{ leads: [] }}) }};
        }}
        events.push('end:' + url);
        return {{ ok: false, status: 404, json: async () => ({{}}) }};
    }},
    console,
}};
vm.createContext(ctx);
vm.runInContext({json.dumps(script_text)}, ctx);

(async () => {{
    await ctx.loadSampleData();
    console.log(JSON.stringify({{ events }}));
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
    assert res["events"] == [
        "start:/api/telemetry/sessions",
        "end:/api/telemetry/sessions",
        "start:/api/telemetry",
        "end:/api/telemetry",
        "start:/api/leads",
        "end:/api/leads",
    ]


def test_cmd_serve_playwright_browser_modal_focus_escape_and_status_zero_fallback(monkeypatch):
    """Browser integration test for modal Escape/focus management and status-0 /api/leads fallback."""
    sync_api = pytest.importorskip("playwright.sync_api")

    class FakeLead:
        def to_dict(self):
            return {
                "id": 101,
                "creator_name": "Browser Focus Creator",
                "platform": "YOUTUBE",
                "business_email": "focus@example.com",
                "partnership_statement": "Email us for partnerships",
                "partnership_intent_score": 88,
                "legal_category": "GREEN",
            }

    class FakeLeadRepo:
        def list_leads(self, category=None, min_score=0, limit=1000):
            return [FakeLead()]

    class FakeTelemetryRepo:
        def list_discovery_telemetry_sessions(self):
            return ["session-lu16"]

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

            # 1. Modal focus & Escape key test
            trigger_btn = page.locator("#tableBody button.btn-action").first
            trigger_btn.wait_for(state="visible")
            trigger_btn.focus()
            trigger_btn.click()

            modal = page.locator("#auditModal")
            modal.wait_for(state="visible")
            assert "active" in (modal.get_attribute("class") or "")
            assert page.evaluate("document.activeElement?.classList.contains('modal-close')") is True

            page.keyboard.press("Escape")
            modal.wait_for(state="hidden")
            assert "active" not in (modal.get_attribute("class") or "")
            assert page.evaluate("document.activeElement?.classList.contains('btn-action')") is True

            # 2. Primary /api/leads fails with status 0, secondary ../data/leads.json succeeds
            page.route(
                "**/data/leads.json",
                lambda route: route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({
                        "leads": [
                            {
                                "id": 202,
                                "creator_name": "Fallback JSON Creator",
                                "platform": "GITHUB",
                                "business_email": "fb@example.com",
                                "partnership_statement": "Fallback works",
                                "partnership_intent_score": 77,
                                "legal_category": "GREEN",
                            }
                        ]
                    }),
                ),
            )
            page.evaluate("""() => {
                const origFetch = window.fetch.bind(window);
                window.fetch = async (url, opts) => {
                    if (url === '/api/leads') {
                        return { ok: false, status: 0, json: async () => ({}) };
                    }
                    return origFetch(url, opts);
                };
            }""")
            page.evaluate("loadSampleData()")
            page.wait_for_function("document.querySelector('#tableBody').innerText.includes('Fallback JSON Creator')")
            assert not page.locator("#dataSourceHint").is_visible()

            browser.close()
    finally:
        srv.shutdown()
        thread.join(timeout=5)
