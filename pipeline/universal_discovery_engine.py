"""
Universal Discovery Queue Engine.
Central multi-platform orchestrator for high-throughput, zero-mandatory-cost creator discovery.
Coordinates YouTube, Substack, Apple Podcasts, Bluesky, GitHub, Telegram, and Recursive Network Expansion.
"""
import uuid
import time
import logging
from typing import List, Dict, Any, Optional
from datetime import datetime

from database.storage_master import MasterLeadRepository
from discovery.youtube_discovery_engine import YouTubeDiscoveryEngine
from discovery.substack_adapter import SubstackDiscoveryAdapter
from discovery.podcast_adapter import PodcastDiscoveryAdapter
from discovery.bluesky_adapter import BlueskyDiscoveryAdapter
from discovery.github_adapter import GitHubDiscoveryAdapter
from discovery.mastodon_adapter import MastodonDiscoveryAdapter
from discovery.recursive_discovery import RecursiveDiscoveryEngine
from intelligence.brand_intelligence import PropFirmBrandIntelligence
from intelligence.keyword_engine import KeywordIntelligenceEngine
from intelligence.prop_firm_matcher import PropFirmMatcher
from intelligence.topic_classifier import TopicClassifier
from core.models_master import FullCreatorProfileBundle

logger = logging.getLogger("UniversalDiscoveryEngine")


class UniversalDiscoveryEngine:
    """
    Unified multi-platform discovery engine and job queue manager.
    """

    def __init__(self, repo: Optional[MasterLeadRepository] = None):
        self.repo = repo or MasterLeadRepository()
        self.yt_engine = YouTubeDiscoveryEngine(repo=self.repo)
        self.substack_adapter = SubstackDiscoveryAdapter(repo=self.repo)
        self.podcast_adapter = PodcastDiscoveryAdapter(repo=self.repo)
        self.bluesky_adapter = BlueskyDiscoveryAdapter(repo=self.repo)
        self.github_adapter = GitHubDiscoveryAdapter(repo=self.repo)
        self.mastodon_adapter = MastodonDiscoveryAdapter(repo=self.repo)
        self.recursive_engine = RecursiveDiscoveryEngine(repo=self.repo)
        self.keyword_engine = KeywordIntelligenceEngine(repo=self.repo)
        self.brand_engine = PropFirmBrandIntelligence(repo=self.repo)

    def run_multi_platform_query(
        self,
        query: str,
        platforms: Optional[List[str]] = None,
        limit_per_platform: int = 5,
        session_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Executes a targeted search query across all selected operational platforms.
        Records job telemetry and updates SQLite master records.
        """
        target_platforms = platforms or ["YOUTUBE", "SUBSTACK", "PODCAST", "BLUESKY", "GITHUB"]
        discovered_bundles: List[FullCreatorProfileBundle] = []
        start_time = time.time()
        job_base_id = session_id or f"univ_{uuid.uuid4().hex[:8]}"

        raw_results_total = 0
        new_creators_total = 0
        contacts_total = 0
        invitations_total = 0
        truncated_platforms: List[Dict[str, Any]] = []

        def _make_truncation_callback(platform_name: str):
            def _on_truncated(max_pages: int, lim: int, collected_count: int) -> None:
                truncated_platforms.append({
                    "platform": platform_name,
                    "max_pages": max_pages,
                    "limit": lim,
                    "collected": collected_count,
                })
            return _on_truncated

        # 1. YouTube Discovery
        if "YOUTUBE" in target_platforms:
            try:
                job_id = f"{job_base_id}_yt"
                self.repo.create_job(job_id, "YouTube", query)
                candidates = self.yt_engine.search_channels(
                    query,
                    max_results=limit_per_platform,
                    on_truncated=_make_truncation_callback("YOUTUBE"),
                )
                raw_results_total += len(candidates)
                new_yt = 0

                for cand in candidates:
                    c_url = cand["channel_url"]
                    c_id = cand.get("channel_id")
                    if c_id and self.repo.find_creator_by_platform_id("YOUTUBE", c_id):
                        continue

                    bundle = self.yt_engine.extractor.extract_channel(c_url, sample_video_count=5, persist=True)
                    if bundle:
                        # Prop firm alignment & pitch
                        fits = PropFirmMatcher.evaluate_creator(bundle)
                        self.repo.save_prop_firm_fits(bundle.creator.creator_id, fits)

                        discovered_bundles.append(bundle)
                        new_yt += 1
                        new_creators_total += 1
                        if len(bundle.contacts) > 0:
                            contacts_total += len(bundle.contacts)
                        if bundle.invitation and bundle.invitation.partnership_intent_score >= 35:
                            invitations_total += 1

                self.repo.update_job(job_id, "COMPLETED", len(candidates), new_yt)
            except Exception as e:
                logger.error(f"Error in YouTube discovery for '{query}': {e}")
                self.repo.log_dead_letter("YouTube", query, str(e))

        # 2. Substack Newsletters
        if "SUBSTACK" in target_platforms:
            try:
                job_id = f"{job_base_id}_sub"
                self.repo.create_job(job_id, "Substack", query)
                raw_pubs = self.substack_adapter.search_publications(
                    query,
                    limit=limit_per_platform,
                    on_truncated=_make_truncation_callback("SUBSTACK"),
                )
                raw_results_total += len(raw_pubs)
                new_sub = 0

                for p in raw_pubs:
                    b = self.substack_adapter.extract_publication_bundle(p, persist=True)
                    if b:
                        discovered_bundles.append(b)
                        new_sub += 1
                        new_creators_total += 1
                        if len(b.contacts) > 0:
                            contacts_total += len(b.contacts)
                        if b.invitation and b.invitation.partnership_intent_score >= 35:
                            invitations_total += 1

                self.repo.update_job(job_id, "COMPLETED", len(raw_pubs), new_sub)
            except Exception as e:
                logger.error(f"Error in Substack discovery for '{query}': {e}")
                self.repo.log_dead_letter("Substack", query, str(e))

        # 3. Apple Podcasts
        if "PODCAST" in target_platforms:
            try:
                job_id = f"{job_base_id}_pod"
                self.repo.create_job(job_id, "Podcast", query)
                pod_items = self.podcast_adapter.search_podcasts(
                    query,
                    limit=limit_per_platform,
                    on_truncated=_make_truncation_callback("PODCAST"),
                )
                raw_results_total += len(pod_items)
                new_pod = 0

                for it in pod_items:
                    b = self.podcast_adapter.extract_podcast_bundle(it, persist=True)
                    if b:
                        discovered_bundles.append(b)
                        new_pod += 1
                        new_creators_total += 1
                        if len(b.contacts) > 0:
                            contacts_total += len(b.contacts)
                        if b.invitation and b.invitation.partnership_intent_score >= 35:
                            invitations_total += 1

                self.repo.update_job(job_id, "COMPLETED", len(pod_items), new_pod)
            except Exception as e:
                logger.error(f"Error in Podcast discovery for '{query}': {e}")
                self.repo.log_dead_letter("Podcast", query, str(e))

        # 4. Bluesky AT Protocol
        if "BLUESKY" in target_platforms:
            try:
                job_id = f"{job_base_id}_bsky"
                self.repo.create_job(job_id, "Bluesky", query)
                actors = self.bluesky_adapter.search_actors(
                    query,
                    limit=limit_per_platform,
                    on_truncated=_make_truncation_callback("BLUESKY"),
                )
                raw_results_total += len(actors)
                new_bsky = 0

                for a in actors:
                    b = self.bluesky_adapter.extract_actor_bundle(a, persist=True)
                    if b:
                        discovered_bundles.append(b)
                        new_bsky += 1
                        new_creators_total += 1
                        if len(b.contacts) > 0:
                            contacts_total += len(b.contacts)
                        if b.invitation and b.invitation.partnership_intent_score >= 35:
                            invitations_total += 1

                self.repo.update_job(job_id, "COMPLETED", len(actors), new_bsky)
            except Exception as e:
                logger.error(f"Error in Bluesky discovery for '{query}': {e}")
                self.repo.log_dead_letter("Bluesky", query, str(e))

        # 5. GitHub Quant Developers
        if "GITHUB" in target_platforms:
            try:
                job_id = f"{job_base_id}_gh"
                self.repo.create_job(job_id, "GitHub", query)
                items = self.github_adapter.search_quant_repositories(
                    query,
                    limit=limit_per_platform,
                    on_truncated=_make_truncation_callback("GITHUB"),
                )
                raw_results_total += len(items)
                new_gh = 0

                for it in items:
                    b = self.github_adapter.extract_repo_creator_bundle(it, persist=True)
                    if b:
                        discovered_bundles.append(b)
                        new_gh += 1
                        new_creators_total += 1
                        if len(b.contacts) > 0:
                            contacts_total += len(b.contacts)
                        if b.invitation and b.invitation.partnership_intent_score >= 35:
                            invitations_total += 1

                self.repo.update_job(job_id, "COMPLETED", len(items), new_gh)
            except Exception as e:
                logger.error(f"Error in GitHub discovery for '{query}': {e}")
                self.repo.log_dead_letter("GitHub", query, str(e))

        # 6. Mastodon / Fediverse
        if "MASTODON" in target_platforms:
            try:
                job_id = f"{job_base_id}_mstdn"
                self.repo.create_job(job_id, "Mastodon", query)
                accounts = self.mastodon_adapter.search_accounts(
                    query,
                    limit=limit_per_platform,
                    on_truncated=_make_truncation_callback("MASTODON"),
                )
                raw_results_total += len(accounts)
                new_mstdn = 0

                for acc in accounts:
                    b = self.mastodon_adapter.extract_account_bundle(acc, persist=True)
                    if b:
                        discovered_bundles.append(b)
                        new_mstdn += 1
                        new_creators_total += 1
                        if len(b.contacts) > 0:
                            contacts_total += len(b.contacts)
                        if b.invitation and b.invitation.partnership_intent_score >= 35:
                            invitations_total += 1

                self.repo.update_job(job_id, "COMPLETED", len(accounts), new_mstdn)
            except Exception as e:
                logger.error(f"Error in Mastodon discovery for '{query}': {e}")
                self.repo.log_dead_letter("Mastodon", query, str(e))

        duration_sec = max(round(time.time() - start_time, 2), 0.1)

        # Telemetry rates
        creators_per_min = round((new_creators_total / duration_sec) * 60, 1)
        contacts_per_hour = round((contacts_total / duration_sec) * 3600, 1)

        telemetry = {
            "unique_creators_per_minute": creators_per_min,
            "business_contacts_per_hour": contacts_per_hour,
            "pagination_truncated": len(truncated_platforms) > 0,
            "truncated_platforms": truncated_platforms,
        }
        self.repo.save_discovery_telemetry(job_base_id, telemetry)

        return {
            "query": query,
            "session_id": job_base_id,
            "duration_seconds": duration_sec,
            "raw_results_discovered": raw_results_total,
            "new_creators_persisted": new_creators_total,
            "contacts_found": contacts_total,
            "partnership_invitations_found": invitations_total,
            "telemetry": telemetry,
        }

    def run_brand_discovery_matrix(self, max_brands: int = 5, limit_per_platform: int = 5) -> Dict[str, Any]:
        """
        Executes discovery queries systematically across top prop-firm brands.
        """
        brand_queries = self.brand_engine.generate_brand_queries(max_per_brand=2)
        total_discovered = 0
        total_contacts = 0
        truncated_platforms: List[Dict[str, Any]] = []
        session_id = f"brand_run_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        for bq in brand_queries[:max_brands * 2]:
            q_str = bq["query"]
            res = self.run_multi_platform_query(
                query=q_str,
                limit_per_platform=limit_per_platform,
                session_id=session_id
            )
            total_discovered += res["new_creators_persisted"]
            total_contacts += res["contacts_found"]
            for entry in res.get("telemetry", {}).get("truncated_platforms", []):
                truncated_platforms.append({**entry, "query": q_str})
            time.sleep(1.0)  # Safe inter-query pacing

        matrix_telemetry = {
            "pagination_truncated": len(truncated_platforms) > 0,
            "truncated_platforms": truncated_platforms,
        }
        self.repo.save_discovery_telemetry(session_id, matrix_telemetry)

        return {
            "session_id": session_id,
            "queries_executed": min(len(brand_queries), max_brands * 2),
            "total_new_creators": total_discovered,
            "total_contacts": total_contacts,
            "telemetry": matrix_telemetry,
        }
