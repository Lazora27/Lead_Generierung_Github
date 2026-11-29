import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from intelligence.website_auditor import analyze_html_health


def test_website_auditor_flags_legacy_and_missing_https():
    html = "<html><head><title>Alt</title></head><body><script src='jquery-1.12.4.min.js'></script>Willkommen</body></html>"
    res = analyze_html_health("http://beispiel-gaertner.de", html, load_time_ms=3200)
    assert not res.uses_https
    assert not res.has_mobile_viewport
    assert not res.has_impressum
    assert "jQuery (Legacy)" in res.detected_tech
    assert res.redesign_score >= 75


def test_website_auditor_clean_modern_site():
    html = "<html><head><meta name='viewport' content='width=device-width'></head><body><a href='/impressum'>Impressum</a></body></html>"
    res = analyze_html_health("https://modern-studio.at", html, load_time_ms=350)
    assert res.uses_https
    assert res.has_mobile_viewport
    assert res.has_impressum
    assert res.redesign_score == 0
