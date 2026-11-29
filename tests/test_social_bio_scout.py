import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from discovery.social_bio_scout import parse_telegram_preview_html, parse_link_in_bio_html


def test_parse_telegram_preview_html():
    html = """
    <html><body>
      <div class="tgme_channel_info_header_title">Quant Trading Signals</div>
      <div class="tgme_channel_info_counter"><span class="counter_value">14.2K</span></div>
      <div class="tgme_channel_info_description">
        Daily market setups. Partnerships: @quant_admin or team@quant-signals.de
        <a href="https://linktr.ee/quantsignals">Links</a>
      </div>
    </body></html>
    """
    res = parse_telegram_preview_html(html, "quantsignals")
    assert res.title == "Quant Trading Signals"
    assert res.subscriber_hint == "14.2K"
    assert "team@quant-signals.de" in res.emails
    assert "@quant_admin" in res.handles
    assert "https://linktr.ee/quantsignals" in res.social_links


def test_parse_link_in_bio_html():
    html = """
    <html><head><title>TraderMax | Linktree</title></head><body>
      <a href="mailto:collab@tradermax.io">Business</a>
      <a href="https://instagram.com/tradermax">Instagram</a>
      <a href="https://t.me/tradermax_ch">Telegram</a>
    </body></html>
    """
    res = parse_link_in_bio_html(html, "https://linktr.ee/tradermax")
    assert "collab@tradermax.io" in res.emails
    assert "https://instagram.com/tradermax" in res.social_links
    assert "https://t.me/tradermax_ch" in res.social_links
