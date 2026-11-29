"""Second DACH KMU Discovery Source: Gelbe Seiten (DE) & Herold.at (AT).

Serves as a 100% free fallback when Google Maps rate-limits or throttles.
Extracts business name, phone, website presence (`has_website`), and address.
"""
from __future__ import annotations

import re
import urllib.parse
import urllib.request
from dataclasses import dataclass, asdict
from typing import List
from bs4 import BeautifulSoup


@dataclass
class DirectoryLead:
    source: str
    name: str
    category: str
    city: str
    phone: str
    website: str
    has_website: bool

    def to_dict(self) -> dict:
        return asdict(self)


def parse_gelbe_seiten_html(html: str, category: str, city: str) -> List[DirectoryLead]:
    """Parse Gelbe Seiten search result HTML into structured leads."""
    soup = BeautifulSoup(html or "", "html.parser")
    leads: List[DirectoryLead] = []
    for art in soup.select("article.mod-Treffer, article[data-realid]"):
        name_el = art.select_one("h2, .mod-Treffer__name")
        name = name_el.get_text(" ", strip=True) if name_el else ""
        if not name:
            continue
        phone_el = art.select_one("a[href^='tel:'], .mod-TelefonnummerKompakt__phoneNumber")
        phone = phone_el.get_text(" ", strip=True) if phone_el else ""
        web_el = art.select_one("a[data-role='website'], a.contains-icon-homepage")
        website = (web_el.get("href") or "").strip() if web_el else ""
        leads.append(DirectoryLead(
            source="gelbeseiten.de",
            name=name,
            category=category,
            city=city,
            phone=phone,
            website=website,
            has_website=bool(website),
        ))
    return leads


def parse_herold_html(html: str, category: str, city: str) -> List[DirectoryLead]:
    """Parse Herold.at search result HTML into structured leads."""
    soup = BeautifulSoup(html or "", "html.parser")
    leads: List[DirectoryLead] = []
    for card in soup.select("[data-testid='result-item'], .result-item, article"):
        h = card.select_one("h2, h3")
        name = h.get_text(" ", strip=True) if h else ""
        if not name:
            continue
        phone_el = card.select_one("a[href^='tel:']")
        phone = phone_el.get_text(" ", strip=True) if phone_el else ""
        website = ""
        for a in card.select("a[href^='http']"):
            href = a.get("href") or ""
            if "herold.at" not in href.lower():
                website = href.strip()
                break
        leads.append(DirectoryLead(
            source="herold.at",
            name=name,
            category=category,
            city=city,
            phone=phone,
            website=website,
            has_website=bool(website),
        ))
    return leads


def search_dach_directory(category: str, city: str, country: str = "DE", only_without_website: bool = True) -> List[DirectoryLead]:
    """Query Gelbe Seiten (DE) or Herold.at (AT) with graceful error handling."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126.0 Safari/537.36",
        "Accept-Language": "de-DE,de;q=0.9",
    }
    if country.upper() == "AT":
        url = f"https://www.herold.at/gelbe-seiten/{urllib.parse.quote(city)}/was_{urllib.parse.quote(category)}/"
        parser = parse_herold_html
    else:
        url = f"https://www.gelbeseiten.de/suche/{urllib.parse.quote(category)}/{urllib.parse.quote(city)}"
        parser = parse_gelbe_seiten_html

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            html = resp.read(500_000).decode("utf-8", errors="ignore")
        leads = parser(html, category, city)
        if only_without_website:
            leads = [l for l in leads if not l.has_website]
        return leads
    except Exception:
        return []
