"""Tests for LU19 improvements:
1. getModalFocusableElements() filters elements with inert ancestors ([inert] / el.inert)
2. Targeted Playwright browser test for display:none, visibility:hidden, [hidden], and [inert] ancestors
3. Focus-trap regression with DOM mutations between consecutive Tab / Shift+Tab events
4. CI workflow configuration for Playwright Chromium + pytest
"""

import glob
import json
import os
import shutil
import subprocess
import threading
from http.server import HTTPServer
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

import cli


def _extract_dashboard_script() -> str:
    dashboard_path = Path(__file__).resolve().parent.parent / "ui" / "dashboard.html"
    html = dashboard_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")
    return "\n".join(
        s.string or "" for s in soup.find_all("script") if "loadSampleData" in (s.string or "")
    )


def _launch_chromium(p):
    """Launch Playwright Chromium, falling back to an installed ms-playwright binary if needed."""
    try:
        return p.chromium.launch(headless=True)
    except Exception:
        patterns = [
            os.path.expandvars(
                r"%LOCALAPPDATA%\ms-playwright\chromium_headless_shell-*\chrome-headless-shell-win64\chrome-headless-shell.exe"
            ),
            os.path.expandvars(
                r"%LOCALAPPDATA%\ms-playwright\chromium-*\chrome-win64\chrome.exe"
            ),
        ]
        for pattern in patterns:
            matches = sorted(glob.glob(pattern), reverse=True)
            if matches:
                return p.chromium.launch(headless=True, executable_path=matches[0])
        raise


def test_get_modal_focusable_elements_filters_inert_ancestors_node():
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
        this.inert = false;
        this.parentElement = null;
        this._style = {{ display: 'block', visibility: 'visible' }};
        this._closestHidden = false;
        this._closestInert = false;
    }}
    closest(sel) {{
        if (sel === '[hidden]') {{
            let cur = this;
            while (cur) {{
                if (cur.hidden || cur._closestHidden) return cur;
                cur = cur.parentElement;
            }}
        }}
        if (sel === '[inert]') {{
            let cur = this;
            while (cur) {{
                if (cur.inert || cur._closestInert) return cur;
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

const inertSelfBtn = new FakeElement('button', 'inertSelfBtn');
inertSelfBtn.inert = true;
inertSelfBtn.parentElement = modal;

const inertAncestor = new FakeElement('div', 'inertAncestor');
inertAncestor.inert = true;
inertAncestor.parentElement = modal;
const inertNested = new FakeElement('div', 'inertNested');
inertNested.parentElement = inertAncestor;
const btnInInertSubtree = new FakeElement('button', 'btnInInertSubtree');
btnInInertSubtree.parentElement = inertNested;

const closestOnlyInertBtn = new FakeElement('button', 'closestOnlyInertBtn');
closestOnlyInertBtn._closestInert = true;

modal.querySelectorAll = () => [
    visibleBtn,
    inertSelfBtn,
    btnInInertSubtree,
    closestOnlyInertBtn,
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


def test_modal_focus_trap_dom_mutations_between_tabs_node():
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
        style: {{ display: 'block', visibility: 'visible' }},
        textContent: '',
        innerText: '',
        _innerHTML: '',
        _value: '',
        disabled: false,
        hidden: false,
        inert: false,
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
            if (sel === '[inert]') {{
                let cur = this;
                while (cur) {{
                    if (cur.inert) return cur;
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
const midBtn = makeElement('button', 'midBtn');
const lateBtn = makeElement('button', 'lateBtn');

const auditModal = makeElement('div', 'auditModal');
closeBtn.parentElement = auditModal;
sourceLink.parentElement = auditModal;
midBtn.parentElement = auditModal;
lateBtn.parentElement = auditModal;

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
                        id: 'mut-1',
                        creator_name: 'Mutation Creator',
                        platform: 'YouTube',
                        business_email: 'mut@example.com',
                        partnership_statement: 'Collab',
                        source_url: 'https://example.com',
                        partnership_intent_score: 90,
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
    ctx.showAuditModal('mut-1');
    const step0 = doc.activeElement.id;

    // Tab 1: modalCloseBtn -> sourceLink
    const step1 = pressTab(false);

    // Mutate DOM between Tab 1 and Tab 2: insert midBtn
    modalCandidates = [closeBtn, sourceLink, midBtn];
    const step2 = pressTab(false);

    // Mutate DOM between Tab 2 and Tab 3: make active midBtn inert and add lateBtn
    midBtn.inert = true;
    modalCandidates = [closeBtn, sourceLink, midBtn, lateBtn];
    // Active element (midBtn) is no longer focusable, so Tab recovers to first (modalCloseBtn)
    const step3 = pressTab(false);

    // Mutate DOM before Shift+Tab: un-inert midBtn is still inert, Shift+Tab from modalCloseBtn wraps to lateBtn
    const step4 = pressTab(true);

    console.log(JSON.stringify({{ step0, step1, step2, step3, step4 }}));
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
        "step0": "modalCloseBtn",
        "step1": "sourceLink",
        "step2": "midBtn",
        "step3": "modalCloseBtn",
        "step4": "lateBtn",
    }


def test_cmd_serve_playwright_hidden_visibility_inert_and_tab_mutations(monkeypatch):
    """Real browser test for display:none, visibility:hidden, [inert], and DOM mutations between Tabs."""
    sync_api = pytest.importorskip("playwright.sync_api")

    class FakeLead:
        def to_dict(self):
            return {
                "id": 901,
                "creator_name": "LU19 Browser Creator",
                "platform": "YOUTUBE",
                "business_email": "lu19@example.com",
                "partnership_statement": "Send partnership proposals",
                "source_url": "https://youtube.com/@lu19/about",
                "partnership_intent_score": 92,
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
            browser = _launch_chromium(p)
            try:
                page = browser.new_page()
                page.goto(f"{base_url}/dashboard.html", wait_until="networkidle")

                page.locator("#tableBody button.btn-action").first.click()
                page.locator("#auditModal").wait_for(state="visible")

                # Insert ancestors with display:none, visibility:hidden, [hidden], and [inert]
                focusable_ids = page.evaluate("""() => {
                    const body = document.getElementById('modalBody');

                    const dispNoneWrap = document.createElement('div');
                    dispNoneWrap.style.display = 'none';
                    const dispNoneBtn = document.createElement('button');
                    dispNoneBtn.id = 'dispNoneBtn';
                    dispNoneBtn.textContent = 'Display None';
                    dispNoneWrap.appendChild(dispNoneBtn);
                    body.appendChild(dispNoneWrap);

                    const visHiddenWrap = document.createElement('div');
                    visHiddenWrap.style.visibility = 'hidden';
                    const visHiddenBtn = document.createElement('button');
                    visHiddenBtn.id = 'visHiddenBtn';
                    visHiddenBtn.textContent = 'Visibility Hidden';
                    visHiddenWrap.appendChild(visHiddenBtn);
                    body.appendChild(visHiddenWrap);

                    const hiddenAttrWrap = document.createElement('div');
                    hiddenAttrWrap.hidden = true;
                    const hiddenAttrBtn = document.createElement('button');
                    hiddenAttrBtn.id = 'hiddenAttrBtn';
                    hiddenAttrBtn.textContent = 'Hidden Attr';
                    hiddenAttrWrap.appendChild(hiddenAttrBtn);
                    body.appendChild(hiddenAttrWrap);

                    const inertWrap = document.createElement('div');
                    inertWrap.setAttribute('inert', '');
                    const inertSub = document.createElement('div');
                    const inertBtn = document.createElement('button');
                    inertBtn.id = 'inertBtn';
                    inertBtn.textContent = 'Inert';
                    inertSub.appendChild(inertBtn);
                    inertWrap.appendChild(inertSub);
                    body.appendChild(inertWrap);

                    const visibleBtn = document.createElement('button');
                    visibleBtn.id = 'visibleAfterInertBtn';
                    visibleBtn.textContent = 'Visible';
                    body.appendChild(visibleBtn);

                    return getModalFocusableElements(document.getElementById('auditModal'))
                        .map(el => el.id || el.className || el.tagName);
                }""")

                assert focusable_ids == ["modal-close", "A", "visibleAfterInertBtn"]

                # Tab 1: modal-close -> source link (A)
                page.keyboard.press("Tab")
                assert page.evaluate("document.activeElement?.tagName === 'A'") is True

                # Mutate DOM between Tab 1 and Tab 2: insert dynMidBtn before visibleAfterInertBtn
                page.evaluate("""() => {
                    const body = document.getElementById('modalBody');
                    const visibleBtn = document.getElementById('visibleAfterInertBtn');
                    const dynMidBtn = document.createElement('button');
                    dynMidBtn.id = 'dynMidBtn';
                    dynMidBtn.textContent = 'Dynamic Mid';
                    body.insertBefore(dynMidBtn, visibleBtn);
                }""")

                # Tab 2: A -> dynMidBtn
                page.keyboard.press("Tab")
                assert page.evaluate("document.activeElement?.id === 'dynMidBtn'") is True

                # Mutate DOM between Tab 2 and Tab 3: hide visibleAfterInertBtn via display:none
                page.evaluate("""() => {
                    document.getElementById('visibleAfterInertBtn').style.display = 'none';
                }""")

                # Tab 3: dynMidBtn is now last focusable -> wraps cleanly to .modal-close
                page.keyboard.press("Tab")
                assert page.evaluate("document.activeElement?.classList.contains('modal-close')") is True

                # Mutate DOM before Shift+Tab: restore visibleAfterInertBtn and mark dynMidBtn inert
                page.evaluate("""() => {
                    document.getElementById('visibleAfterInertBtn').style.display = 'inline-block';
                    document.getElementById('dynMidBtn').setAttribute('inert', '');
                }""")

                # Shift+Tab from .modal-close wraps to visibleAfterInertBtn (skipping inert dynMidBtn)
                page.keyboard.press("Shift+Tab")
                assert page.evaluate("document.activeElement?.id === 'visibleAfterInertBtn'") is True
            finally:
                browser.close()
    finally:
        srv.shutdown()
        thread.join(timeout=5)


def test_ci_workflow_configures_playwright_chromium():
    ci_path = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ci.yml"
    assert ci_path.exists(), "CI workflow .github/workflows/ci.yml must exist"
    content = ci_path.read_text(encoding="utf-8")
    assert "playwright install" in content
    assert "chromium" in content
    assert "pytest" in content
