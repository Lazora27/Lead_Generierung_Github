"""Multi-layer email verification and DACH pattern discovery.

Combines syntax/disposable filtering, DNS-over-HTTPS (MX, SPF, DMARC),
and optional SMTP RCPT TO handshake (gracefully falling back when port 25
is blocked on cloud VMs).
"""
from __future__ import annotations

import json
import re
import smtplib
import socket
import urllib.parse
import urllib.request
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
DISPOSABLE_DOMAINS = {
    "mailinator.com", "guerrillamail.com", "10minutemail.com", "temp-mail.org",
    "yopmail.com", "trashmail.com", "throwawaymail.com", "tempmail.com",
}


@dataclass
class EmailVerificationResult:
    email: str
    syntax_valid: bool
    disposable: bool
    has_mx: bool
    mx_hosts: List[str]
    has_spf: bool
    has_dmarc: bool
    smtp_status: str  # "valid", "invalid", "catch_all_or_unknown", "port25_blocked", "skipped"
    deliverability_score: int  # 0..100

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


def _doh_txt_or_mx(name: str, rtype: str, timeout: float = 4.0) -> List[str]:
    """Query Cloudflare DNS-over-HTTPS so MX/TXT lookups work everywhere."""
    url = f"https://cloudflare-dns.com/dns-query?name={urllib.parse.quote(name)}&type={rtype}"
    req = urllib.request.Request(url, headers={"Accept": "application/dns-json", "User-Agent": "LazoraLeadEngine/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        answers = payload.get("Answer") or []
        return [str(a.get("data", "")).strip() for a in answers if a.get("data")]
    except Exception:
        return []


def lookup_mx_hosts(domain: str) -> List[str]:
    records = _doh_txt_or_mx(domain, "MX")
    hosts: List[tuple[int, str]] = []
    for rec in records:
        parts = rec.split()
        if len(parts) >= 2:
            try:
                prio = int(parts[0])
            except ValueError:
                prio = 99
            host = parts[-1].rstrip(".")
            hosts.append((prio, host))
        elif rec:
            hosts.append((50, rec.rstrip(".")))
    hosts.sort(key=lambda x: x[0])
    return [h for _, h in hosts]


def check_spf_dmarc(domain: str) -> tuple[bool, bool]:
    txt_records = _doh_txt_or_mx(domain, "TXT")
    has_spf = any("v=spf1" in r.lower() for r in txt_records)
    dmarc_records = _doh_txt_or_mx(f"_dmarc.{domain}", "TXT")
    has_dmarc = any("v=dmarc1" in r.lower() for r in dmarc_records)
    return has_spf, has_dmarc


def _smtp_rcpt_probe(email: str, mx_host: str, sender: str = "verify@lazora-affiliate.com", timeout: float = 5.0) -> str:
    try:
        with smtplib.SMTP(mx_host, 25, timeout=timeout) as server:
            server.ehlo_or_helo_if_needed()
            server.mail(sender)
            code, _ = server.rcpt(email)
            if code in (250, 251):
                return "valid"
            if code in (550, 551, 553):
                return "invalid"
            return "catch_all_or_unknown"
    except (socket.timeout, ConnectionRefusedError, OSError):
        return "port25_blocked"
    except Exception:
        return "catch_all_or_unknown"


def verify_email(email: str, probe_smtp: bool = False) -> EmailVerificationResult:
    email_clean = (email or "").strip().lower()
    syntax_valid = bool(EMAIL_RE.match(email_clean))
    if not syntax_valid:
        return EmailVerificationResult(email_clean, False, False, False, [], False, False, "skipped", 0)

    domain = email_clean.split("@", 1)[1]
    disposable = domain in DISPOSABLE_DOMAINS
    if disposable:
        return EmailVerificationResult(email_clean, True, True, False, [], False, False, "skipped", 5)

    mx_hosts = lookup_mx_hosts(domain)
    has_mx = len(mx_hosts) > 0
    has_spf, has_dmarc = check_spf_dmarc(domain)

    smtp_status = "skipped"
    if probe_smtp and mx_hosts:
        smtp_status = _smtp_rcpt_probe(email_clean, mx_hosts[0])

    score = 20  # valid syntax, non-disposable
    if has_mx:
        score += 45
    if has_spf:
        score += 15
    if has_dmarc:
        score += 10
    if smtp_status == "valid":
        score = min(100, score + 10)
    elif smtp_status == "invalid":
        score = 10

    return EmailVerificationResult(
        email=email_clean,
        syntax_valid=True,
        disposable=False,
        has_mx=has_mx,
        mx_hosts=mx_hosts,
        has_spf=has_spf,
        has_dmarc=has_dmarc,
        smtp_status=smtp_status,
        deliverability_score=score,
    )


def generate_dach_candidates(domain: str, first_name: Optional[str] = None, last_name: Optional[str] = None) -> List[str]:
    """Generate common DACH business email patterns for a domain."""
    dom = (domain or "").strip().lower().lstrip("www.")
    if not dom or "." not in dom:
        return []
    candidates = [f"info@{dom}", f"kontakt@{dom}", f"office@{dom}", f"service@{dom}"]
    fn = re.sub(r"[^a-z]", "", (first_name or "").lower())
    ln = re.sub(r"[^a-z]", "", (last_name or "").lower())
    if fn and ln:
        candidates = [
            f"{fn}.{ln}@{dom}",
            f"{ln}@{dom}",
            f"{fn[0]}.{ln}@{dom}",
            f"{fn}@{dom}",
        ] + candidates
    elif ln:
        candidates = [f"{ln}@{dom}"] + candidates
    return list(dict.fromkeys(candidates))
