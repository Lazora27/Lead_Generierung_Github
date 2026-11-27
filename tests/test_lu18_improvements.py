"""Tests for LU18 improvements:
1. getModalFocusableElements() filters elements with hidden ancestors (hidden attribute / display:none / visibility:hidden)
2. Focus-trap handles dynamically inserted/removed/hidden tabbable elements while modal is open
3. Repeated Tab / Shift+Tab presses across multiple full focus-trap cycles
4. Playwright browser-level regression for initial loadSampleData() with failing telemetry and dynamic modal elements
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


def test_get_modal_focusable_elements_filters_hidden_ancestors_node():
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js not available for JS DOM check")

    script_text = _extract_dashboard_script()

    harness = f"""
const vm = require('vm');

class FakeElement {{
    constructor(tagName, id = null) {{
        this.tagName = tagName.toUpperCase();
        this.id = id;
        this.disabled = false;
        this.hidden = false;
        this.parentElement = null;
        this._style = {{ display: 'block', visibility: 'visible' }};
        this._closestHidden = false;
    }}
    closest(sel) {{
        if (sel === '[hidden]') {{
            let cur = this;
            while (cur) {{
                if (cur.hidden || cur._closestHidden) return cur;
                cur = cur.parentElement;
            }}
        }}
        return null;
    }}
}}

const modal = new FakeElement('div', 'auditModal');
const visibleContainer = new FakeElement('div', 'visibleContainer');
visibleContainer.parentElement = modal;
const visibleBtn = new FakeElement('button', 'visibleBtn');
visibleBtn.parentElement = visibleContainer;

const hiddenAttrAncestor = new FakeElement('div', 'hiddenAttrAncestor');
hiddenAttrAncestor.hidden = true;
hiddenAttrAncestor.parentElement = modal;
const btnInHiddenAttr = new FakeElement('button', 'btnInHiddenAttr');
btnInHiddenAttr.parentElement = hiddenAttrAncestor;

const displayNoneAncestor = new FakeElement('div', 'displayNoneAncestor');
displayNoneAncestor._style = {{ display: 'none', visibility: 'visible' }};
displayNoneAncestor.parentElement = modal;
const btnInDisplayNone = new FakeElement('button', 'btnInDisplayNone');
btnInDisplayNone.parentElement = displayNoneAncestor;

const visibilityHiddenAncestor = new FakeElement('div', 'visibilityHiddenAncestor');
visibilityHiddenAncestor._style = {{ display: 'block', visibility: 'hidden' }};
visibilityHiddenAncestor.parentElement = modal;
const btnInVisibilityHidden = new FakeElement('button', 'btnInVisibilityHidden');
btnInVisibilityHidden.parentElement = visibilityHiddenAncestor;

const closestOnlyHiddenBtn = new FakeElement('button', 'closestOnlyHiddenBtn');
closestOnlyHiddenBtn._closestHidden = true;

modal.querySelectorAll = () => [
    visibleBtn,
    btnInHiddenAttr,
    btnInDisplayNone,
    btnInVisibilityHidden,
    closestOnlyHiddenBtn,
];

const ctx = {{
    window: {{}},
    encodeURIComponent,
    Element: FakeElement,
    getComputedStyle: (el) => el._style || {{ display: 'block', visibility: 'visible' }},
    document: {{
        createElement: (tag) => new FakeElement(tag),
        getElementById: () => null,
        querySelectorAll: () => [],
    }},
    console,
}};
vm.createContext(ctx);
vm.runInContext({json.dumps(script_text)}, ctx);

const result = ctx.getModalFocusableElements(modal).map(el => el.id);
console.log(JSON.stringify(result));
"""
    proc = subprocess.run(
        [node_bin, "-e", harness],
        capture_output=True,
        text=True,
        check=True,
        encoding="utf-8",
    )
    assert json.loads(proc.stdout.strip()) == ["visibleBtn"]


def test_modal_focus_trap_dynamic_tabbable_content_node():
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
        parentElement: null,
        style: {{ display: 'none' }},
        textContent: '',
        innerText: '',
        _innerHTML: '',
        _value: '',
        disabled: false,
        hidden: false,
        _listeners: {{}},
        classList: {{
            _set: new Set(),
            add(c) {{ this._set.add(c); }},
            remove(c) {{ this._set.delete(c); }},
            contains(c) {{ return this._set.has(c); }},
        }},
        appendChild(child) {{
            child.parentElement = this;
            this.children.push(child);
            return child;
        }},
        closest(sel) {{
            if (sel === '[hidden]') {{
                let cur = this;
                while (cur) {{
                    if (cur.hidden) return cur;
                    cur = cur.parentElement;
                }}
            }}
            return null;
        }},
        querySelector() {{ return null; }},
        querySelectorAll() {{ return []; }},
        addEventListener(ev, fn) {{
            this._listeners[ev] = this._listeners[ev] || [];
            this._listeners[ev].push(fn);
        }},
        focus() {{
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
const extraWrapper = makeElement('div', 'extraWrapper');
const extraBtn = makeElement('button', 'extraBtn');
extraWrapper.appendChild(extraBtn);

const auditModal = makeElement('div', 'auditModal');
closeBtn.parentElement = auditModal;
sourceLink.parentElement = auditModal;
extraWrapper.parentElement = auditModal;

let modalCandidates = [closeBtn, sourceLink];
auditModal.querySelector = (sel) => (sel === '.modal-close' ? closeBtn : null);
auditModal.querySelectorAll = () => modalCandidates;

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
                    leads: [{{
                        id: 'dyn-1',
                        creator_name: 'Dynamic Creator',
                        platform: 'YouTube',
                        business_email: 'dyn@example.com',
                        partnership_statement: 'Collab',
                        source_url: 'https://example.com',
                        partnership_intent_score: 88,
                        legal_category: 'GREEN',
                    }}],
                }}),
            }};
        }}
        return {{ ok: false, status: 404, json: async () => ({{}}) }};
    }},
    console,
}};
vm.createContext(ctx);
vm.runInContext({json.dumps(script_text)}, ctx);

function dispatchTab(shiftKey = false) {{
    let prevented = false;
    (docListeners.keydown || []).forEach(fn => fn({{
        key: 'Tab',
        shiftKey,
        preventDefault: () => {{ prevented = true; }},
    }}));
    if (!prevented) {{
        const focusables = ctx.getModalFocusableElements(auditModal);
        const idx = focusables.indexOf(doc.activeElement);
        if (idx !== -1) {{
            const nextIdx = shiftKey ? idx - 1 : idx + 1;
            if (focusables[nextIdx]) focusables[nextIdx].focus();
        }}
    }}
    return prevented;
}}

(async () => {{
    await ctx.loadSampleData();
    ctx.showAuditModal('dyn-1');

    // Dynamically insert extraBtn while modal is open
    modalCandidates = [closeBtn, sourceLink, extraBtn];
    dispatchTab(false); // closeBtn -> sourceLink
    const movedToSource = doc.activeElement === sourceLink;
    const preventedAtSourceWithExtra = dispatchTab(false); // sourceLink -> extraBtn (not wrapped!)
    const movedToExtra = doc.activeElement === extraBtn;
    const wrappedFromExtra = dispatchTab(false); // extraBtn -> closeBtn
    const backToCloseFromExtra = doc.activeElement === closeBtn;

    // Hide extraBtn via hidden ancestor while modal is open
    extraWrapper.hidden = true;
    dispatchTab(false); // closeBtn -> sourceLink
    const wrappedFromSourceAfterHide = dispatchTab(false); // sourceLink -> closeBtn
    const backToCloseAfterHide = doc.activeElement === closeBtn;

    // Remove sourceLink leaving only closeBtn
    modalCandidates = [closeBtn];
    const stayedOnSingleTab = dispatchTab(false) && doc.activeElement === closeBtn;
    const stayedOnSingleShiftTab = dispatchTab(true) && doc.activeElement === closeBtn;

    console.log(JSON.stringify({{
        movedToSource,
        preventedAtSourceWithExtra,
        movedToExtra,
        wrappedFromExtra,
        backToCloseFromExtra,
        wrappedFromSourceAfterHide,
        backToCloseAfterHide,
        stayedOnSingleTab,
        stayedOnSingleShiftTab,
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
    assert json.loads(proc.stdout.strip()) == {
        "movedToSource": True,
        "preventedAtSourceWithExtra": False,
        "movedToExtra": True,
        "wrappedFromExtra": True,
        "backToCloseFromExtra": True,
        "wrappedFromSourceAfterHide": True,
        "backToCloseAfterHide": True,
        "stayedOnSingleTab": True,
        "stayedOnSingleShiftTab": True,
    }


def test_modal_focus_trap_multiple_full_cycles_node():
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
        disabled: false,
        hidden: false,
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
        focus() {{ doc.activeElement = this; }},
        get innerHTML() {{ return this._innerHTML; }},
        set innerHTML(v) {{ this._innerHTML = String(v); if (v === '') this.children = []; }},
        get value() {{ return this._value; }},
        set value(v) {{ this._value = String(v); }},
    }};
}}

const triggerBtn = makeElement('button', 'triggerBtn');
const closeBtn = makeElement('button', 'modalCloseBtn');
const midInput = makeElement('input', 'midInput');
const sourceLink = makeElement('a', 'sourceLink');
const auditModal = makeElement('div', 'auditModal');

auditModal.querySelector = (sel) => (sel === '.modal-close' ? closeBtn : null);
auditModal.querySelectorAll = () => [closeBtn, midInput, sourceLink];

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
                    leads: [{{
                        id: 'cyc-1',
                        creator_name: 'Cycle Creator',
                        platform: 'YouTube',
                        business_email: 'cyc@example.com',
                        partnership_statement: 'Collab',
                        source_url: 'https://example.com',
                        partnership_intent_score: 80,
                        legal_category: 'GREEN',
                    }}],
                }}),
            }};
        }}
        return {{ ok: false, status: 404, json: async () => ({{}}) }};
    }},
    console,
}};
vm.createContext(ctx);
vm.runInContext({json.dumps(script_text)}, ctx);

function pressTab(shiftKey = false) {{
    let prevented = false;
    (docListeners.keydown || []).forEach(fn => fn({{
        key: 'Tab',
        shiftKey,
        preventDefault: () => {{ prevented = true; }},
    }}));
    if (!prevented) {{
        const focusables = ctx.getModalFocusableElements(auditModal);
        const idx = focusables.indexOf(doc.activeElement);
        const nextIdx = shiftKey ? idx - 1 : idx + 1;
        if (focusables[nextIdx]) focusables[nextIdx].focus();
    }}
    return doc.activeElement.id;
}}

(async () => {{
    await ctx.loadSampleData();
    ctx.showAuditModal('cyc-1');

    const forwardTrace = [];
    for (let i = 0; i < 9; i++) {{
        forwardTrace.push(pressTab(false));
    }}

    const backwardTrace = [];
    for (let i = 0; i < 6; i++) {{
        backwardTrace.push(pressTab(true));
    }}

    console.log(JSON.stringify({{ forwardTrace, backwardTrace }}));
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
    assert res["forwardTrace"] == [
        "midInput", "sourceLink", "modalCloseBtn",
        "midInput", "sourceLink", "modalCloseBtn",
        "midInput", "sourceLink", "modalCloseBtn",
    ]
    assert res["backwardTrace"] == [
        "sourceLink", "midInput", "modalCloseBtn",
        "sourceLink", "midInput", "modalCloseBtn",
    ]


def test_cmd_serve_playwright_initial_load_telemetry_failure_and_dynamic_modal(monkeypatch):
    """Browser-level regression: initial loadSampleData() with failing telemetry and dynamic modal focusables."""
    sync_api = pytest.importorskip("playwright.sync_api")

    class FakeLead:
        def to_dict(self):
            return {
                "id": 501,
                "creator_name": "LU18 Browser Creator",
                "platform": "YOUTUBE",
                "business_email": "lu18@example.com",
                "partnership_statement": "Send partnership proposals",
                "source_url": "https://youtube.com/@lu18/about",
                "partnership_intent_score": 89,
                "legal_category": "GREEN",
            }

    class FakeLeadRepo:
        def list_leads(self, category=None, min_score=0, limit=1000):
            return [FakeLead()]

    class FakeTelemetryRepo:
        def list_discovery_telemetry_sessions(self):
            return []

        def get_latest_discovery_telemetry(self, session_id=None):
            return {}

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
            page.route("**/api/telemetry/sessions", lambda route: route.abort())
            page.route("**/api/telemetry*", lambda route: route.fulfill(status=500, body="{}"))
            page.goto(f"{base_url}/dashboard.html", wait_until="networkidle")

            page.wait_for_function("document.querySelector('#telemetrySessionHint').innerText.includes('Offline-Modus')")
            assert page.locator("#tableBody tr").count() == 1

            page.locator("#tableBody button.btn-action").first.click()
            page.locator("#auditModal").wait_for(state="visible")

            # Dynamically insert a visible button and a hidden-ancestor button
            page.evaluate("""() => {
                const body = document.getElementById('modalBody');
                const hiddenWrap = document.createElement('div');
                hiddenWrap.hidden = true;
                const hiddenBtn = document.createElement('button');
                hiddenBtn.id = 'hiddenAncestorBtn';
                hiddenBtn.textContent = 'Hidden';
                hiddenWrap.appendChild(hiddenBtn);
                body.appendChild(hiddenWrap);

                const dynBtn = document.createElement('button');
                dynBtn.id = 'dynBtn';
                dynBtn.textContent = 'Dynamic';
                body.appendChild(dynBtn);
            }""")

            page.keyboard.press("Tab")
            assert page.evaluate("document.activeElement?.tagName === 'A'") is True
            page.keyboard.press("Tab")
            assert page.evaluate("document.activeElement?.id === 'dynBtn'") is True
            page.keyboard.press("Tab")
            assert page.evaluate("document.activeElement?.classList.contains('modal-close')") is True

            browser.close()
    finally:
        srv.shutdown()
        thread.join(timeout=5)
