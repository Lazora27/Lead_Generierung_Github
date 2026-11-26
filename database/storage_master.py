"""
Master SQLite Repository for the Omni Creator Intelligence Engine.
Persists normalized multi-platform creator profiles across 22 relational tables.
Strictly separates Intent Scoring from Legal Outreach Approval.
"""
import sqlite3
import json
from pathlib import Path
from typing import Optional, List, Dict, Any
from core.models_master import FullCreatorProfileBundle
from config.settings import default_settings


class MasterLeadRepository:
    """
    Manages persistence across the normalized master schema.
    """

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or (default_settings.data_dir / "omni_creators_master.db")
        self._init_master_schema()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        # Enable WAL mode, foreign keys, and busy timeout
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_master_schema(self):
        schema_path = Path(__file__).parent / "schema_master.sql"
        if schema_path.exists():
            with open(schema_path, "r", encoding="utf-8") as f:
                sql = f.read()
            with self._get_connection() as conn:
                conn.executescript(sql)

    def find_creator_by_platform_id(self, platform: str, native_id: str) -> Optional[str]:
        """
        Finds existing creator_id by platform native ID to prevent duplicates.
        Case-insensitive platform matching.
        """
        with self._get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT creator_id FROM creator_platform_accounts WHERE LOWER(platform) = LOWER(?) AND platform_native_id = ?",
                (platform, native_id)
            )
            row = cur.fetchone()
            return row["creator_id"] if row else None

    def save_creator_bundle(self, bundle: FullCreatorProfileBundle) -> str:
        """
        Persists a full creator profile bundle atomically across all normalized tables.
        """
        c = bundle.creator
        acc = bundle.account
        perf = bundle.performance
        
        with self._get_connection() as conn:
            cur = conn.cursor()

            # 1. Creators Master Table (Immutable creator_id)
            cur.execute("""
                INSERT INTO creators (
                    creator_id, canonical_name, first_name, account_type,
                    full_public_business_name, business_entity_name, business_entity_type,
                    business_country, management_agency, management_contact_url,
                    parent_brand, overall_status,
                    discovery_parent_id, discovery_root_keyword, discovery_depth,
                    discovery_path, network_expansion_yield, discovery_source_confidence,
                    updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(creator_id) DO UPDATE SET
                    canonical_name = excluded.canonical_name,
                    first_name = COALESCE(excluded.first_name, creators.first_name),
                    business_country = COALESCE(excluded.business_country, creators.business_country),
                    network_expansion_yield = MAX(creators.network_expansion_yield, excluded.network_expansion_yield),
                    updated_at = CURRENT_TIMESTAMP
            """, (
                c.creator_id, c.canonical_name, c.first_name, c.account_type.value,
                c.full_public_business_name, c.business_entity_name, c.business_entity_type,
                c.business_country, c.management_agency, c.management_contact_url,
                c.parent_brand, c.overall_status,
                c.discovery_parent_id, c.discovery_root_keyword, c.discovery_depth,
                c.discovery_path, c.network_expansion_yield, c.discovery_source_confidence
            ))

            # 2. Platform Account Table
            cur.execute("""
                INSERT INTO creator_platform_accounts (
                    account_id, creator_id, platform, platform_native_id,
                    handle, canonical_url, avatar_url, banner_url, verified_badge,
                    primary_language, account_creation_date, account_age_days,
                    identity_match_confidence, last_crawled_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(account_id) DO UPDATE SET
                    handle = excluded.handle,
                    avatar_url = COALESCE(excluded.avatar_url, creator_platform_accounts.avatar_url),
                    verified_badge = excluded.verified_badge,
                    last_crawled_at = CURRENT_TIMESTAMP
            """, (
                acc.account_id, acc.creator_id, acc.platform.value, acc.platform_native_id,
                acc.handle, acc.canonical_url, acc.avatar_url, acc.banner_url,
                1 if acc.verified_badge else 0, acc.primary_language, acc.account_creation_date,
                acc.account_age_days, acc.identity_match_confidence
            ))

            # 3. Performance Snapshot
            cur.execute("""
                INSERT INTO creator_performance_snapshots (
                    account_id, follower_count, total_views, total_content_count,
                    recent_avg_views, recent_median_views, recent_min_views, recent_max_views,
                    views_p25, views_p75, views_p90, views_standard_deviation,
                    views_to_sub_ratio, audience_reach_grade, audience_authenticity,
                    long_form_avg_views, short_form_avg_views, livestream_avg_views,
                    recent_avg_likes, recent_avg_comments, likes_to_views_ratio,
                    comments_to_views_ratio, engagement_rate_by_views, last_content_date,
                    days_since_last_content, content_frequency_monthly, activity_status,
                    performance_sample_size
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                perf.account_id, perf.follower_count, perf.total_views, perf.total_content_count,
                perf.recent_avg_views, perf.recent_median_views, perf.recent_min_views, perf.recent_max_views,
                perf.views_p25, perf.views_p75, perf.views_p90, perf.views_standard_deviation,
                perf.views_to_sub_ratio,
                perf.audience_reach_grade.value if perf.audience_reach_grade else None,
                perf.audience_authenticity,
                perf.long_form_avg_views, perf.short_form_avg_views, perf.livestream_avg_views,
                perf.recent_avg_likes, perf.recent_avg_comments, perf.likes_to_views_ratio,
                perf.comments_to_views_ratio, perf.engagement_rate_by_views, perf.last_content_date,
                perf.days_since_last_content, perf.content_frequency_monthly, perf.activity_status,
                perf.performance_sample_size
            ))

            # 4. Content Items
            for item in bundle.content_items:
                cur.execute("""
                    INSERT INTO creator_content (
                        content_id, account_id, platform_native_content_id, title,
                        content_url, published_at, view_count, like_count, comment_count,
                        duration_seconds, content_format, description_snippet,
                        detected_sponsors_json, affiliate_links_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(content_id) DO UPDATE SET
                        view_count = COALESCE(excluded.view_count, creator_content.view_count)
                """, (
                    item.content_id, item.account_id, item.platform_native_content_id, item.title,
                    item.content_url, item.published_at, item.view_count, item.like_count, item.comment_count,
                    item.duration_seconds, item.content_format, item.description_snippet,
                    json.dumps(item.detected_sponsors), json.dumps(item.affiliate_links)
                ))

            # 5. Semantic Topics
            if bundle.topics:
                top = bundle.topics
                cur.execute("""
                    INSERT INTO creator_topics (
                        creator_id, prop_trading_relevance_score, forex_relevance_score,
                        futures_relevance_score, crypto_relevance_score, investing_relevance_score,
                        quant_finance_relevance_score, wealth_creation_score, economics_relevance_score,
                        trading_psychology_score, algorithmic_trading_score, technical_analysis_score,
                        fundamental_analysis_score, trading_asset_class, topic_distribution_json,
                        dominant_keywords_json, semantic_similarity_score, topic_classification_confidence,
                        updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(creator_id) DO UPDATE SET
                        trading_asset_class = excluded.trading_asset_class,
                        updated_at = CURRENT_TIMESTAMP
                """, (
                    top.creator_id, top.prop_trading_relevance_score, top.forex_relevance_score,
                    top.futures_relevance_score, top.crypto_relevance_score, top.investing_relevance_score,
                    top.quant_finance_relevance_score, top.wealth_creation_score, top.economics_relevance_score,
                    top.trading_psychology_score, top.algorithmic_trading_score, top.technical_analysis_score,
                    top.fundamental_analysis_score, top.trading_asset_class.value,
                    json.dumps(top.topic_distribution), json.dumps(top.dominant_keywords),
                    top.semantic_similarity_score, top.topic_classification_confidence
                ))

            # 6. Sponsoring & Competitor Prop Firms
            for sp in bundle.sponsors:
                cur.execute("""
                    INSERT INTO creator_sponsors (
                        creator_id, account_id, sponsor_name, sponsor_category,
                        is_prop_firm, affiliate_code, affiliate_url, evidence_url,
                        detection_confidence
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    sp.creator_id, sp.account_id, sp.sponsor_name, sp.sponsor_category,
                    1 if sp.is_prop_firm else 0, sp.affiliate_code, sp.affiliate_url, sp.evidence_url,
                    sp.detection_confidence
                ))

            # 7. Products & Monetization
            for pr in bundle.products:
                cur.execute("""
                    INSERT INTO creator_products (
                        creator_id, product_category, platform_used, product_name,
                        product_url, public_price, member_count
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    pr.creator_id, pr.product_category, pr.platform_used, pr.product_name,
                    pr.product_url, pr.public_price, pr.member_count
                ))

            # 8. Business Contacts (Deduplicated per Creator)
            for ct in bundle.contacts:
                cur.execute("""
                    INSERT INTO creator_business_contacts (
                        creator_id, account_id, contact_type, contact_value,
                        source_url, is_primary, email_syntax_valid, email_domain_has_mx,
                        verification_status, contact_purpose, provenance, confidence_score
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(creator_id, contact_value) DO UPDATE SET
                        account_id = COALESCE(excluded.account_id, creator_business_contacts.account_id),
                        is_primary = MAX(creator_business_contacts.is_primary, excluded.is_primary),
                        verification_status = excluded.verification_status,
                        confidence_score = MAX(creator_business_contacts.confidence_score, excluded.confidence_score)
                """, (
                    ct.creator_id, ct.account_id, ct.contact_type, ct.contact_value,
                    ct.source_url, 1 if ct.is_primary else 0,
                    1 if ct.email_syntax_valid else 0, 1 if ct.email_domain_has_mx else 0,
                    ct.verification_status, ct.contact_purpose,
                    ct.provenance.value if hasattr(ct.provenance, 'value') else str(ct.provenance),
                    ct.confidence_score
                ))

            # 8b. Creator Network Edges (Cross-platform discovery graph)
            for edge in getattr(bundle, "network_edges", []):
                cur.execute("""
                    INSERT INTO creator_network_edges (
                        source_creator_id, target_creator_id, edge_type,
                        target_url, target_platform, target_handle, confidence
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    edge.source_creator_id, edge.target_creator_id, edge.edge_type,
                    edge.target_url, edge.target_platform, edge.target_handle, edge.confidence
                ))

            # 9. Partnership Invitations (Objektive Erkennung)
            if bundle.invitation:
                inv = bundle.invitation
                cur.execute("""
                    INSERT INTO creator_partnership_invitations (
                        creator_id, account_id, partnership_intent_detected,
                        invitation_statement, proof_snippet, source_url,
                        partnership_type, partnership_intent_score, offer_scope_match,
                        score_breakdown_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    inv.creator_id, inv.account_id, 1 if inv.partnership_intent_detected else 0,
                    inv.invitation_statement, inv.proof_snippet, inv.source_url,
                    inv.partnership_type, inv.partnership_intent_score, inv.offer_scope_match,
                    inv.score_breakdown_json
                ))

            # 10. Legal Reviews (Freigabe strikt entkoppelt von Intent-Score!)
            if bundle.legal_review:
                rev = bundle.legal_review
                cur.execute("""
                    INSERT INTO creator_legal_reviews (
                        creator_id, legal_category, legal_review_status, outreach_approved,
                        contact_permission_basis, do_not_contact, opt_out_timestamp,
                        contact_restriction_reason, reviewed_by, reviewed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(creator_id) DO UPDATE SET
                        legal_category = excluded.legal_category,
                        legal_review_status = excluded.legal_review_status,
                        outreach_approved = excluded.outreach_approved
                """, (
                    rev.creator_id, rev.legal_category, rev.legal_review_status,
                    1 if rev.outreach_approved else 0, rev.contact_permission_basis,
                    1 if rev.do_not_contact else 0, rev.opt_out_timestamp,
                    rev.contact_restriction_reason, rev.reviewed_by, rev.reviewed_at
                ))

            # 11. Strategic Lead Scores & Prop-Firm Fit
            if bundle.score:
                sc = bundle.score
                cur.execute("""
                    INSERT INTO creator_scores (
                        creator_id, niche_relevance_score, reach_score,
                        engagement_score, commercial_alignment_score, partnership_intent_score,
                        free_collaboration_fit_score, research_content_fit_score,
                        strategic_partner_score, overall_lead_score, lead_tier,
                        recommended_partnership_type, recommended_resource_type, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(creator_id) DO UPDATE SET
                        overall_lead_score = excluded.overall_lead_score,
                        lead_tier = excluded.lead_tier,
                        updated_at = CURRENT_TIMESTAMP
                """, (
                    sc.creator_id, sc.niche_relevance_score, sc.reach_score,
                    sc.engagement_score, sc.commercial_alignment_score, sc.partnership_intent_score,
                    sc.free_collaboration_fit_score, sc.research_content_fit_score,
                    sc.strategic_partner_score, sc.overall_lead_score, sc.lead_tier.value,
                    sc.recommended_partnership_type, sc.recommended_resource_type
                ))

        return c.creator_id

    def save_prop_firm_fits(self, creator_id: str, fits: List[Any]):
        """
        Saves calculated prop firm alignments for a creator.
        """
        with self._get_connection() as conn:
            cur = conn.cursor()
            for f in fits:
                name = getattr(f, "prop_firm_name", str(f))
                score = getattr(f, "fit_score", 0.0)
                pitch = getattr(f, "recommended_pitch", "")
                cur.execute("""
                    INSERT INTO creator_prop_firm_fit (creator_id, prop_firm_name, fit_score, recommended_pitch)
                    VALUES (?, ?, ?, ?)
                """, (creator_id, name, score, pitch))

    def create_job(self, job_id: str, platform: str, query_string: str):
        with self._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO discovery_jobs (job_id, platform, query_string, job_status, started_at)
                VALUES (?, ?, ?, 'RUNNING', CURRENT_TIMESTAMP)
            """, (job_id, platform, query_string))

    def update_job(
        self,
        job_id: str,
        status: str,
        results_found: int,
        new_creators: int,
        error_message: Optional[str] = None
    ):
        with self._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                UPDATE discovery_jobs
                SET job_status = ?,
                    results_found = ?,
                    new_creators_discovered = ?,
                    completed_at = CURRENT_TIMESTAMP,
                    error_message = ?
                WHERE job_id = ?
            """, (status, results_found, new_creators, error_message, job_id))

    def log_dead_letter(self, platform: str, target_identifier: str, failure_reason: str):
        with self._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO dead_letter_queue (platform, target_identifier, failure_reason, retry_count, first_failed_at, last_failed_at)
                VALUES (?, ?, ?, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """, (platform, target_identifier, failure_reason))

    def save_checkpoint(self, platform: str, last_identifier: str, processed_count: int, state_json: Optional[str] = None):
        with self._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO checkpoints (platform, last_identifier, processed_count, updated_at, state_json)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP, ?)
                ON CONFLICT(platform) DO UPDATE SET
                    last_identifier = excluded.last_identifier,
                    processed_count = excluded.processed_count,
                    updated_at = CURRENT_TIMESTAMP,
                    state_json = excluded.state_json
            """, (platform, last_identifier, processed_count, state_json))

    TELEMETRY_CHECKPOINT_PLATFORM = "__DISCOVERY_TELEMETRY__"

    def _telemetry_checkpoint_platform(self, session_id: Optional[str] = None) -> str:
        if session_id:
            return f"{self.TELEMETRY_CHECKPOINT_PLATFORM}:{session_id}"
        return self.TELEMETRY_CHECKPOINT_PLATFORM

    @staticmethod
    def _parse_telemetry_checkpoint(cp: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not cp or not cp.get("state_json"):
            return None
        try:
            data = json.loads(cp["state_json"])
            return data if isinstance(data, dict) else None
        except (TypeError, json.JSONDecodeError):
            return None

    def save_discovery_telemetry(self, session_id: str, telemetry: Dict[str, Any]) -> None:
        """Persists latest and session-scoped runtime discovery telemetry to SQLite checkpoints."""
        payload = {
            "session_id": session_id,
            "pagination_truncated": bool(telemetry.get("pagination_truncated", False)),
            "truncated_platforms": list(telemetry.get("truncated_platforms") or []),
            **{
                k: v
                for k, v in telemetry.items()
                if k not in {"session_id", "pagination_truncated", "truncated_platforms"}
            },
        }
        state_json = json.dumps(payload, ensure_ascii=False)
        processed_count = len(payload["truncated_platforms"])
        self.save_checkpoint(
            platform=self.TELEMETRY_CHECKPOINT_PLATFORM,
            last_identifier=session_id,
            processed_count=processed_count,
            state_json=state_json,
        )
        if session_id:
            self.save_checkpoint(
                platform=self._telemetry_checkpoint_platform(session_id),
                last_identifier=session_id,
                processed_count=processed_count,
                state_json=state_json,
            )

    def get_latest_discovery_telemetry(self, session_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Loads persisted runtime discovery telemetry, optionally filtered by session_id."""
        if session_id:
            scoped_cp = self.get_checkpoint(self._telemetry_checkpoint_platform(session_id))
            scoped_data = self._parse_telemetry_checkpoint(scoped_cp)
            if scoped_data is not None:
                return scoped_data
            latest_data = self._parse_telemetry_checkpoint(
                self.get_checkpoint(self.TELEMETRY_CHECKPOINT_PLATFORM)
            )
            if latest_data is not None and latest_data.get("session_id") == session_id:
                return latest_data
            return None

        cp = self.get_checkpoint(self.TELEMETRY_CHECKPOINT_PLATFORM)
        return self._parse_telemetry_checkpoint(cp)

    def list_discovery_telemetry_sessions(self) -> List[str]:
        """Lists unique persisted discovery telemetry session IDs ordered by most recently updated."""
        prefix = f"{self.TELEMETRY_CHECKPOINT_PLATFORM}:"
        escaped_prefix = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        with self._get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT last_identifier
                FROM checkpoints
                WHERE platform LIKE ? ESCAPE '\\'
                  AND last_identifier IS NOT NULL
                  AND last_identifier != ''
                GROUP BY last_identifier
                ORDER BY MAX(updated_at) DESC, last_identifier ASC
                """,
                (f"{escaped_prefix}%",),
            )
            return [row["last_identifier"] for row in cur.fetchall()]

    def get_checkpoint(self, platform: str) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM checkpoints WHERE platform = ?", (platform,))
            row = cur.fetchone()
            return dict(row) if row else None

    def get_all_creators_summary(self, limit: int = 100) -> List[Dict[str, Any]]:
        query = """
            SELECT c.creator_id, c.canonical_name, c.first_name, c.business_country,
                   a.platform, a.handle, a.canonical_url,
                   p.follower_count, p.recent_avg_views, p.views_to_sub_ratio, p.audience_reach_grade,
                   i.partnership_intent_score, i.invitation_statement, i.offer_scope_match,
                   r.legal_category, r.outreach_approved,
                   s.overall_lead_score, s.lead_tier, s.strategic_partner_score
            FROM creators c
            LEFT JOIN creator_platform_accounts a ON c.creator_id = a.creator_id
            LEFT JOIN creator_performance_snapshots p ON a.account_id = p.account_id
            LEFT JOIN creator_partnership_invitations i ON c.creator_id = i.creator_id
            LEFT JOIN creator_legal_reviews r ON c.creator_id = r.creator_id
            LEFT JOIN creator_scores s ON c.creator_id = s.creator_id
            ORDER BY s.overall_lead_score DESC NULLS LAST, p.follower_count DESC NULLS LAST
            LIMIT ?
        """
        with self._get_connection() as conn:
            cur = conn.cursor()
            cur.execute(query, (limit,))
            return [dict(r) for r in cur.fetchall()]

    def get_master_stats(self) -> Dict[str, Any]:
        with self._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM creators")
            creators_cnt = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM creator_platform_accounts")
            accounts_cnt = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM creator_sponsors WHERE is_prop_firm = 1")
            prop_sponsors_cnt = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM creator_business_contacts WHERE contact_type = 'EMAIL'")
            emails_cnt = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM creator_legal_reviews WHERE legal_category = 'GREEN'")
            green_leads = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM creator_legal_reviews WHERE outreach_approved = 1")
            approved_for_outreach = cur.fetchone()[0]

            return {
                "creators": creators_cnt,
                "accounts": accounts_cnt,
                "prop_firm_sponsorships": prop_sponsors_cnt,
                "business_emails": emails_cnt,
                "green_intent_leads": green_leads,
                "outreach_approved": approved_for_outreach
            }
