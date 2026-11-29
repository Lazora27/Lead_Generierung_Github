"""P0 Security Guardrails for Lead Generation & Scraping.

Provides:
1. SSRF protection (`is_safe_public_url`) blocking localhost, private RFC1918,
   link-local / cloud metadata IPs (169.254.169.254), and non-HTTP(S) schemes.
2. Prompt-injection sanitization (`sanitize_untrusted_text`) for webpage/bio text
   before passing content to any LLM.
3. CSV formula injection neutralization (`sanitize_csv_cell`) for safe exports.
"""
from __future__ import annotations

import ipaddress
import re
import socket
from typing import Any, Tuple
from urllib.parse import urlparse

_ALLOWED_SCHEMES = {"http", "https"}
_BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata.google.internal",
    "metadata",
}

_INJECTION_PATTERNS = [
    re.compile(r"(?i)\bignore\s+(all\s+)?(previous|prior|above)\s+instructions?\b"),
    re.compile(r"(?i)\bdisregard\s+(all\s+)?(previous|prior|above)\b"),
    re.compile(r"(?i)\byou\s+are\s+now\b"),
    re.compile(r"(?i)^\s*(system|assistant|developer)\s*:", re.MULTILINE),
    re.compile(r"(?i)<\s*/?\s*(system|instruction|prompt)\s*>"),
]

_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _is_disallowed_ip(ip_obj: ipaddress._BaseAddress) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def is_safe_public_url(url: str, resolve_dns: bool = False) -> Tuple[bool, str]:
    """Validate that a URL is HTTP(S) and does not target internal/metadata networks."""
    if not url or not isinstance(url, str):
        return False, "empty_or_invalid_url"

    raw = url.strip()
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in _ALLOWED_SCHEMES:
        return False, f"disallowed_scheme:{parsed.scheme}"

    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "missing_hostname"

    if host in _BLOCKED_HOSTNAMES or host.endswith(".local") or host.endswith(".internal"):
        return False, f"blocked_hostname:{host}"

    # Direct IP literal check
    try:
        ip_obj = ipaddress.ip_address(host)
        if _is_disallowed_ip(ip_obj):
            return False, f"disallowed_ip:{ip_obj}"
        return True, "ok"
    except ValueError:
        pass

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, None)
            for info in infos:
                addr = info[4][0]
                ip_obj = ipaddress.ip_address(addr.split("%")[0])
                if _is_disallowed_ip(ip_obj):
                    return False, f"disallowed_resolved_ip:{ip_obj}"
        except OSError:
            return False, f"dns_resolution_failed:{host}"

    return True, "ok"


def sanitize_untrusted_text(text: str, max_chars: int = 6000) -> str:
    """Clean control characters and neutralize common prompt-injection directives."""
    if not text:
        return ""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", str(text))
    for pattern in _INJECTION_PATTERNS:
        cleaned = pattern.sub("[FILTERED_DIRECTIVE]", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    return cleaned[:max_chars]


def sanitize_csv_cell(value: Any) -> str:
    """Neutralize Excel/CSV formula injection (=, +, -, @, tab, CR)."""
    if value is None:
        return ""
    text = str(value)
    if text.startswith(_CSV_FORMULA_PREFIXES):
        return "'" + text
    return text
