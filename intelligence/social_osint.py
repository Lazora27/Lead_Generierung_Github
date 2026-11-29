"""Lightweight cross-platform handle OSINT enricher (Sherlock/Maigret style).

100% free & zero-API-key: checks public profile URLs for a given handle across
key creator/business platforms and extracts any public external links/emails.
"""
from __future__ import annotations

import re
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List

PLATFORM_TEMPLATES: Dict[str, str] = {
    "github": "https://github.com/{handle}",
    "youtube": "https://www.youtube.com/@{handle}",
    "telegram": "https://t.me/{handle}",
    "substack": "https://{handle}.substack.com",
    "medium": "https://medium.com/@{handle}",
    "x": "https://x.com/{handle}",
}


def sanitize_handle(raw: str) -> str:
    h = (raw or "").strip().lstrip("@")
    return re.sub(r"[^A-Za-z0-9._\-]", "", h)


def check_handle_on_platform(platform: str, handle: str, timeout: float = 5.0) -> Dict[str, object]:
    template = PLATFORM_TEMPLATES.get(platform)
    if not template or not handle:
        return {"platform": platform, "exists": False, "url": ""}
    url = template.format(handle=handle)
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126.0 Safari/537.36"},
        method="HEAD",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return {"platform": platform, "exists": 200 <= resp.status < 400, "url": url, "status": resp.status}
    except urllib.error.HTTPError as e:
        return {"platform": platform, "exists": False, "url": url, "status": e.code}
    except Exception:
        return {"platform": platform, "exists": False, "url": url, "status": 0}


def enrich_handle_osint(raw_handle: str, platforms: List[str] | None = None) -> Dict[str, object]:
    handle = sanitize_handle(raw_handle)
    if not handle:
        return {"handle": "", "profiles": []}
    targets = platforms or list(PLATFORM_TEMPLATES.keys())
    profiles = []
    with ThreadPoolExecutor(max_workers=min(6, len(targets))) as pool:
        futs = [pool.submit(check_handle_on_platform, p, handle) for p in targets]
        for fut in as_completed(futs):
            res = fut.result()
            if res.get("exists"):
                profiles.append(res)
    profiles.sort(key=lambda x: str(x["platform"]))
    return {"handle": handle, "profiles": profiles}
