"""
Master Data Exporter for the Omni Creator Intelligence Engine.
Generates multi-sheet Excel workbooks, clean CSVs, and audit reports from SQLite.
"""
from pathlib import Path
from typing import Optional, Dict, Any
import json
import sqlite3
import pandas as pd

from database.storage_master import MasterLeadRepository
from config.settings import default_settings


class MasterExporter:
    """
    Exports normalized relational tables into consolidated business workbooks.
    """

    def __init__(self, repo: Optional[MasterLeadRepository] = None):
        self.repo = repo or MasterLeadRepository()
        self.exports_dir = default_settings.exports_dir
        self.exports_dir.mkdir(parents=True, exist_ok=True)

    def export_excel(self, output_path: Optional[Path] = None, session_id: Optional[str] = None) -> Path:
        """
        Creates an executive Excel workbook with dedicated sheets.
        """
        target_path = output_path or (self.exports_dir / "omni_creators_master.xlsx")

        with self.repo._get_connection() as conn:
            # 1. Qualified Leads Summary
            df_leads = pd.read_sql_query("""
                SELECT 
                    c.creator_id,
                    c.canonical_name AS "Creator / Channel",
                    c.first_name AS "First Name",
                    c.business_country AS "Country",
                    a.platform AS "Platform",
                    a.handle AS "Handle",
                    a.canonical_url AS "Profile URL",
                    p.follower_count AS "Subscribers / Members",
                    p.recent_avg_views AS "Recent Avg Views",
                    p.views_to_sub_ratio AS "Views/Sub Ratio %",
                    p.audience_reach_grade AS "Reach Grade",
                    i.partnership_intent_score AS "Intent Score (0-100)",
                    i.offer_scope_match AS "Offer Match",
                    i.invitation_statement AS "Exact Invitation Statement",
                    r.legal_category AS "Legal Category",
                    r.outreach_approved AS "Outreach Approved (1=Yes)",
                    s.overall_lead_score AS "Overall Score",
                    s.lead_tier AS "Lead Tier"
                FROM creators c
                LEFT JOIN creator_platform_accounts a ON c.creator_id = a.creator_id
                LEFT JOIN creator_performance_snapshots p ON a.account_id = p.account_id
                LEFT JOIN creator_partnership_invitations i ON c.creator_id = i.creator_id
                LEFT JOIN creator_legal_reviews r ON c.creator_id = r.creator_id
                LEFT JOIN creator_scores s ON c.creator_id = s.creator_id
                ORDER BY s.overall_lead_score DESC NULLS LAST, p.follower_count DESC NULLS LAST
            """, conn)

            # 2. Business Contacts
            df_contacts = pd.read_sql_query("""
                SELECT 
                    c.canonical_name AS "Creator Name",
                    bc.contact_type AS "Type",
                    bc.contact_value AS "Contact Address / Handle",
                    bc.is_primary AS "Is Primary",
                    bc.contact_purpose AS "Purpose",
                    bc.source_url AS "Source URL",
                    lr.legal_category AS "Legal Category",
                    lr.outreach_approved AS "Approved for Outreach"
                FROM creator_business_contacts bc
                JOIN creators c ON bc.creator_id = c.creator_id
                LEFT JOIN creator_legal_reviews lr ON c.creator_id = lr.creator_id
                ORDER BY lr.legal_category ASC, c.canonical_name ASC
            """, conn)

            # 3. Prop Firm Fit Matrix
            df_fits = pd.read_sql_query("""
                SELECT 
                    c.canonical_name AS "Creator Name",
                    pf.prop_firm_name AS "Target Prop Firm / Angle",
                    pf.fit_score AS "Fit Score (0-100)",
                    pf.recommended_pitch AS "Tailored Pitch"
                FROM creator_prop_firm_fit pf
                JOIN creators c ON pf.creator_id = c.creator_id
                ORDER BY pf.fit_score DESC
            """, conn)

            # 4. Keyword Performance & Yield
            df_keywords = pd.read_sql_query("""
                SELECT 
                    t.parent_category AS "Category",
                    t.keyword_term AS "Keyword Term",
                    t.relevance_weight AS "Weight",
                    t.language AS "Lang",
                    p.search_count AS "Searches",
                    p.total_results_count AS "Total Results",
                    p.unique_creators_found AS "Unique Creators Found",
                    p.qualified_leads_count AS "Qualified Leads",
                    p.efficiency_score AS "Yield Efficiency Score"
                FROM keyword_taxonomy t
                LEFT JOIN keyword_performance p ON t.keyword_id = p.keyword_id
                ORDER BY p.efficiency_score DESC, t.relevance_weight DESC
            """, conn)

            # 5. Communities & Newsletters
            df_comm = pd.read_sql_query("""
                SELECT 
                    c.canonical_name AS "Creator / Owner",
                    comm.platform AS "Platform",
                    comm.community_name AS "Community Name",
                    comm.community_url AS "URL",
                    comm.member_count AS "Members",
                    comm.access_type AS "Access Type"
                FROM creator_communities comm
                JOIN creators c ON comm.creator_id = c.creator_id
            """, conn)

        telemetry = self.repo.get_latest_discovery_telemetry(session_id=session_id)

        # Write to Excel with openpyxl
        with pd.ExcelWriter(str(target_path), engine="openpyxl") as writer:
            df_leads.to_excel(writer, sheet_name="Qualified Leads", index=False)
            df_contacts.to_excel(writer, sheet_name="Business Contacts", index=False)
            df_fits.to_excel(writer, sheet_name="Prop Firm Matches", index=False)
            df_keywords.to_excel(writer, sheet_name="Keyword Yield", index=False)
            df_comm.to_excel(writer, sheet_name="Communities", index=False)
            if telemetry is not None:
                raw_truncated = telemetry.get("truncated_platforms")
                truncated_entries = (
                    [entry for entry in raw_truncated if isinstance(entry, dict)]
                    if isinstance(raw_truncated, list)
                    else []
                )
                if truncated_entries:
                    rows = [
                        {
                            "session_id": telemetry.get("session_id"),
                            "pagination_truncated": bool(telemetry.get("pagination_truncated", False)),
                            "platform": entry.get("platform"),
                            "query": entry.get("query"),
                            "max_pages": entry.get("max_pages"),
                            "limit": entry.get("limit"),
                            "collected": entry.get("collected"),
                        }
                        for entry in truncated_entries
                    ]
                else:
                    rows = [{
                        "session_id": telemetry.get("session_id"),
                        "pagination_truncated": bool(telemetry.get("pagination_truncated", False)),
                        "platform": None,
                        "query": None,
                        "max_pages": None,
                        "limit": None,
                        "collected": None,
                    }]
                pd.DataFrame(rows).to_excel(writer, sheet_name="Discovery Telemetry", index=False)

        return target_path

    def export_telemetry_json(
        self, output_path: Optional[Path] = None, session_id: Optional[str] = None
    ) -> Optional[Path]:
        """
        Exports persisted discovery telemetry (including pagination_truncated and truncated_platforms) to JSON.
        Removes any stale target file and returns None if no runtime telemetry has been persisted yet.
        """
        target_path = output_path or (self.exports_dir / "discovery_telemetry.json")
        telemetry = self.repo.get_latest_discovery_telemetry(session_id=session_id)
        if telemetry is None:
            if target_path.exists():
                target_path.unlink()
            return None
        target_path.parent.mkdir(parents=True, exist_ok=True)
        with open(target_path, "w", encoding="utf-8") as f:
            json.dump(telemetry, f, indent=2, ensure_ascii=False)
        return target_path

    def export_csv(self, output_path: Optional[Path] = None) -> Path:
        """
        Exports flat master leads CSV.
        """
        target_path = output_path or (self.exports_dir / "creators_master_export.csv")
        with self.repo._get_connection() as conn:
            df = pd.read_sql_query("""
                SELECT 
                    c.creator_id,
                    c.canonical_name,
                    c.first_name,
                    a.platform,
                    a.handle,
                    a.canonical_url,
                    p.follower_count,
                    p.recent_avg_views,
                    p.views_to_sub_ratio,
                    p.audience_reach_grade,
                    i.partnership_intent_score,
                    i.offer_scope_match,
                    r.legal_category,
                    r.outreach_approved,
                    s.overall_lead_score,
                    s.lead_tier
                FROM creators c
                LEFT JOIN creator_platform_accounts a ON c.creator_id = a.creator_id
                LEFT JOIN creator_performance_snapshots p ON a.account_id = p.account_id
                LEFT JOIN creator_partnership_invitations i ON c.creator_id = i.creator_id
                LEFT JOIN creator_legal_reviews r ON c.creator_id = r.creator_id
                LEFT JOIN creator_scores s ON c.creator_id = s.creator_id
                ORDER BY s.overall_lead_score DESC NULLS LAST
            """, conn)
            df.to_csv(str(target_path), index=False, encoding="utf-8-sig")

        return target_path
