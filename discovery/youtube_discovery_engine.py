"""
Automated YouTube Discovery Engine.
Zero-license-cost channel discovery using yt-dlp flat search.
Orchestrates keyword querying, channel deduplication, master extraction,
prop-firm matching, and performance tracking.
"""
import uuid
import time
import random
import logging
from typing import List, Dict, Any, Optional, Set, Callable, Tuple
import yt_dlp

from discovery.pagination import paginate_search_results

from discovery.youtube_master_extractor import YouTubeMasterExtractor
from database.storage_master import MasterLeadRepository
from intelligence.keyword_engine import KeywordIntelligenceEngine
from intelligence.prop_firm_matcher import PropFirmMatcher
from core.models_master import FullCreatorProfileBundle

logger = logging.getLogger("YouTubeDiscoveryEngine")


class YouTubeDiscoveryEngine:
    """
    Automated zero-API-cost YouTube channel discovery engine.
    """

    MAX_PAGE_LIMIT = 50
    MAX_SEARCH_PAGES = 1

    def __init__(
        self,
        repo: Optional[MasterLeadRepository] = None,
        extractor: Optional[YouTubeMasterExtractor] = None,
        min_delay_sec: float = 2.0,
        max_delay_sec: float = 4.0
    ):
        self.repo = repo or MasterLeadRepository()
        self.extractor = extractor or YouTubeMasterExtractor(repo=self.repo)
        self.keyword_engine = KeywordIntelligenceEngine(repo=self.repo)
        self.min_delay = min_delay_sec
        self.max_delay = max_delay_sec

    def search_channels(
        self,
        query: str,
        max_results: int = 10,
        on_truncated: Optional[Callable[[int, int, int], None]] = None,
    ) -> List[Dict[str, str]]:
        """
        Executes flat ytsearch to discover relevant video/channel results without downloading media.
        Returns a list of unique candidate channels with their URLs and names.
        """
        if max_results <= 0:
            return []

        ydl_opts = {
            'extract_flat': True,
            'skip_download': True,
            'quiet': True,
            'no_warnings': True,
            'ignoreerrors': True,
        }

        def fetch_page(_page: int, _offset: int, page_size: int) -> Tuple[Optional[List[Any]], bool]:
            search_target = f"ytsearch{page_size}:{query}"
            candidate_channels: List[Dict[str, Any]] = []
            seen_urls: Set[str] = set()
            try:
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    res = ydl.extract_info(search_target, download=False)
                    if not res or 'entries' not in res:
                        return None, False

                    for entry in res['entries']:
                        if not entry:
                            continue

                        # yt-dlp search returns videos; extract uploader/channel info
                        channel_url = (
                            entry.get('channel_url') or
                            entry.get('uploader_url') or
                            (f"https://www.youtube.com/channel/{entry.get('channel_id')}" if entry.get('channel_id') else None)
                        )
                        channel_name = entry.get('channel') or entry.get('uploader') or "Unknown"
                        channel_id = entry.get('channel_id')

                        if channel_url and channel_url not in seen_urls:
                            seen_urls.add(channel_url)
                            candidate_channels.append({
                                "channel_url": channel_url,
                                "channel_name": channel_name,
                                "channel_id": channel_id,
                                "sample_video_title": entry.get('title')
                            })
                return candidate_channels, False
            except Exception as e:
                logger.error(f"Error executing YouTube search for query '{query}': {e}")
                return None, False

        return paginate_search_results(
            limit=max_results,
            max_page_size=self.MAX_PAGE_LIMIT,
            max_pages=self.MAX_SEARCH_PAGES,
            fetch_page=fetch_page,
            item_key=lambda c: c.get("channel_url"),
            on_truncated=on_truncated,
        )

    def discover_from_query(
        self,
        query: str,
        max_results: int = 10,
        keyword_id: Optional[int] = None
    ) -> List[FullCreatorProfileBundle]:
        """
        Discovers channels for a query, filters out duplicates already in SQLite,
        extracts master profiles, runs prop-firm alignment, and updates intelligence metrics.
        """
        job_id = f"yt_job_{uuid.uuid4().hex[:12]}"
        self.repo.create_job(job_id=job_id, platform="YOUTUBE", query_string=query)

        candidates = self.search_channels(query, max_results=max_results)
        discovered_bundles: List[FullCreatorProfileBundle] = []
        new_creators_count = 0
        qualified_leads_count = 0

        for cand in candidates:
            c_url = cand["channel_url"]
            c_id = cand.get("channel_id")

            # 1. Deduplication Check against SQLite
            if c_id:
                existing_creator_id = self.repo.find_creator_by_platform_id("YOUTUBE", c_id)
                if existing_creator_id:
                    continue

            # 2. Extract Master Bundle via single-pass extractor
            try:
                bundle = self.extractor.extract_channel(
                    c_url,
                    sample_video_count=5,
                    persist=True
                )

                if bundle:
                    # 3. Strategic Intelligence: Prop Firm Fit Matching
                    fits = PropFirmMatcher.evaluate_creator(bundle)
                    self.repo.save_prop_firm_fits(bundle.creator.creator_id, fits)

                    # Update free collaboration and research scores
                    collab_scores = PropFirmMatcher.calculate_collaboration_scores(bundle)
                    if bundle.score:
                        bundle.score.free_collaboration_fit_score = collab_scores["free_collaboration_fit_score"]
                        bundle.score.research_content_fit_score = collab_scores["research_content_fit_score"]

                    discovered_bundles.append(bundle)
                    new_creators_count += 1

                    # Count as qualified lead if has email or partnership intent detected
                    if len(bundle.contacts) > 0 or (bundle.invitation and bundle.invitation.partnership_intent_score >= 40):
                        qualified_leads_count += 1

                    # Polite rate-limiting jitter
                    delay = random.uniform(self.min_delay, self.max_delay)
                    time.sleep(delay)

            except Exception as e:
                logger.error(f"Failed extracting channel {c_url}: {e}")
                self.repo.log_dead_letter("YOUTUBE", c_url, str(e))

        # 4. Update Job Status & Keyword Yield
        self.repo.update_job(
            job_id=job_id,
            status="COMPLETED",
            results_found=len(candidates),
            new_creators=new_creators_count
        )

        if keyword_id:
            self.keyword_engine.record_search_performance(
                keyword_id=keyword_id,
                results_found=len(candidates),
                unique_creators_found=new_creators_count,
                qualified_leads_count=qualified_leads_count
            )

        return discovered_bundles

    def run_discovery_batch(
        self,
        category: Optional[str] = None,
        max_queries: int = 3,
        results_per_query: int = 5
    ) -> List[FullCreatorProfileBundle]:
        """
        Executes a targeted batch of queries generated by the Keyword Engine.
        """
        queries = self.keyword_engine.generate_search_queries(
            category=category,
            with_intent_modifier=True,
            limit=max_queries
        )

        all_bundles = []
        for q_obj in queries:
            q_str = q_obj["query"]
            kw_id = q_obj.get("keyword_id")
            bundles = self.discover_from_query(
                query=q_str,
                max_results=results_per_query,
                keyword_id=kw_id
            )
            all_bundles.extend(bundles)

        return all_bundles
