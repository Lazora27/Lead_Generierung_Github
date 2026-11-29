"""Website Health & Tech-Stack Auditor for DACH KMU Lead Qualification.

Checks existing business websites for redesign opportunities:
- HTTPS / SSL validity
- Mobile viewport meta tag
- Basic CMS/builder detection (WordPress, Wix, Jimdo, Squarespace, Shopware, Shopify)
- Impressum / Contact link presence & response latency
"""
from __future__ import annotations

import re
import time
import urllib.request
from dataclasses import dataclass, asdict
from typing import Dict, List


@dataclass
class WebsiteAuditResult:
    url: str
    reachable: bool
    uses_https: bool
    load_time_ms: int
    has_mobile_viewport: bool
    has_impressum: bool
    detected_tech: List[str]
    redesign_score: int  # 0..100 (higher = worse website = stronger sales pitch)
    issues: List[str]

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


TECH_SIGNATURES = {
    "WordPress": (r"wp-content|wp-includes",),
    "Wix": (r"wixstatic\.com|wix\.com",),
    "Jimdo": (r"jimdo\.com|jimstatic\.com",),
    "Squarespace": (r"squarespace\.com|sqsp\.net",),
    "Shopify": (r"cdn\.shopify\.com",),
    "Shopware": (r"shopware|sw-cms",),
    "Webflow": (r"webflow\.com|w-mod-js",),
    "jQuery (Legacy)": (r"jquery-1\.|jquery-2\.",),
}


def analyze_html_health(url: str, html: str, load_time_ms: int = 0) -> WebsiteAuditResult:
    low = (html or "").lower()
    uses_https = url.lower().startswith("https://")
    has_viewport = bool(re.search(r'<meta[^>]+name=["\']viewport["\']', low))
    has_impressum = "impressum" in low or "imprint" in low

    tech: List[str] = []
    for name, patterns in TECH_SIGNATURES.items():
        if any(re.search(p, low) for p in patterns):
            tech.append(name)

    issues: List[str] = []
    score = 0
    if not uses_https:
        issues.append("Kein HTTPS/SSL")
        score += 35
    if not has_viewport:
        issues.append("Nicht mobil-optimiert (kein Viewport)")
        score += 30
    if not has_impressum:
        issues.append("Kein erkennbares Impressum")
        score += 15
    if load_time_ms > 2500:
        issues.append(f"Langsame Ladezeit ({load_time_ms} ms)")
        score += 15
    if "jQuery (Legacy)" in tech or "Jimdo" in tech:
        issues.append("Veralteter Tech-Stack")
        score += 15

    return WebsiteAuditResult(
        url=url,
        reachable=True,
        uses_https=uses_https,
        load_time_ms=load_time_ms,
        has_mobile_viewport=has_viewport,
        has_impressum=has_impressum,
        detected_tech=tech,
        redesign_score=min(100, score),
        issues=issues,
    )


def audit_website(url: str, timeout: float = 8.0) -> WebsiteAuditResult:
    target = (url or "").strip()
    if not target:
        return WebsiteAuditResult("", False, False, 0, False, False, [], 100, ["Keine Website vorhanden"])
    if not target.startswith(("http://", "https://")):
        target = "https://" + target

    req = urllib.request.Request(
        target,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126.0 Safari/537.36"},
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            final_url = resp.geturl()
            html = resp.read(300_000).decode("utf-8", errors="ignore")
        ms = int((time.perf_counter() - t0) * 1000)
        return analyze_html_health(final_url, html, ms)
    except Exception:
        return WebsiteAuditResult(target, False, target.startswith("https://"), 0, False, False, [], 90, ["Website nicht erreichbar"])
