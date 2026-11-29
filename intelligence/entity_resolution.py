"""Cross-Platform Entity Resolution Engine (`global_creator_id`).

Links multiple platform records (YouTube, Instagram, Telegram, Website,
Link-in-Bio, X, Podcast) into one canonical creator entity using weighted
identity signals while preventing false merges on weak signals alone.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set
from urllib.parse import urlparse


def normalize_domain(url: Optional[str]) -> str:
    if not url:
        return ""
    raw = url.strip().lower()
    if "://" not in raw:
        raw = "https://" + raw
    host = (urlparse(raw).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def normalize_handle(handle: Optional[str]) -> str:
    if not handle:
        return ""
    cleaned = handle.strip().lower().lstrip("@")
    return re.sub(r"[^a-z0-9_]", "", cleaned)


def normalize_email(email: Optional[str]) -> str:
    if not email or "@" not in email:
        return ""
    return email.strip().lower()


@dataclass
class PlatformRecord:
    platform: str
    account_id: str
    handle: str = ""
    display_name: str = ""
    email: str = ""
    website: str = ""
    linked_urls: List[str] = field(default_factory=list)


@dataclass
class ResolvedCreatorEntity:
    global_creator_id: str
    canonical_name: str
    platform_accounts: List[PlatformRecord] = field(default_factory=list)
    emails: Set[str] = field(default_factory=set)
    domains: Set[str] = field(default_factory=set)
    handles: Set[str] = field(default_factory=set)
    linked_urls: Set[str] = field(default_factory=set)
    merge_confidence: float = 1.0


def _make_creator_id(seed: str) -> str:
    digest = hashlib.sha1(seed.encode("utf-8")).hexdigest()[:12]
    return f"cr_{digest}"


def _match_score(a: ResolvedCreatorEntity, b: PlatformRecord) -> float:
    """Compute identity match score between an existing entity and a candidate record."""
    score = 0.0
    b_email = normalize_email(b.email)
    b_domain = normalize_domain(b.website)
    b_handle = normalize_handle(b.handle)
    b_links = {u.strip().lower().rstrip("/") for u in b.linked_urls if u}

    if b_email and b_email in a.emails:
        score += 0.85
    if b_domain and b_domain in a.domains:
        score += 0.80
    # Mutual / explicit cross-link
    if b_links and (b_links & a.linked_urls):
        score += 0.90
    if b_handle and b_handle in a.handles:
        # Handle alone is 0.45 (below 0.70 threshold) so weak handle-only collisions don't merge!
        score += 0.45

    return min(1.0, score)


def resolve_entities(records: List[PlatformRecord], merge_threshold: float = 0.70) -> List[ResolvedCreatorEntity]:
    """Cluster platform records into canonical creator entities without false merges."""
    entities: List[ResolvedCreatorEntity] = []

    for rec in records:
        rec_email = normalize_email(rec.email)
        rec_domain = normalize_domain(rec.website)
        rec_handle = normalize_handle(rec.handle)
        rec_links = {u.strip().lower().rstrip("/") for u in rec.linked_urls if u}

        best_entity: Optional[ResolvedCreatorEntity] = None
        best_score = 0.0
        for ent in entities:
            s = _match_score(ent, rec)
            if s > best_score:
                best_score = s
                best_entity = ent

        if best_entity is not None and best_score >= merge_threshold:
            best_entity.platform_accounts.append(rec)
            if rec_email:
                best_entity.emails.add(rec_email)
            if rec_domain:
                best_entity.domains.add(rec_domain)
            if rec_handle:
                best_entity.handles.add(rec_handle)
            best_entity.linked_urls.update(rec_links)
            best_entity.merge_confidence = min(best_entity.merge_confidence, best_score)
            if not best_entity.canonical_name and rec.display_name:
                best_entity.canonical_name = rec.display_name
        else:
            seed = rec_email or rec_domain or f"{rec.platform}:{rec.account_id}:{rec_handle}"
            ent = ResolvedCreatorEntity(
                global_creator_id=_make_creator_id(seed),
                canonical_name=rec.display_name or rec.handle or rec.account_id,
                platform_accounts=[rec],
                emails={rec_email} if rec_email else set(),
                domains={rec_domain} if rec_domain else set(),
                handles={rec_handle} if rec_handle else set(),
                linked_urls=rec_links,
                merge_confidence=1.0,
            )
            entities.append(ent)

    return entities
