"""Clean HTML-to-Markdown converter & Impressum/Contact subpage discoverer.

Inspired by Firecrawl & Crawl4AI: strips boilerplate (scripts, styles, nav,
footers) so LLM extractors and regex parsers receive clean signal, and discovers
high-value subpages (/impressum, /kontakt, /partner, /affiliate).
"""
from __future__ import annotations

import re
import urllib.parse
from typing import Dict, List
from bs4 import BeautifulSoup

HIGH_VALUE_PATHS = (
    "impressum", "imprint", "kontakt", "contact", "about", "ueber-uns",
    "uber-uns", "partner", "affiliate", "kooperation", "collaboration", "team",
)


def html_to_clean_markdown(html: str, max_chars: int = 12000) -> str:
    """Convert raw HTML into compact, LLM-ready Markdown/text."""
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "iframe"]):
        tag.decompose()

    lines: List[str] = []
    for el in soup.find_all(["h1", "h2", "h3", "p", "li", "a"]):
        text = re.sub(r"\s+", " ", el.get_text(" ", strip=True))
        if not text:
            continue
        if el.name == "h1":
            lines.append(f"# {text}")
        elif el.name == "h2":
            lines.append(f"## {text}")
        elif el.name == "h3":
            lines.append(f"### {text}")
        elif el.name == "a":
            href = el.get("href") or ""
            if href.startswith("mailto:") or href.startswith("tel:"):
                lines.append(f"- {text} ({href})")
        else:
            lines.append(text)

    # Deduplicate consecutive identical lines while preserving order
    deduped: List[str] = []
    prev = None
    for ln in lines:
        if ln != prev:
            deduped.append(ln)
            prev = ln
    return "\n".join(deduped)[:max_chars]


def discover_contact_subpages(html: str, base_url: str) -> List[str]:
    """Find likely Impressum / Contact / Partner URLs on the same domain."""
    if not html or not base_url:
        return []
    soup = BeautifulSoup(html, "html.parser")
    base_host = urllib.parse.urlparse(base_url).netloc.lower().lstrip("www.")
    found: List[str] = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        abs_url = urllib.parse.urljoin(base_url, href)
        parsed = urllib.parse.urlparse(abs_url)
        host = parsed.netloc.lower().lstrip("www.")
        if host != base_host:
            continue
        path_low = (parsed.path + " " + a.get_text(" ", strip=True)).lower()
        if any(k in path_low for k in HIGH_VALUE_PATHS):
            clean_url = parsed._replace(fragment="").geturl()
            if clean_url not in found:
                found.append(clean_url)
    return found[:10]


def stealth_context_options(locale: str = "de-DE") -> Dict[str, object]:
    """Return hardened Playwright browser context options (CloakBrowser/Stealth style)."""
    return {
        "locale": locale,
        "viewport": {"width": 1366, "height": 900},
        "user_agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        ),
        "extra_http_headers": {
            "Accept-Language": "de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7",
        },
    }
