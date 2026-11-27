"""Tests for LU17 improvements:
1. #auditModal WAI-ARIA focus trap (Tab / Shift+Tab cycling) and click-on-backdrop close handler
2. loadSampleData() resilience when telemetry fetch rejects or returns non-200
3. Specific regression tests for /api/leads status-0 fallback and demo-data fallback hint
4. Playwright browser integration test for modal focus trap, backdrop click close, and telemetry failure resilience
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


def _extract_dashboard_script():
    dashboard_path = Path(__file__).resolve().parent.parent / "ui" / "dashboard.html"
    html = dashboard_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")
    return "\n".join(
        s.string or "" for s in soup.find_all("script") if "loadSampleData" in (s.string or "")
    )


def test_dashboard_modal_focus_trap_and_backdrop_click_node():
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js not available for JS DOM check")

    script_text = _extract_dashboard_script()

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
        disabled: false,
        hidden: false,
        focusCalls: 0,
        _listeners: {{}},
        classList: {{
            _set: new Set(),
            add(c) {{ this._set.add(c); }},
            remove(c) {{ this._set.delete(c); }},
            contains(c) {{ return this._set.has(c); }},
        }},
        appendChild(child) {{ this.children.push(child); return child; }},
        querySelector() {{ return null; }},
        querySelectorAll() {{ return []; }},
        addEventListener(ev, fn) {{
            this._listeners[ev] = this._listeners[ev] || [];
            this._listeners[ev].push(fn);
        }},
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
const sourceLink = makeElement('a', 'sourceLink');
const modalContent = makeElement('div', 'modalContent');
const auditModal = makeElement('div', 'auditModal');

let modalFocusables = [closeBtn, sourceLink];
auditModal.querySelector = (sel) => (sel === '.modal-close' ? closeBtn : null);
auditModal.querySelectorAll = () => modalFocusables;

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

const docListeners = {{}};
const doc = {{
    activeElement: triggerBtn,
    createElement: (tag) => makeElement(tag),
    getElementById: (id) => elements[id] || null,
    querySelectorAll: () => [],
    addEventListener: (ev, fn) => {{
        docListeners[ev] = docListeners[ev] || [];
        docListeners[ev].push(fn);
    }},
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
                            id: 'trap-1',
                            creator_name: 'Trap Creator',
                            platform: 'YouTube',
                            business_email: 'trap@example.com',
                            partnership_statement: 'Collab',
                            source_url: 'https://example.com',
                            partnership_intent_score: 85,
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
    ctx.showAuditModal('trap-1');

    // Initial focus is on closeBtn
    const initialFocusedClose = doc.activeElement === closeBtn;

    // 1. Shift+Tab on first focusable wraps to last (sourceLink)
    let preventedShiftTab = false;
    (docListeners.keydown || []).forEach(fn => fn({{
        key: 'Tab',
        shiftKey: true,
        preventDefault: () => {{ preventedShiftTab = true; }},
    }}));
    const wrappedToLast = doc.activeElement === sourceLink;

    // 2. Tab on last focusable wraps to first (closeBtn)
    let preventedTab = false;
    (docListeners.keydown || []).forEach(fn => fn({{
        key: 'Tab',
        shiftKey: false,
        preventDefault: () => {{ preventedTab = true; }},
    }}));
    const wrappedToFirst = doc.activeElement === closeBtn;

    // 3. Escaped focus (outside modal) is pulled back on Tab
    doc.activeElement = triggerBtn;
    let preventedEscapeRecovery = false;
    (docListeners.keydown || []).forEach(fn => fn({{
        key: 'Tab',
        shiftKey: false,
        preventDefault: () => {{ preventedEscapeRecovery = true; }},
    }}));
    const recoveredToFirst = doc.activeElement === closeBtn;

    // 4. Zero focusables falls back to modal.focus()
    modalFocusables = [];
    let preventedZero = false;
    (docListeners.keydown || []).forEach(fn => fn({{
        key: 'Tab',
        shiftKey: false,
        preventDefault: () => {{ preventedZero = true; }},
    }}));
    const zeroFallbackFocusedModal = doc.activeElement === auditModal;

    // 5. Clicking inside modalContent does NOT close modal
    (auditModal._listeners.click || []).forEach(fn => fn({{ target: modalContent }}));
    const stillActiveAfterContentClick = auditModal.classList.contains('active');

    // 6. Clicking on backdrop (auditModal itself) closes modal and restores focus
    (auditModal._listeners.click || []).forEach(fn => fn({{ target: auditModal }}));
    const closedAfterBackdropClick = !auditModal.classList.contains('active');
    const focusRestoredAfterBackdrop = doc.activeElement === triggerBtn;

    console.log(JSON.stringify({{
        initialFocusedClose,
        preventedShiftTab,
        wrappedToLast,
        preventedTab,
        wrappedToFirst,
        preventedEscapeRecovery,
        recoveredToFirst,
        preventedZero,
        zeroFallbackFocusedModal,
        stillActiveAfterContentClick,
        closedAfterBackdropClick,
        focusRestoredAfterBackdrop,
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
    assert res == {
        "initialFocusedClose": True,
        "preventedShiftTab": True,
        "wrappedToLast": True,
        "preventedTab": True,
        "wrappedToFirst": True,
        "preventedEscapeRecovery": True,
        "recoveredToFirst": True,
        "preventedZero": True,
        "zeroFallbackFocusedModal": True,
        "stillActiveAfterContentClick": True,
        "closedAfterBackdropClick": True,
        "focusRestoredAfterBackdrop": True,
    }


def test_load_sample_data_resilient_to_rejected_and_non_200_telemetry():
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js not available for JS DOM check")

    script_text = _extract_dashboard_script()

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

let mode = 'reject_sessions_and_500_telemetry';
const ctx = {{
    window: {{}},
    encodeURIComponent,
    document: {{
        createElement: (tag) => makeElement(tag),
        getElementById: (id) => elements[id] || null,
        querySelectorAll: () => [],
    }},
    fetch: async (url) => {{
        if (url === '/api/telemetry/sessions') {{
            if (mode === 'reject_sessions_and_500_telemetry') {{
                throw new Error('Network down');
            }}
            return {{ ok: false, status: 503, json: async () => ({{}}) }};
        }}
        if (url.startsWith('/api/telemetry') || url === '../data/discovery_telemetry.json') {{
            return {{ ok: false, status: 500, json: async () => ({{}}) }};
        }}
        if (url === '/api/leads') {{
            return {{
                ok: true,
                status: 200,
                json: async () => ({{
                    leads: [
                        {{
                            id: 77,
                            creator_name: 'Resilient Lead',
                            platform: 'YouTube',
                            business_email: 'resilient@example.com',
                            partnership_statement: 'Open for collab',
                            partnership_intent_score: 82,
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
    const firstSessionHint = elements.telemetrySessionHint.textContent;
    const firstBannerDisplay = elements.truncationBanner.style.display;
    const firstRowCount = elements.tableBody.children.length;
    const firstStatTotal = elements['stat-total'].innerText;

    mode = 'non_200_sessions';
    await ctx.loadSampleData();
    const secondSessionHint = elements.telemetrySessionHint.textContent;
    const secondRowCount = elements.tableBody.children.length;

    console.log(JSON.stringify({{
        firstSessionHint,
        firstBannerDisplay,
        firstRowCount,
        firstStatTotal,
        secondSessionHint,
        secondRowCount,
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
    assert "Offline-Modus" in res["firstSessionHint"]
    assert res["firstBannerDisplay"] == "none"
    assert res["firstRowCount"] == 1
    assert res["firstStatTotal"] == 1
    assert "HTTP 503" in res["secondSessionHint"]
    assert res["secondRowCount"] == 1


def test_api_leads_status_zero_fallback_and_demo_hint_regression():
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js not available for JS DOM check")

    script_text = _extract_dashboard_script()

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
    dataSourceHint: makeElement('div', 'dataSourceHint'),
    searchInput: makeElement('input', 'searchInput'),
    tableBody: makeElement('tbody', 'tableBody'),
    'stat-total': makeElement('div', 'stat-total'),
    'stat-green': makeElement('div', 'stat-green'),
    'stat-yellow': makeElement('div', 'stat-yellow'),
    'stat-red': makeElement('div', 'stat-red'),
    'stat-avg': makeElement('div', 'stat-avg'),
}};

let secondaryStatus = 200;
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
            return {{ ok: false, status: 0, json: async () => ({{}}) }};
        }}
        if (url === '../data/leads.json') {{
            if (secondaryStatus === 200) {{
                return {{
                    ok: true,
                    status: 200,
                    json: async () => ({{
                        leads: [
                            {{
                                id: 301,
                                creator_name: 'Status Zero Fallback Creator',
                                platform: 'GitHub',
                                partnership_intent_score: 70,
                                legal_category: 'GREEN',
                            }},
                        ],
                    }}),
                }};
            }}
            return {{ ok: false, status: 0, json: async () => ({{}}) }};
        }}
        return {{ ok: false, status: 404, json: async () => ({{}}) }};
    }},
    console,
}};
vm.createContext(ctx);
vm.runInContext({json.dumps(script_text)}, ctx);

(async () => {{
    // Case 1: /api/leads status 0 -> ../data/leads.json succeeds
    await ctx.loadSampleData();
    const case1HintDisplay = elements.dataSourceHint.style.display;
    const case1HintText = elements.dataSourceHint.textContent;
    const case1Rows = elements.tableBody.children.length;

    // Case 2: Both /api/leads and ../data/leads.json return status 0 -> demo fallback + specific hint
    secondaryStatus = 0;
    await ctx.loadSampleData();
    const case2HintDisplay = elements.dataSourceHint.style.display;
    const case2HintText = elements.dataSourceHint.textContent;
    const case2Rows = elements.tableBody.children.length;

    console.log(JSON.stringify({{
        case1HintDisplay,
        case1HintText,
        case1Rows,
        case2HintDisplay,
        case2HintText,
        case2Rows,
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
    assert res["case1HintDisplay"] == "none"
    assert res["case1HintText"] == ""
    assert res["case1Rows"] == 1
    assert res["case2HintDisplay"] == "block"
    assert "Netzwerk-/CORS-Blockade" in res["case2HintText"]
    assert "Netzwerk-/Verbindungsproblem; integrierte Demodaten aktiv." in res["case2HintText"]
    assert res["case2Rows"] == 6


def test_cmd_serve_playwright_modal_focus_trap_backdrop_and_telemetry_failure(monkeypatch):
    """Browser integration test for modal focus trap, backdrop click close, and telemetry failure resilience."""
    sync_api = pytest.importorskip("playwright.sync_api")

    class FakeLead:
        def to_dict(self):
            return {
                "id": 401,
                "creator_name": "WAI-ARIA Trap Creator",
                "platform": "YOUTUBE",
                "business_email": "aria@example.com",
                "partnership_statement": "Send partnership inquiries",
                "source_url": "https://youtube.com/@aria/about",
                "partnership_intent_score": 91,
                "legal_category": "GREEN",
            }

    class FakeLeadRepo:
        def list_leads(self, category=None, min_score=0, limit=1000):
            return [FakeLead()]

    class FakeTelemetryRepo:
        def list_discovery_telemetry_sessions(self):
            return ["session-lu17"]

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

            trigger_btn = page.locator("#tableBody button.btn-action").first
            trigger_btn.wait_for(state="visible")
            trigger_btn.focus()
            trigger_btn.click()

            modal = page.locator("#auditModal")
            modal.wait_for(state="visible")
            assert page.evaluate("document.activeElement?.classList.contains('modal-close')") is True

            # Tab moves to source_url link inside #modalBody
            page.keyboard.press("Tab")
            assert page.evaluate("document.activeElement?.tagName === 'A' && Boolean(document.activeElement.closest('#auditModal'))") is True

            # Tab again wraps back to .modal-close (focus stays trapped inside dialog)
            page.keyboard.press("Tab")
            assert page.evaluate("document.activeElement?.classList.contains('modal-close')") is True

            # Shift+Tab wraps back to source_url link inside #modalBody
            page.keyboard.press("Shift+Tab")
            assert page.evaluate("document.activeElement?.tagName === 'A' && Boolean(document.activeElement.closest('#auditModal'))") is True

            # Clicking inside .modal-content does NOT close the modal
            page.locator("#modalTitle").click()
            assert "active" in (modal.get_attribute("class") or "")

            # Clicking on the #auditModal backdrop closes it and restores focus to trigger_btn
            modal.click(position={"x": 5, "y": 5})
            modal.wait_for(state="hidden")
            assert "active" not in (modal.get_attribute("class") or "")
            assert page.evaluate("document.activeElement?.classList.contains('btn-action')") is True

            # Telemetry endpoints fail (aborted / 500) -> loadSampleData() still loads leads
            page.route("**/api/telemetry/sessions", lambda route: route.abort())
            page.route("**/api/telemetry*", lambda route: route.fulfill(status=500, body="{}"))
            page.evaluate("loadSampleData()")
            page.wait_for_function("document.querySelector('#telemetrySessionHint').innerText.includes('Offline-Modus')")
            assert page.locator("#tableBody tr").count() == 1

            browser.close()
    finally:
        srv.shutdown()
        thread.join(timeout=5)
