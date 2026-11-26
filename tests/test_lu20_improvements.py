"""Tests for LU20 improvements:
1. CI workflow caches ~/.cache/ms-playwright with actions/cache keyed on requirements.txt
2. requirements.txt pins an exact playwright==<version>
3. getModalFocusableElements() filters visibility: collapse and deeply nested hidden/inert containers
4. Real Playwright browser regression for nested [inert] ancestors, visibility: collapse, and nested [hidden] containers
"""

import json
import re
import shutil
import subprocess
import threading
from http.server import HTTPServer
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

import cli
from tests.test_lu19_improvements import _extract_dashboard_script, _launch_chromium


def test_ci_workflow_caches_playwright_browsers():
    ci_path = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ci.yml"
    content = ci_path.read_text(encoding="utf-8")
    assert "actions/cache@v4" in content
    assert "~/.cache/ms-playwright" in content
    assert "hashFiles('requirements.txt')" in content
    assert "playwright install --with-deps chromium" in content
    assert "playwright install-deps chromium" in content


def test_requirements_pins_playwright_version():
    req_path = Path(__file__).resolve().parent.parent / "requirements.txt"
    lines = [line.strip() for line in req_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    pw_lines = [line for line in lines if line.lower().startswith("playwright")]
    assert len(pw_lines) == 1
    assert re.fullmatch(r"playwright==\d+\.\d+\.\d+", pw_lines[0]), (
        f"Expected pinned playwright==X.Y.Z, got {pw_lines[0]!r}"
    )


def test_get_modal_focusable_elements_visibility_collapse_and_nested_hidden_node():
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
    }}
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
    }}
}}

const modal = new FakeElement('div', 'auditModal');

const collapseDirect = new FakeElement('button', 'collapseDirect');
collapseDirect._style = {{ display: 'inline-block', visibility: 'collapse' }};
collapseDirect.parentElement = modal;

const collapseWrap = new FakeElement('div', 'collapseWrap');
collapseWrap._style = {{ display: 'block', visibility: 'collapse' }};
collapseWrap.parentElement = modal;
const collapseNestedWrap = new FakeElement('div', 'collapseNestedWrap');
collapseNestedWrap.parentElement = collapseWrap;
const collapseNestedBtn = new FakeElement('button', 'collapseNestedBtn');
collapseNestedBtn.parentElement = collapseNestedWrap;

const hiddenRoot = new FakeElement('div', 'hiddenRoot');
hiddenRoot.hidden = true;
hiddenRoot.parentElement = modal;
const hiddenMid = new FakeElement('div', 'hiddenMid');
hiddenMid.parentElement = hiddenRoot;
const hiddenLeafBtn = new FakeElement('button', 'hiddenLeafBtn');
hiddenLeafBtn.parentElement = hiddenMid;

const inertRoot = new FakeElement('div', 'inertRoot');
inertRoot.inert = true;
inertRoot.parentElement = modal;
const inertMid = new FakeElement('section', 'inertMid');
inertMid.parentElement = inertRoot;
const inertLeafBtn = new FakeElement('button', 'inertLeafBtn');
inertLeafBtn.parentElement = inertMid;

const visibleBtn = new FakeElement('button', 'visibleBtn');
visibleBtn.parentElement = modal;

modal.querySelectorAll = () => [
    collapseDirect,
    collapseNestedBtn,
    hiddenLeafBtn,
    inertLeafBtn,
    visibleBtn,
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


def test_cmd_serve_playwright_nested_inert_visibility_collapse_and_hidden_containers(monkeypatch):
    """Real browser regression for nested [inert], visibility: collapse, and nested [hidden] containers."""
    sync_api = pytest.importorskip("playwright.sync_api")

    class FakeLead:
        def to_dict(self):
            return {
                "id": 902,
                "creator_name": "LU20 Browser Creator",
                "platform": "YOUTUBE",
                "business_email": "lu20@example.com",
                "partnership_statement": "Send partnership proposals",
                "source_url": "https://youtube.com/@lu20/about",
                "partnership_intent_score": 94,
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

                focusable_ids = page.evaluate("""() => {
                    const body = document.getElementById('modalBody');

                    // 1. Deeply nested [inert] ancestor: div[inert] > div > section > button
                    const inertOuter = document.createElement('div');
                    inertOuter.setAttribute('inert', '');
                    const inertMid = document.createElement('div');
                    const inertInner = document.createElement('section');
                    const inertDeepBtn = document.createElement('button');
                    inertDeepBtn.id = 'inertDeepBtn';
                    inertDeepBtn.textContent = 'Deep Inert';
                    inertInner.appendChild(inertDeepBtn);
                    inertMid.appendChild(inertInner);
                    inertOuter.appendChild(inertMid);
                    body.appendChild(inertOuter);

                    // 2. Direct visibility: collapse button
                    const collapseBtn = document.createElement('button');
                    collapseBtn.id = 'collapseDirectBtn';
                    collapseBtn.style.visibility = 'collapse';
                    collapseBtn.textContent = 'Collapse Direct';
                    body.appendChild(collapseBtn);

                    // 3. Nested visibility: collapse ancestor
                    const collapseWrap = document.createElement('div');
                    collapseWrap.style.visibility = 'collapse';
                    const collapseSub = document.createElement('div');
                    const collapseNestedBtn = document.createElement('button');
                    collapseNestedBtn.id = 'collapseNestedBtn';
                    collapseNestedBtn.textContent = 'Collapse Nested';
                    collapseSub.appendChild(collapseNestedBtn);
                    collapseWrap.appendChild(collapseSub);
                    body.appendChild(collapseWrap);

                    // 4. Nested [hidden] container
                    const hiddenOuter = document.createElement('div');
                    hiddenOuter.hidden = true;
                    const hiddenInner = document.createElement('div');
                    const hiddenDeepBtn = document.createElement('button');
                    hiddenDeepBtn.id = 'hiddenDeepBtn';
                    hiddenDeepBtn.textContent = 'Hidden Deep';
                    hiddenInner.appendChild(hiddenDeepBtn);
                    hiddenOuter.appendChild(hiddenInner);
                    body.appendChild(hiddenOuter);

                    // 5. Visible trailing button
                    const visibleEndBtn = document.createElement('button');
                    visibleEndBtn.id = 'visibleEndBtn';
                    visibleEndBtn.textContent = 'Visible End';
                    body.appendChild(visibleEndBtn);

                    return getModalFocusableElements(document.getElementById('auditModal'))
                        .map(el => el.id || el.className || el.tagName);
                }""")

                assert focusable_ids == ["modal-close", "A", "visibleEndBtn"]

                # Tab from modal-close -> A -> visibleEndBtn -> wraps to modal-close
                page.keyboard.press("Tab")
                assert page.evaluate("document.activeElement?.tagName === 'A'") is True

                page.keyboard.press("Tab")
                assert page.evaluate("document.activeElement?.id === 'visibleEndBtn'") is True

                page.keyboard.press("Tab")
                assert page.evaluate("document.activeElement?.classList.contains('modal-close')") is True

                # Shift+Tab from modal-close wraps back to visibleEndBtn
                page.keyboard.press("Shift+Tab")
                assert page.evaluate("document.activeElement?.id === 'visibleEndBtn'") is True
            finally:
                browser.close()
    finally:
        srv.shutdown()
        thread.join(timeout=5)
