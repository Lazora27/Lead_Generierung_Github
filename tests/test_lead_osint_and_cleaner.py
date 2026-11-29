import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from intelligence.html_cleaner import html_to_clean_markdown, discover_contact_subpages, stealth_context_options
from intelligence.social_osint import sanitize_handle
from intelligence.outreach_sequencer import (
    build_kmu_website_draft,
    build_creator_partner_draft,
    plan_daily_throttle,
)


def test_html_cleaner_and_subpage_discovery():
    html = """
    <html><body>
      <script>console.log('noise')</script>
      <h1>Gartenbau Weber</h1>
      <p>Ihr Partner in Wien.</p>
      <a href="/impressum">Impressum</a>
      <a href="https://extern.example/kontakt">Extern</a>
      <a href="mailto:office@gartenbau-weber.at">Mail</a>
    </body></html>
    """
    md = html_to_clean_markdown(html)
    assert "# Gartenbau Weber" in md
    assert "noise" not in md
    assert "mailto:office@gartenbau-weber.at" in md

    subs = discover_contact_subpages(html, "https://gartenbau-weber.at/")
    assert "https://gartenbau-weber.at/impressum" in subs
    assert all("extern.example" not in u for u in subs)
    assert stealth_context_options()["locale"] == "de-DE"


def test_sanitize_handle():
    assert sanitize_handle("@Lazora_FX!") == "Lazora_FX"


def test_outreach_drafts_and_throttling():
    d1 = build_kmu_website_draft("Musikschule Klang", "Musiker", "Graz")
    assert d1.spam_clean and d1.has_opt_out
    d2 = build_creator_partner_draft("AlphaTrader")
    assert d2.spam_clean and d2.has_opt_out

    sched = plan_daily_throttle(80, max_per_day=35)
    assert sched == [{"day": 1, "count": 35}, {"day": 2, "count": 35}, {"day": 3, "count": 10}]
