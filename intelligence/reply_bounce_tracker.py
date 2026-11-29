"""IMAP Reply, Bounce & UWG Opt-Out Classifier (read-only safe).

Connects to an IMAP inbox (or classifies raw email subjects/bodies offline)
to detect:
- bounce (mailer-daemon / 550 / undeliverable)
- opt_out (UWG § 7: abmelden / bitte keine mails / stop / unsubscribe)
- positive_reply / reply
"""
from __future__ import annotations

import email
import imaplib
import re
from dataclasses import dataclass, asdict
from email.header import decode_header
from typing import Dict, List

BOUNCE_PATTERNS = (
    "undeliverable", "delivery status notification", "mailer-daemon",
    "550 5.1.1", "user unknown", "mailbox unavailable", "returned mail",
)
OPTOUT_PATTERNS = (
    "abmelden", "keine weiteren", "nicht mehr kontaktieren", "aus dem verteiler",
    "unsubscribe", "opt out", "opt-out", "stop emailing", "löschen sie meine",
)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


@dataclass
class InboxSignal:
    sender: str
    subject: str
    category: str  # "bounce" | "opt_out" | "reply"
    affected_emails: List[str]

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


def classify_message(sender: str, subject: str, body: str) -> InboxSignal:
    text = f"{sender}\n{subject}\n{body}".lower()
    emails = list(dict.fromkeys(e.lower() for e in EMAIL_RE.findall(f"{subject}\n{body}")))
    if any(p in text for p in BOUNCE_PATTERNS):
        cat = "bounce"
    elif any(p in text for p in OPTOUT_PATTERNS):
        cat = "opt_out"
    else:
        cat = "reply"
    return InboxSignal(sender=sender, subject=subject, category=cat, affected_emails=emails[:5])


def _decode_hdr(val: str | None) -> str:
    if not val:
        return ""
    parts = decode_header(val)
    out = []
    for chunk, enc in parts:
        if isinstance(chunk, bytes):
            out.append(chunk.decode(enc or "utf-8", errors="ignore"))
        else:
            out.append(chunk)
    return "".join(out)


def scan_imap_inbox(
    host: str,
    username: str,
    password: str,
    folder: str = "INBOX",
    limit: int = 30,
) -> List[InboxSignal]:
    """Read-only IMAP scan of recent messages for bounces and opt-outs."""
    signals: List[InboxSignal] = []
    with imaplib.IMAP4_SSL(host) as mail:
        mail.login(username, password)
        mail.select(folder, readonly=True)
        _, msg_nums = mail.search(None, "ALL")
        ids = (msg_nums[0] or b"").split()[-limit:]
        for mid in reversed(ids):
            _, data = mail.fetch(mid, "(RFC822)")
            if not data or not isinstance(data[0], tuple):
                continue
            msg = email.message_from_bytes(data[0][1])
            sender = _decode_hdr(msg.get("From"))
            subj = _decode_hdr(msg.get("Subject"))
            body = ""
            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_type() == "text/plain":
                        payload = part.get_payload(decode=True) or b""
                        body += payload.decode(part.get_content_charset() or "utf-8", errors="ignore")
            else:
                payload = msg.get_payload(decode=True) or b""
                body = payload.decode(msg.get_content_charset() or "utf-8", errors="ignore")
            signals.append(classify_message(sender, subj, body[:3000]))
    return signals
