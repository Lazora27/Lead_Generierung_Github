"""Tests for LU13 improvements:
1. cli.cmd_serve() handling of non-standard server_factory / server_address semantics and cleanup
2. ui/dashboard.html non-blocking dataSourceHint when both /api/leads and ../data/leads.json fail
3. ui/dashboard.html differentiated non-blocking status hints in loadTelemetrySessions()
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

import cli


@pytest.mark.parametrize(
    "server_address,default_port,expected_port",
    [
        (("127.0.0.1", 9123), 8088, 9123),
        (("0.0.0.0", 9200), 0, 9200),
        (None, 8088, 8088),
        ("/tmp/dashboard.sock", 8088, 8088),
        (("127.0.0.1",), 8088, 8088),
        (("127.0.0.1", True), 8088, 8088),
        (("127.0.0.1", 0), 8088, 8088),
    ],
)
def test_cmd_serve_non_standard_server_address_semantics(
    monkeypatch, server_address, default_port, expected_port
):
    printed = []
    closed = []

    class NonStandardServer:
        def __init__(self, addr, handler_cls):
            self.bound_addr = addr
            self.handler_cls = handler_cls
            self.server_address = server_address

        def serve_forever(self):
            raise KeyboardInterrupt

        def server_close(self):
            closed.append(True)

    monkeypatch.setattr(cli, "cmd_export", lambda: None)
    monkeypatch.setattr(cli, "MasterLeadRepository", lambda: object())
    monkeypatch.setattr(cli, "LeadRepository", lambda: object())
    monkeypatch.setattr(cli.console, "print", lambda msg, *a, **kw: printed.append(str(msg)))

    cli.cmd_serve(port=default_port, open_browser=False, server_factory=NonStandardServer)

    assert any(f"http://127.0.0.1:{expected_port}/dashboard.html" in line for line in printed)
    assert closed == [True]


def test_cmd_serve_server_without_server_address_or_close(monkeypatch):
    printed = []
    served = []

    class MinimalServer:
        def __init__(self, addr, handler_cls):
            self.addr = addr

        def serve_forever(self):
            served.append(True)

    monkeypatch.setattr(cli, "cmd_export", lambda: None)
    monkeypatch.setattr(cli, "MasterLeadRepository", lambda: object())
    monkeypatch.setattr(cli, "LeadRepository", lambda: object())
    monkeypatch.setattr(cli.console, "print", lambda msg, *a, **kw: printed.append(str(msg)))

    cli.cmd_serve(port=8111, open_browser=False, server_factory=MinimalServer)

    assert served == [True]
    assert any("http://127.0.0.1:8111/dashboard.html" in line for line in printed)


def test_dashboard_html_differentiated_hints_and_data_source_fallback():
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js not available for JS DOM rendering check")

    dashboard_path = Path(__file__).resolve().parent.parent / "ui" / "dashboard.html"
    html = dashboard_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")

    data_hint_el = soup.find("div", id="dataSourceHint")
    assert data_hint_el is not None
    assert data_hint_el.get("role") == "status"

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

let sessionMode = '404';
let leadsMode = 'both_fail';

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
            if (sessionMode === '404') return {{ ok: false, status: 404, json: async () => ({{}}) }};
            if (sessionMode === '503') return {{ ok: false, status: 503, json: async () => ({{}}) }};
            if (sessionMode === 'bad_json') return {{ ok: true, status: 200, json: async () => {{ throw new SyntaxError('Unexpected token'); }} }};
            if (sessionMode === 'bad_format') return {{ ok: true, status: 200, json: async () => ({{}}) }};
            if (sessionMode === 'empty') return {{ ok: true, status: 200, json: async () => ({{ sessions: [] }}) }};
            if (sessionMode === 'network') throw new Error('offline');
            return {{ ok: true, status: 200, json: async () => ({{ sessions: ['s1'] }}) }};
        }}
        if (url === '/api/leads') {{
            if (leadsMode === 'both_fail' || leadsMode === 'bad_fallback_format') {{
                return {{ ok: false, status: 500, json: async () => ({{}}) }};
            }}
            return {{
                ok: true,
                status: 200,
                json: async () => ({{
                    leads: [{{
                        id: 10,
                        creator_name: 'Live API Lead',
                        platform: 'YOUTUBE',
                        business_email: 'api@example.com',
                        partnership_statement: 'Collab',
                        partnership_intent_score: 85,
                        legal_category: 'GREEN',
                    }}],
                }}),
            }};
        }}
        if (url === '../data/leads.json') {{
            if (leadsMode === 'both_fail') {{
                throw new Error('file missing');
            }}
            if (leadsMode === 'bad_fallback_format') {{
                return {{ ok: true, status: 200, json: async () => ({{ unexpected: true }}) }};
            }}
            return {{ ok: false, status: 404, json: async () => ({{}}) }};
        }}
        return {{ ok: false, status: 404, json: async () => ({{}}) }};
    }},
    console,
}};
vm.createContext(ctx);
vm.runInContext({json.dumps(script_text)}, ctx);

(async () => {{
    const sessionHints = {{}};
    for (const mode of ['404', '503', 'bad_json', 'bad_format', 'empty', 'network', 'ok']) {{
        sessionMode = mode;
        await ctx.loadTelemetrySessions();
        sessionHints[mode] = {{
            display: elements.telemetrySessionHint.style.display,
            text: elements.telemetrySessionHint.textContent,
        }};
    }}

    leadsMode = 'both_fail';
    await ctx.loadSampleData();
    const bothFailHint = {{
        display: elements.dataSourceHint.style.display,
        text: elements.dataSourceHint.textContent,
        total: elements['stat-total'].innerText,
    }};

    leadsMode = 'bad_fallback_format';
    await ctx.loadSampleData();
    const badFormatHint = {{
        display: elements.dataSourceHint.style.display,
        text: elements.dataSourceHint.textContent,
        total: elements['stat-total'].innerText,
    }};

    leadsMode = 'api_ok';
    await ctx.loadSampleData();
    const apiOkHint = {{
        display: elements.dataSourceHint.style.display,
        text: elements.dataSourceHint.textContent,
        total: elements['stat-total'].innerText,
    }};

    console.log(JSON.stringify({{ sessionHints, bothFailHint, badFormatHint, apiOkHint }}));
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

    hints = res["sessionHints"]
    assert hints["404"]["display"] == "inline" and "404" in hints["404"]["text"]
    assert hints["503"]["display"] == "inline" and "503" in hints["503"]["text"]
    assert hints["bad_json"]["display"] == "inline" and "JSON-Fehler" in hints["bad_json"]["text"]
    assert hints["bad_format"]["display"] == "inline" and "Format" in hints["bad_format"]["text"]
    assert hints["empty"]["display"] == "inline" and "Keine Discovery-Sessions" in hints["empty"]["text"]
    assert hints["network"]["display"] == "inline" and "Offline-Modus" in hints["network"]["text"]
    assert hints["ok"]["display"] == "none" and hints["ok"]["text"] == ""

    assert res["bothFailHint"]["display"] == "block"
    assert "/api/leads: HTTP 500" in res["bothFailHint"]["text"]
    assert "leads.json: Netzwerkfehler" in res["bothFailHint"]["text"]
    assert "Demodaten" in res["bothFailHint"]["text"]
    assert int(res["bothFailHint"]["total"]) > 0

    assert res["badFormatHint"]["display"] == "block"
    assert "leads.json: ungültiges Format" in res["badFormatHint"]["text"]

    assert res["apiOkHint"]["display"] == "none"
    assert res["apiOkHint"]["text"] == ""
    assert res["apiOkHint"]["total"] == 1
