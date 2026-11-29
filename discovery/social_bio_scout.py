"""Public Telegram Web-Preview (t.me/s/) & Link-in-Bio Resolver.

100% free & zero-login:
- Reads public Telegram channel previews (`https://t.me/s/<channel>`) for
  subscriber counts, channel description, @admin handles, emails, and external links.
- Resolves Link-in-Bio pages (linktr.ee, beacons.ai, stan.store, hoo.be) to
  extract business emails and cross-platform social URLs.
- Includes a polite rate-limiter (jittered delay) to avoid IP flagging.
"""
from __future__ import annotations

import random
import re
import time
import urllib.request
from dataclasses import dataclass, asdict
from typing import Dict, List
from bs4 import BeautifulSoup

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
HANDLE_RE = re.compile(r"@[A-Za-z0-9_]{4,32}")
LINK_IN_BIO_DOMAINS = ("linktr.ee", "beacons.ai", "stan.store", "hoo.be", "bio.link")


@dataclass
class SocialBioResult:
    source_url: str
    title: str
    description: str
    subscriber_hint: str
    emails: List[str]
    handles: List[str]
    social_links: List[str]

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


def polite_delay(min_s: float = 2.0, max_s: float = 4.0) -> None:
    """Polite jittered pause between public requests to prevent IP flagging."""
    time.sleep(random.uniform(min_s, max_s))


def parse_telegram_preview_html(html: str, channel: str) -> SocialBioResult:
    soup = BeautifulSoup(html or "", "html.parser")
    title_el = soup.select_one(".tgme_channel_info_header_title, meta[property='og:title']")
    title = title_el.get_text(" ", strip=True) if title_el and title_el.name != "meta" else (
        title_el.get("content", "") if title_el else channel
    )
    desc_el = soup.select_one(".tgme_channel_info_description, meta[property='og:description']")
    desc = desc_el.get_text(" ", strip=True) if desc_el and desc_el.name != "meta" else (
        desc_el.get("content", "") if desc_el else ""
    )
    sub_el = soup.select_one(".tgme_channel_info_counter .counter_value")
    subs = sub_el.get_text(" ", strip=True) if sub_el else ""

    full_text = f"{desc}\n" + "\n".join(
        m.get_text(" ", strip=True) for m in soup.select(".tgme_widget_message_text")[:10]
    )
    emails = list(dict.fromkeys(e.lower() for e in EMAIL_RE.findall(full_text)))
    handles = list(dict.fromkeys(HANDLE_RE.findall(full_text)))
    links = []
    for a in soup.select(".tgme_channel_info_description a[href], .tgme_widget_message_text a[href]"):
        href = (a.get("href") or "").strip()
        if href.startswith("http") and "t.me/" not in href.lower():
            if href not in links:
                links.append(href)

    return SocialBioResult(
        source_url=f"https://t.me/s/{channel.lstrip('@')}",
        title=title.strip(),
        description=desc.strip(),
        subscriber_hint=subs.strip(),
        emails=emails[:10],
        handles=handles[:15],
        social_links=links[:15],
    )


def parse_link_in_bio_html(html: str, source_url: str) -> SocialBioResult:
    soup = BeautifulSoup(html or "", "html.parser")
    title = (soup.title.get_text(" ", strip=True) if soup.title else "").strip()
    meta_desc = soup.select_one("meta[name='description'], meta[property='og:description']")
    desc = (meta_desc.get("content") or "").strip() if meta_desc else ""

    text = soup.get_text(" ", strip=True)
    emails = list(dict.fromkeys(e.lower() for e in EMAIL_RE.findall(text)))
    links: List[str] = []
    for a in soup.select("a[href]"):
        href = (a.get("href") or "").strip()
        if href.startswith("mailto:"):
            addr = href.replace("mailto:", "").split("?")[0].strip().lower()
            if addr and addr not in emails:
                emails.append(addr)
        elif href.startswith("http"):
            if href not in links:
                links.append(href)

    return SocialBioResult(
        source_url=source_url,
        title=title,
        description=desc,
        subscriber_hint="",
        emails=emails[:10],
        handles=[],
        social_links=links[:25],
    )


def fetch_telegram_channel(channel: str, timeout: float = 10.0) -> SocialBioResult:
    ch = channel.strip().lstrip("@").split("/")[-1]
    url = f"https://t.me/s/{ch}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126.0 Safari/537.36"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            html = resp.read(500_000).decode("utf-8", errors="ignore")
        return parse_telegram_preview_html(html, ch)
    except Exception:
        return SocialBioResult(url, ch, "", "", [], [], [])


def fetch_link_in_bio(url: str, timeout: float = 10.0) -> SocialBioResult:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126.0 Safari/537.36"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            html = resp.read(400_000).decode("utf-8", errors="ignore")
        return parse_link_in_bio_html(html, url)
    except Exception:
        return SocialBioResult(url, "", "", "", [], [], [])
