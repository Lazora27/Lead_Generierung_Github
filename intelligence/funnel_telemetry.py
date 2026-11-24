"""
Discovery Funnel & Platform Efficiency Telemetry Engine 2.0.
Calculates Lifetime, Session, Platform, and Keyword funnels with strict population separation.
Separates direct keyword search from recursive network expansion.
"""
from typing import Dict, List, Any, Optional
import sqlite3
from database.storage_master import MasterLeadRepository


class DiscoveryFunnelTelemetry:
    """
    Computes real-time funnel stages, drop-off rates, and platform efficiency matrices
    across Lifetime, Session, Platform, and Keyword scopes.
    """

    def __init__(self, repo: Optional[MasterLeadRepository] = None):
        self.repo = repo or MasterLeadRepository()

    def get_lifetime_funnel(self) -> Dict[str, Any]:
        """
        Computes the complete end-to-end lifetime discovery funnel across all historical data.
        """
        with self.repo._get_connection() as conn:
            cur = conn.cursor()

            # Stage 1: Raw candidates discovered from all jobs
            cur.execute("SELECT COALESCE(SUM(results_found), 0) FROM discovery_jobs")
            jobs_raw = cur.fetchone()[0]

            # Stage 2: Unique creators (Total, Direct, Recursive)
            cur.execute("SELECT COUNT(*) FROM creators")
            total_unique = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM creators WHERE discovery_depth = 0 OR discovery_depth IS NULL")
            direct_unique = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM creators WHERE discovery_depth > 0")
            recursive_unique = cur.fetchone()[0]

            cur.execute("SELECT COUNT(*) FROM creator_network_edges")
            network_edges = cur.fetchone()[0]

            # Reconcile raw total: at least equal to direct_unique + total jobs raw
            effective_raw = max(jobs_raw, direct_unique)

            # Stage 3: Thematically relevant creators
            cur.execute("""
                SELECT COUNT(DISTINCT c.creator_id)
                FROM creators c
                LEFT JOIN creator_topics t ON c.creator_id = t.creator_id
                LEFT JOIN creator_sponsors s ON c.creator_id = s.creator_id
                WHERE (t.prop_trading_relevance_score > 0 OR t.futures_relevance_score > 0 OR t.forex_relevance_score > 0 OR t.trading_asset_class != 'UNKNOWN')
                   OR s.is_prop_firm = 1
            """)
            thematic_matches = cur.fetchone()[0]

            # Stage 4: Active vs. Dormant vs. Unknown Creators
            cur.execute("""
                SELECT 
                    SUM(CASE WHEN p.audience_reach_grade IN ('A', 'B', 'C') THEN 1 ELSE 0 END) AS active_cnt,
                    SUM(CASE WHEN p.audience_reach_grade = 'DEAD' THEN 1 ELSE 0 END) AS dormant_cnt,
                    SUM(CASE WHEN p.audience_reach_grade IS NULL THEN 1 ELSE 0 END) AS unknown_cnt
                FROM creator_platform_accounts a
                LEFT JOIN creator_performance_snapshots p ON a.account_id = p.account_id
            """)
            row_act = cur.fetchone()
            active_creators = row_act[0] or 0
            dormant_creators = row_act[1] or 0
            unknown_reach = row_act[2] or 0

            # Stage 5: Unique Creators with verified/syntax-valid business contact
            cur.execute("""
                SELECT COUNT(DISTINCT creator_id)
                FROM creator_business_contacts
                WHERE contact_type = 'EMAIL' AND (verification_status != 'TECHNICAL_FEED_OWNER' OR verification_status IS NULL)
            """)
            business_contacts = cur.fetchone()[0]

            # Stage 6: Relevant partnership invitations (Intent score >= 35)
            cur.execute("""
                SELECT COUNT(DISTINCT creator_id)
                FROM creator_partnership_invitations
                WHERE partnership_intent_score >= 35
            """)
            partnership_invites = cur.fetchone()[0]

            # Stage 7: Reviewed for outreach
            cur.execute("""
                SELECT COUNT(*) FROM creator_legal_reviews
                WHERE legal_review_status IN ('APPROVED', 'REJECTED')
            """)
            reviewed = cur.fetchone()[0]

            # Stage 8: Approved for outreach (§ 7 UWG)
            cur.execute("""
                SELECT COUNT(*) FROM creator_legal_reviews
                WHERE outreach_approved = 1
            """)
            approved = cur.fetchone()[0]

            # Calculated conversion rates based on the direct population
            c_unique = round((direct_unique / max(effective_raw, 1)) * 100, 1)
            c_thematic = round((thematic_matches / max(total_unique, 1)) * 100, 1)
            c_active = round((active_creators / max(total_unique, 1)) * 100, 1)
            c_contacts = round((business_contacts / max(total_unique, 1)) * 100, 1)
            c_intent = round((partnership_invites / max(total_unique, 1)) * 100, 1)

            return {
                "raw_search_results": effective_raw,
                "unique_creators": total_unique,
                "direct_discovery_creators": direct_unique,
                "recursive_network_creators": recursive_unique,
                "network_edges_tracked": network_edges,
                "thematically_relevant": thematic_matches,
                "active_creators": active_creators,
                "dormant_creators": dormant_creators,
                "unknown_reach_creators": unknown_reach,
                "creators_with_business_contacts": business_contacts,
                "partnership_opportunities": partnership_invites,
                "reviewed_for_outreach": reviewed,
                "outreach_approved": approved,
                "conversion_rates": {
                    "raw_to_unique_pct": c_unique,
                    "unique_to_thematic_pct": c_thematic,
                    "unique_to_active_pct": c_active,
                    "unique_to_contact_pct": c_contacts,
                    "unique_to_intent_pct": c_intent
                }
            }

    # Backward compatibility alias
    get_global_funnel = get_lifetime_funnel

    def get_platform_funnel(self, platform_name: str) -> Dict[str, Any]:
        """
        Computes the discovery funnel strictly for a single platform.
        """
        with self.repo._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT COUNT(DISTINCT a.creator_id)
                FROM creator_platform_accounts a
                WHERE a.platform LIKE ?
            """, (f"%{platform_name}%",))
            accounts_count = cur.fetchone()[0]

            cur.execute("""
                SELECT COUNT(DISTINCT bc.creator_id)
                FROM creator_business_contacts bc
                JOIN creator_platform_accounts a ON bc.creator_id = a.creator_id
                WHERE a.platform LIKE ? AND bc.contact_type = 'EMAIL'
                  AND (bc.verification_status != 'TECHNICAL_FEED_OWNER' OR bc.verification_status IS NULL)
            """, (f"%{platform_name}%",))
            contacts_count = cur.fetchone()[0]

            cur.execute("""
                SELECT COUNT(DISTINCT i.creator_id)
                FROM creator_partnership_invitations i
                JOIN creator_platform_accounts a ON i.creator_id = a.creator_id
                WHERE a.platform LIKE ? AND i.partnership_intent_score >= 35
            """, (f"%{platform_name}%",))
            intent_count = cur.fetchone()[0]

            return {
                "platform": platform_name,
                "accounts": accounts_count,
                "business_contacts": contacts_count,
                "contact_rate_pct": round((contacts_count / max(accounts_count, 1)) * 100, 1),
                "partnership_opportunities": intent_count
            }

    def get_platform_efficiency_matrix(self) -> List[Dict[str, Any]]:
        """
        Calculates efficiency, contact yields, and error rates per platform,
        transparently flagging untested or idle adapters.
        """
        platforms = [
            ("YouTube", True),
            ("Substack", True),
            ("Podcast", True),
            ("Bluesky", True),
            ("GitHub", True),
            ("Telegram", True),
            ("Reddit", False),
            ("TradingView", False),
            ("Financial Blogs", False)
        ]
        matrix = []

        with self.repo._get_connection() as conn:
            cur = conn.cursor()

            for plat, is_active in platforms:
                cur.execute("SELECT COUNT(*) FROM creator_platform_accounts WHERE platform LIKE ?", (f"%{plat}%",))
                total_accounts = cur.fetchone()[0]

                cur.execute("""
                    SELECT COUNT(DISTINCT bc.contact_value)
                    FROM creator_business_contacts bc
                    JOIN creator_platform_accounts a ON bc.creator_id = a.creator_id
                    WHERE a.platform LIKE ? AND bc.contact_type = 'EMAIL'
                      AND (bc.verification_status != 'TECHNICAL_FEED_OWNER' OR bc.verification_status IS NULL)
                """, (f"%{plat}%",))
                contacts = cur.fetchone()[0]

                cur.execute("""
                    SELECT COUNT(DISTINCT i.creator_id)
                    FROM creator_partnership_invitations i
                    JOIN creator_platform_accounts a ON i.creator_id = a.creator_id
                    WHERE a.platform LIKE ? AND i.partnership_intent_score >= 50
                """, (f"%{plat}%",))
                high_intent = cur.fetchone()[0]

                cur.execute("SELECT COUNT(*) FROM dead_letter_queue WHERE platform LIKE ?", (f"%{plat}%",))
                errors = cur.fetchone()[0]

                if total_accounts > 0:
                    contact_rate = f"{round((contacts / total_accounts) * 100, 1)}%"
                    error_rate = f"{round((errors / (total_accounts + errors)) * 100, 1)}%"
                    status = "🟢 OPERATIONAL"
                elif is_active:
                    contact_rate = "N/A"
                    error_rate = "N/A"
                    status = "🟢 READY (0 runs)"
                else:
                    contact_rate = "N/A"
                    error_rate = "N/A"
                    status = "⚪ UNTESTED / IDLE"

                matrix.append({
                    "platform": plat,
                    "accounts_captured": total_accounts,
                    "business_contacts": contacts,
                    "contact_discovery_rate": contact_rate,
                    "high_intent_leads": high_intent,
                    "error_rate": error_rate,
                    "status": status
                })

        return matrix
