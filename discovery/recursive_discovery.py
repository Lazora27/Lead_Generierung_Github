"""
Recursive Creator Discovery & Network Expansion Engine.
Discovers and traverses cross-platform creator networks, connected communities,
interview partners, and linked distribution channels with bounded recursion.
"""
import re
import json
import logging
from typing import List, Dict, Any, Optional, Set, Tuple
from urllib.parse import urlparse

from core.models_master import (
    FullCreatorProfileBundle,
    CreatorNetworkEdgeRecord,
    PlatformAccountRecord,
    PlatformType,
    DataQualityStatus
)
from database.storage_master import MasterLeadRepository

logger = logging.getLogger("RecursiveDiscovery")


# Regular expressions for social and community profile links
NETWORK_URL_PATTERNS = {
    "TELEGRAM": re.compile(r'https?://(?:www\.)?(?:t\.me|telegram\.me)/(?:s/)?([a-zA-Z0-9_]{4,})', re.IGNORECASE),
    "DISCORD": re.compile(r'https?://(?:www\.)?(?:discord\.(?:gg|com/invite))/([a-zA-Z0-9_-]+)', re.IGNORECASE),
    "TWITTER_X": re.compile(r'https?://(?:www\.)?(?:twitter\.com|x\.com)/([a-zA-Z0-9_]{1,20})(?!\/(?:status|hashtag))', re.IGNORECASE),
    "INSTAGRAM": re.compile(r'https?://(?:www\.)?instagram\.com/([a-zA-Z0-9_.]+)(?!\/(?:p|reel))', re.IGNORECASE),
    "TIKTOK": re.compile(r'https?://(?:www\.)?tiktok\.com/@([a-zA-Z0-9_.]+)', re.IGNORECASE),
    "SUBSTACK": re.compile(r'https?://([a-zA-Z0-9_-]+)\.substack\.com', re.IGNORECASE),
    "BEEHIIV": re.compile(r'https?://([a-zA-Z0-9_-]+)\.beehiiv\.com', re.IGNORECASE),
    "WHOP": re.compile(r'https?://(?:www\.)?whop\.com/(?:joined/)?([a-zA-Z0-9_-]+)', re.IGNORECASE),
    "SKOOL": re.compile(r'https?://(?:www\.)?skool\.com/([a-zA-Z0-9_-]+)', re.IGNORECASE),
    "TRADINGVIEW": re.compile(r'https?://(?:www\.)?tradingview\.com/u/([a-zA-Z0-9_-]+)', re.IGNORECASE),
    "GITHUB": re.compile(r'https?://(?:www\.)?github\.com/([a-zA-Z0-9_-]+)', re.IGNORECASE),
    "MEDIUM": re.compile(r'https?://(?:www\.)?(?:medium\.com/@([a-zA-Z0-9_.]+)|([a-zA-Z0-9_-]+)\.medium\.com)', re.IGNORECASE),
    "PATREON": re.compile(r'https?://(?:www\.)?patreon\.com/([a-zA-Z0-9_-]+)', re.IGNORECASE),
    "GUMROAD": re.compile(r'https?://([a-zA-Z0-9_-]+)\.gumroad\.com', re.IGNORECASE),
}

# Domain exclusions (platforms, CDNs, common share links)
EXCLUDED_USERNAMES = {
    "share", "home", "about", "contact", "terms", "privacy", "help", "login",
    "signup", "explore", "app", "channel", "user", "post", "intent", "search",
    "p", "reel", "stories", "hashtag"
}


class RecursiveDiscoveryEngine:
    """
    Parses creator texts and profiles to extract connected social accounts,
    builds the network knowledge graph, and schedules bounded recursive child discovery.
    """

    def __init__(
        self,
        repo: Optional[MasterLeadRepository] = None,
        max_recursion_depth: int = 2
    ):
        self.repo = repo or MasterLeadRepository()
        self.max_recursion_depth = max_recursion_depth

    def compute_confidence(self, creator_name: Optional[str], platform: str, handle: str) -> float:
        if not creator_name:
            return 0.75
        clean_name = re.sub(r'[^a-zA-Z0-9]', '', creator_name).lower()
        clean_handle = re.sub(r'[^a-zA-Z0-9]', '', handle).lower()
        if clean_name and (clean_name in clean_handle or clean_handle in clean_name):
            return 0.98
        name_tokens = set(re.findall(r'[a-zA-Z0-9]{3,}', creator_name.lower()))
        handle_tokens = set(re.findall(r'[a-zA-Z0-9]{3,}', handle.lower()))
        if name_tokens and handle_tokens and (name_tokens & handle_tokens):
            return 0.92
        if platform in ("DISCORD", "TELEGRAM"):
            return 0.85
        elif platform in ("WHOP", "SKOOL"):
            return 0.88
        elif platform in ("INSTAGRAM", "TWITTER_X", "TIKTOK"):
            return 0.72
        return 0.65

    def extract_network_links(self, text: str, source_creator_id: str, creator_name: Optional[str] = None) -> List[CreatorNetworkEdgeRecord]:
        """
        Scans unstructured text for external platform URLs and returns network edges with dynamic confidence.
        """
        if not text:
            return []

        edges: List[CreatorNetworkEdgeRecord] = []
        seen_urls: Set[str] = set()

        for platform, pattern in NETWORK_URL_PATTERNS.items():
            matches = pattern.finditer(text)
            for m in matches:
                full_url = m.group(0).rstrip(".,;)\"'")
                raw_handle = m.group(1) or (m.group(2) if len(m.groups()) > 1 else None)
                if not raw_handle:
                    continue

                handle_clean = raw_handle.strip("/").lower()
                if handle_clean in EXCLUDED_USERNAMES:
                    continue

                if full_url not in seen_urls:
                    seen_urls.add(full_url)
                    conf = self.compute_confidence(creator_name, platform, handle_clean)
                    edges.append(CreatorNetworkEdgeRecord(
                        source_creator_id=source_creator_id,
                        edge_type="LINKS_TO",
                        target_url=full_url,
                        target_platform=platform,
                        target_handle=handle_clean,
                        confidence=conf
                    ))

        return edges

    def process_bundle_expansion(
        self,
        bundle: FullCreatorProfileBundle,
        raw_text_corpus: str,
        current_depth: int = 0,
        root_keyword: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Expands a creator bundle by extracting all network links,
        attaching cross-platform accounts, persisting edges, and returning child discovery targets.
        """
        creator_id = bundle.creator.creator_id
        edges = self.extract_network_links(raw_text_corpus, creator_id, creator_name=bundle.creator.canonical_name)
        bundle.network_edges.extend(edges)

        child_discovery_targets = []
        new_expansion_count = 0

        # Persist edges and link communities
        with self.repo._get_connection() as conn:
            cur = conn.cursor()
            for edge in edges:
                # 1. Insert edge
                cur.execute("""
                    INSERT INTO creator_network_edges (
                        source_creator_id, target_creator_id, edge_type,
                        target_url, target_platform, target_handle, confidence
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    edge.source_creator_id, edge.target_creator_id, edge.edge_type,
                    edge.target_url, edge.target_platform, edge.target_handle, edge.confidence
                ))

                # 2. If community (Telegram, Discord, Whop, Skool), save to communities table
                if edge.target_platform in ("TELEGRAM", "DISCORD", "WHOP", "SKOOL"):
                    cur.execute("""
                        INSERT OR IGNORE INTO creator_communities (
                            creator_id, platform, community_name, community_url, access_type
                        ) VALUES (?, ?, ?, ?, 'FREE')
                    """, (creator_id, edge.target_platform.title(), f"{bundle.creator.canonical_name} {edge.target_platform}", edge.target_url))

                # 3. If newsletter (Substack, Beehiiv), save to newsletters table
                elif edge.target_platform in ("SUBSTACK", "BEEHIIV"):
                    cur.execute("""
                        INSERT OR IGNORE INTO creator_newsletters (
                            creator_id, platform, title, newsletter_url
                        ) VALUES (?, ?, ?, ?)
                    """, (creator_id, edge.target_platform.title(), f"{bundle.creator.canonical_name} Newsletter", edge.target_url))

                # 4. Check if child is eligible for recursive discovery
                if current_depth < self.max_recursion_depth:
                    child_discovery_targets.append({
                        "platform": edge.target_platform,
                        "url": edge.target_url,
                        "handle": edge.target_handle,
                        "parent_id": creator_id,
                        "root_keyword": root_keyword or bundle.creator.discovery_root_keyword,
                        "depth": current_depth + 1,
                        "path": f"[{bundle.account.platform.value}:{bundle.account.handle}] -> [{edge.target_platform}:{edge.target_handle}]"
                    })
                    new_expansion_count += 1

            # Update parent expansion yield
            if new_expansion_count > 0:
                cur.execute("""
                    UPDATE creators
                    SET network_expansion_yield = network_expansion_yield + ?
                    WHERE creator_id = ?
                """, (new_expansion_count, creator_id))

        return child_discovery_targets
