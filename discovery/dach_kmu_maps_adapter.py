"""DACH KMU Google Maps Discovery Adapter (Playwright-based).

Targets local businesses/freelancers in DACH by category & city (e.g. Musiker,
Sportler, Gaertner, Handwerker) and flags businesses with NO website (`has_website=False`)
for website-development outreach.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List, Optional


@dataclass
class DachKmuLead:
    name: str
    category: str
    city: str
    rating: Optional[float]
    review_count: int
    phone: str
    address: str
    website: str
    has_website: bool
    maps_url: str

    def to_dict(self) -> dict:
        return asdict(self)


def _parse_rating_reviews(text: str) -> tuple[Optional[float], int]:
    m = re.search(r"(\d[.,]\d)\s*\((\d[\d.,]*)\)", text or "")
    if not m:
        return None, 0
    rating = float(m.group(1).replace(",", "."))
    reviews = int(re.sub(r"[^\d]", "", m.group(2)) or 0)
    return rating, reviews


def scrape_google_maps_kmu(
    category: str,
    city: str,
    max_results: int = 25,
    only_without_website: bool = True,
    headless: bool = True,
) -> List[DachKmuLead]:
    """Search Google Maps for `<category> in <city>` using Playwright."""
    from playwright.sync_api import sync_playwright

    query = f"{category} {city}".strip()
    url = f"https://www.google.com/maps/search/{query.replace(' ', '+')}?hl=de"
    leads: List[DachKmuLead] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        ctx = browser.new_context(locale="de-DE", viewport={"width": 1280, "height": 900})
        page = ctx.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=30000)

        # Accept Google consent banner if present
        for btn_text in ("Alle akzeptieren", "Accept all"):
            try:
                btn = page.get_by_role("button", name=btn_text)
                if btn.count() > 0:
                    btn.first.click(timeout=3000)
                    break
            except Exception:
                pass

        page.wait_for_timeout(2500)
        cards = page.locator("div[role='article']")
        seen = set()

        for _ in range(6):
            if cards.count() >= max_results:
                break
            try:
                feed = page.locator("div[role='feed']")
                if feed.count() > 0:
                    feed.first.evaluate("el => el.scrollBy(0, 1200)")
            except Exception:
                pass
            page.wait_for_timeout(1200)

        total = min(cards.count(), max_results)
        for i in range(total):
            card = cards.nth(i)
            try:
                name = (card.get_attribute("aria-label") or "").strip()
                if not name or name in seen:
                    continue
                seen.add(name)
                card_text = card.inner_text(timeout=2000)
                rating, rev_cnt = _parse_rating_reviews(card_text)

                website = ""
                for a_idx in range(card.locator("a").count()):
                    href = card.locator("a").nth(a_idx).get_attribute("href") or ""
                    if href.startswith("http") and "google.com/maps" not in href:
                        website = href
                        break

                has_website = bool(website)
                if only_without_website and has_website:
                    continue

                phone_m = re.search(r"(?:\+49|\+43|\+41|0)[0-9\s/\-]{6,18}[0-9]", card_text)
                phone = phone_m.group(0).strip() if phone_m else ""
                maps_link = ""
                first_a = card.locator("a").first
                if first_a.count() > 0:
                    maps_link = first_a.get_attribute("href") or ""

                leads.append(DachKmuLead(
                    name=name,
                    category=category,
                    city=city,
                    rating=rating,
                    review_count=rev_cnt,
                    phone=phone,
                    address="",
                    website=website,
                    has_website=has_website,
                    maps_url=maps_link,
                ))
            except Exception:
                continue

        browser.close()
    return leads


def export_kmu_leads_json(leads: List[DachKmuLead], out_path: str | Path) -> Path:
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps([l.to_dict() for l in leads], ensure_ascii=False, indent=2), encoding="utf-8")
    return p
