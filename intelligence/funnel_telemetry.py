"""
Discovery Funnel & Platform Efficiency Telemetry Engine.
Calculates multi-stage conversion funnels (Global & Per-Platform) and operational efficiency metrics.
"""
from typing import Dict, List, Any, Optional
import sqlite3
from database.storage_master import MasterLeadRepository


class DiscoveryFunnelTelemetry:
    """
    Computes real-time funnel stages, drop-off rates, and platform efficiency matrices.
    """

    def __init__(self, repo: Optional[MasterLeadRepository] = None):
        self.repo = repo or MasterLeadRepository()

    def get_global_funnel(self) -> Dict[str, Any]:
        """
        Computes the complete end-to-end global discovery funnel stages.
        """
        with self.repo._get_connection() as conn:
            cur = conn.cursor()

            # Stage 1: Raw search results discovered
            cur.execute("SELECT COALESCE(SUM(results_found), 0) FROM discovery_jobs")
            raw_results = cur.fetchone()[0]

            # Stage 2: Unique creators
            cur.execute("SELECT COUNT(*) FROM creators")
            unique_creators = cur.fetchone()[0]

            # Stage 3: Thematically relevant creators
            cur.execute("""
                SELECT COUNT(DISTINCT creator_id) FROM creator_topics
                WHERE prop_trading_relevance_score > 0 OR futures_relevance_score > 0 OR forex_relevance_score > 0
            """)
            thematic_matches = cur.fetchone()[0]
            if thematic_matches == 0 and unique_creators > 0:
                # Fallback: Count creators associated with prop firm sponsors or topics
                cur.execute("SELECT COUNT(DISTINCT creator_id) FROM creator_sponsors")
                thematic_matches = cur.fetchone()[0] or unique_creators

            # Stage 4: Active creators (Grade A, B, or C)
            cur.execute("""
                SELECT COUNT(DISTINCT a.creator_id)
                FROM creator_platform_accounts a
                JOIN creator_performance_snapshots p ON a.account_id = p.account_id
                WHERE p.audience_reach_grade IN ('A', 'B', 'C')
            """)
            active_creators = cur.fetchone()[0]

            # Stage 5: Available business contacts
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

            # Calculate conversion rates
            c_unique = round((unique_creators / max(raw_results, 1)) * 100, 1)
            c_contacts = round((business_contacts / max(unique_creators, 1)) * 100, 1)
            c_intent = round((partnership_invites / max(unique_creators, 1)) * 100, 1)

            return {
                "raw_search_results": raw_results,
                "unique_creators": unique_creators,
                "thematically_relevant": thematic_matches,
                "active_creators": active_creators,
                "creators_with_business_contacts": business_contacts,
                "partnership_opportunities": partnership_invites,
                "reviewed_for_outreach": reviewed,
                "outreach_approved": approved,
                "conversion_rates": {
                    "raw_to_unique_pct": c_unique,
                    "unique_to_contact_pct": c_contacts,
                    "unique_to_intent_pct": c_intent
                }
            }

    def get_platform_efficiency_matrix(self) -> List[Dict[str, Any]]:
        """
        Calculates efficiency, contact yields, and error rates per platform.
        """
        platforms = ["YouTube", "Substack", "Podcast", "Telegram", "Bluesky", "GitHub", "Reddit"]
        matrix = []

        with self.repo._get_connection() as conn:
            cur = conn.cursor()

            for plat in platforms:
                # Total accounts on this platform
                cur.execute("SELECT COUNT(*) FROM creator_platform_accounts WHERE platform LIKE ?", (f"%{plat}%",))
                total_accounts = cur.fetchone()[0]

                # Business contacts found
                cur.execute("""
                    SELECT COUNT(DISTINCT bc.contact_value)
                    FROM creator_business_contacts bc
                    JOIN creator_platform_accounts a ON bc.account_id = a.account_id
                    WHERE a.platform LIKE ? AND bc.contact_type = 'EMAIL'
                """, (f"%{plat}%",))
                contacts = cur.fetchone()[0]

                # High intent leads (score >= 50)
                cur.execute("""
                    SELECT COUNT(DISTINCT i.creator_id)
                    FROM creator_partnership_invitations i
                    JOIN creator_platform_accounts a ON i.creator_id = a.creator_id
                    WHERE a.platform LIKE ? AND i.partnership_intent_score >= 50
                """, (f"%{plat}%",))
                high_intent = cur.fetchone()[0]

                # Dead letter errors for this platform
                cur.execute("SELECT COUNT(*) FROM dead_letter_queue WHERE platform LIKE ?", (f"%{plat}%",))
                errors = cur.fetchone()[0]

                contact_rate = round((contacts / max(total_accounts, 1)) * 100, 1) if total_accounts > 0 else 0.0
                error_rate = round((errors / max(total_accounts + errors, 1)) * 100, 1)

                # Status determination
                if total_accounts > 0:
                    status = "🟢 OPERATIONAL"
                elif plat in ("Bluesky", "GitHub"):
                    status = "🟢 READY"
                elif plat == "Reddit":
                    status = "🟡 PARTIAL"
                else:
                    status = "⚪ IDLE"

                matrix.append({
                    "platform": plat,
                    "accounts_captured": total_accounts,
                    "business_contacts": contacts,
                    "contact_discovery_rate": f"{contact_rate}%",
                    "high_intent_leads": high_intent,
                    "error_rate": f"{error_rate}%",
                    "status": status
                })

        return matrix
