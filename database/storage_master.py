"""
Master SQLite Repository for the Omni Creator Intelligence Engine.
Persists normalized multi-platform creator profiles across 22 relational tables.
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
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_master_schema(self):
        schema_path = Path(__file__).parent / "schema_master.sql"
        if schema_path.exists():
            with open(schema_path, "r", encoding="utf-8") as f:
                sql = f.read()
            with self._get_connection() as conn:
                conn.executescript(sql)

    def save_creator_bundle(self, bundle: FullCreatorProfileBundle) -> str:
        """
        Persists a full creator profile bundle atomically across all normalized tables.
        """
        c = bundle.creator
        acc = bundle.account
        perf = bundle.performance
        
        with self._get_connection() as conn:
            cur = conn.cursor()

            # 1. Creators Master Table
            cur.execute("""
                INSERT INTO creators (
                    global_creator_id, canonical_name, first_name, account_type,
                    full_public_business_name, business_entity_name, business_entity_type,
                    business_country, management_agency, management_contact_url,
                    parent_brand, overall_status, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(global_creator_id) DO UPDATE SET
                    canonical_name = excluded.canonical_name,
                    first_name = COALESCE(excluded.first_name, creators.first_name),
                    business_country = COALESCE(excluded.business_country, creators.business_country),
                    updated_at = CURRENT_TIMESTAMP
            """, (
                c.global_creator_id, c.canonical_name, c.first_name, c.account_type.value,
                c.full_public_business_name, c.business_entity_name, c.business_entity_type,
                c.business_country, c.management_agency, c.management_contact_url,
                c.parent_brand, c.overall_status
            ))

            # 2. Platform Account Table
            cur.execute("""
                INSERT INTO creator_platform_accounts (
                    account_id, global_creator_id, platform, platform_native_id,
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
                acc.account_id, acc.global_creator_id, acc.platform.value, acc.platform_native_id,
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
                    views_to_sub_ratio, audience_health_grade, long_form_avg_views,
                    short_form_avg_views, livestream_avg_views, recent_avg_likes,
                    recent_avg_comments, likes_to_views_ratio, comments_to_views_ratio,
                    engagement_rate_by_views, last_content_date, days_since_last_content,
                    content_frequency_monthly, activity_status, performance_sample_size
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                perf.account_id, perf.follower_count, perf.total_views, perf.total_content_count,
                perf.recent_avg_views, perf.recent_median_views, perf.recent_min_views, perf.recent_max_views,
                perf.views_p25, perf.views_p75, perf.views_p90, perf.views_standard_deviation,
                perf.views_to_sub_ratio, perf.audience_health_grade.value if perf.audience_health_grade else None,
                perf.long_form_avg_views, perf.short_form_avg_views, perf.livestream_avg_views,
                perf.recent_avg_likes, perf.recent_avg_comments, perf.likes_to_views_ratio,
                perf.comments_to_views_ratio, perf.engagement_rate_by_views, perf.last_content_date,
                perf.days_since_last_content, perf.content_frequency_monthly, perf.activity_status,
                perf.performance_sample_size
            ))

            # 4. Recent Content Items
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
                        global_creator_id, prop_trading_relevance_score, forex_relevance_score,
                        futures_relevance_score, crypto_relevance_score, investing_relevance_score,
                        quant_finance_relevance_score, wealth_creation_score, economics_relevance_score,
                        trading_psychology_score, algorithmic_trading_score, technical_analysis_score,
                        fundamental_analysis_score, trading_asset_class, topic_distribution_json,
                        dominant_keywords_json, semantic_similarity_score, topic_classification_confidence,
                        updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(global_creator_id) DO UPDATE SET
                        trading_asset_class = excluded.trading_asset_class,
                        updated_at = CURRENT_TIMESTAMP
                """, (
                    top.global_creator_id, top.prop_trading_relevance_score, top.forex_relevance_score,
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
                        global_creator_id, account_id, sponsor_name, sponsor_category,
                        is_prop_firm, affiliate_code, affiliate_url, evidence_url,
                        detection_confidence
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    sp.global_creator_id, sp.account_id, sp.sponsor_name, sp.sponsor_category,
                    1 if sp.is_prop_firm else 0, sp.affiliate_code, sp.affiliate_url, sp.evidence_url,
                    sp.detection_confidence
                ))

            # 7. Products & Monetization
            for pr in bundle.products:
                cur.execute("""
                    INSERT INTO creator_products (
                        global_creator_id, product_category, platform_used, product_name,
                        product_url, public_price, member_count
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    pr.global_creator_id, pr.product_category, pr.platform_used, pr.product_name,
                    pr.product_url, pr.public_price, pr.member_count
                ))

            # 8. Business Contacts
            for ct in bundle.contacts:
                cur.execute("""
                    INSERT INTO creator_business_contacts (
                        global_creator_id, account_id, contact_type, contact_value,
                        source_url, is_primary, email_syntax_valid, email_domain_has_mx,
                        contact_purpose
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    ct.global_creator_id, ct.account_id, ct.contact_type, ct.contact_value,
                    ct.source_url, 1 if ct.is_primary else 0,
                    1 if ct.email_syntax_valid else 0, 1 if ct.email_domain_has_mx else 0,
                    ct.contact_purpose
                ))

            # 9. Partnership Invitations (§ 7 UWG Audit)
            if bundle.invitation:
                inv = bundle.invitation
                cur.execute("""
                    INSERT INTO creator_partnership_invitations (
                        global_creator_id, account_id, invitation_statement, proof_snippet,
                        source_url, partnership_type, partnership_intent_score,
                        score_breakdown_json, legal_category
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    inv.global_creator_id, inv.account_id, inv.invitation_statement, inv.proof_snippet,
                    inv.source_url, inv.partnership_type, inv.partnership_intent_score,
                    inv.score_breakdown_json, inv.legal_category
                ))

            # 10. Strategic Lead Scores
            if bundle.score:
                sc = bundle.score
                cur.execute("""
                    INSERT INTO creator_scores (
                        global_creator_id, niche_relevance_score, reach_score,
                        engagement_score, commercial_alignment_score, partnership_intent_score,
                        strategic_partner_score, overall_lead_score, lead_tier,
                        recommended_partnership_type, recommended_resource_type, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(global_creator_id) DO UPDATE SET
                        overall_lead_score = excluded.overall_lead_score,
                        lead_tier = excluded.lead_tier,
                        updated_at = CURRENT_TIMESTAMP
                """, (
                    sc.global_creator_id, sc.niche_relevance_score, sc.reach_score,
                    sc.engagement_score, sc.commercial_alignment_score, sc.partnership_intent_score,
                    sc.strategic_partner_score, sc.overall_lead_score, sc.lead_tier.value,
                    sc.recommended_partnership_type, sc.recommended_resource_type
                ))

        return c.global_creator_id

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

            cur.execute("SELECT COUNT(*) FROM creator_partnership_invitations WHERE legal_category = 'GREEN'")
            green_invitations = cur.fetchone()[0]

            return {
                "creators": creators_cnt,
                "accounts": accounts_cnt,
                "prop_firm_sponsorships": prop_sponsors_cnt,
                "business_emails": emails_cnt,
                "green_leads": green_invitations
            }
