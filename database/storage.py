"""
Storage repository for managing leads in SQLite and exporting to JSON / CSV.
"""
import sqlite3
import json
import csv
from pathlib import Path
from typing import List, Optional, Dict, Any
from core.models import (
    Lead,
    LegalCategory,
    LegalReviewStatus,
    Platform,
    PartnershipType,
    IntentScoreBreakdown,
)
from config.settings import default_settings


class LeadRepository:
    """
    Manages persistence of leads with complete audit trails.
    """

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or default_settings.database_path
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        schema_path = Path(__file__).parent / "schema.sql"
        if schema_path.exists():
            with open(schema_path, "r", encoding="utf-8") as f:
                schema_sql = f.read()
            with self._get_connection() as conn:
                conn.executescript(schema_sql)

    def save_lead(self, lead: Lead) -> int:
        """
        Inserts or updates a lead based on business_email and creator_name.
        """
        breakdown_str = json.dumps(lead.score_breakdown.model_dump()) if lead.score_breakdown else None
        
        with self._get_connection() as conn:
            cur = conn.cursor()
            
            # Check if email is already in opt-out registry
            cur.execute("SELECT 1 FROM opt_out_registry WHERE email = ?", (lead.business_email.lower(),))
            if cur.fetchone():
                lead.opt_out_status = True
                lead.legal_category = LegalCategory.RED
                lead.legal_review_status = LegalReviewStatus.REJECTED
                lead.notes = "[Widerspruch] E-Mail befindet sich in der Opt-Out-Sperrliste."

            # Check if already exists
            cur.execute(
                "SELECT id FROM leads WHERE business_email = ? OR (creator_name = ? AND platform = ?)",
                (lead.business_email.lower(), lead.creator_name, lead.platform.value)
            )
            row = cur.fetchone()
            
            if row:
                lead_id = row["id"]
                cur.execute("""
                    UPDATE leads SET
                        creator_name = ?,
                        platform = ?,
                        channel_or_profile_url = ?,
                        business_email = ?,
                        partnership_statement = ?,
                        source_url = ?,
                        proof_snippet = ?,
                        screenshot_path = ?,
                        discovery_date = ?,
                        partnership_type = ?,
                        partnership_intent_score = ?,
                        score_breakdown_json = ?,
                        legal_category = ?,
                        legal_review_status = ?,
                        opt_out_status = ?,
                        outreach_status = ?,
                        notes = ?,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                """, (
                    lead.creator_name,
                    lead.platform.value,
                    lead.channel_or_profile_url,
                    lead.business_email.lower(),
                    lead.partnership_statement,
                    lead.source_url,
                    lead.proof_snippet,
                    lead.screenshot_path,
                    lead.discovery_date,
                    lead.partnership_type.value,
                    lead.partnership_intent_score,
                    breakdown_str,
                    lead.legal_category.value,
                    lead.legal_review_status.value,
                    1 if lead.opt_out_status else 0,
                    lead.outreach_status,
                    lead.notes,
                    lead_id
                ))
            else:
                cur.execute("""
                    INSERT INTO leads (
                        creator_name, platform, channel_or_profile_url, business_email,
                        partnership_statement, source_url, proof_snippet, screenshot_path,
                        discovery_date, partnership_type, partnership_intent_score,
                        score_breakdown_json, legal_category, legal_review_status,
                        opt_out_status, outreach_status, notes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    lead.creator_name,
                    lead.platform.value,
                    lead.channel_or_profile_url,
                    lead.business_email.lower(),
                    lead.partnership_statement,
                    lead.source_url,
                    lead.proof_snippet,
                    lead.screenshot_path,
                    lead.discovery_date,
                    lead.partnership_type.value,
                    lead.partnership_intent_score,
                    breakdown_str,
                    lead.legal_category.value,
                    lead.legal_review_status.value,
                    1 if lead.opt_out_status else 0,
                    lead.outreach_status,
                    lead.notes
                ))
                lead_id = cur.lastrowid
                
            lead.id = lead_id
            return lead_id

    def get_lead_by_id(self, lead_id: int) -> Optional[Lead]:
        with self._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM leads WHERE id = ?", (lead_id,))
            row = cur.fetchone()
            if row:
                return self._row_to_lead(row)
        return None

    def list_leads(
        self,
        category: Optional[LegalCategory] = None,
        min_score: int = 0,
        limit: int = 1000
    ) -> List[Lead]:
        with self._get_connection() as conn:
            cur = conn.cursor()
            query = "SELECT * FROM leads WHERE partnership_intent_score >= ?"
            params: List[Any] = [min_score]
            
            if category:
                query += " AND legal_category = ?"
                params.append(category.value)
                
            query += " ORDER BY partnership_intent_score DESC LIMIT ?"
            params.append(limit)
            
            cur.execute(query, params)
            return [self._row_to_lead(r) for r in cur.fetchall()]

    def register_opt_out(self, email: str, reason: str = "Widerspruch gegen Kontaktaufnahme"):
        """
        Permanently registers an opt-out and flags any existing lead.
        """
        em = email.lower().strip()
        domain = em.partition("@")[2]
        with self._get_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO opt_out_registry (email, domain, reason) VALUES (?, ?, ?)",
                (em, domain, reason)
            )
            conn.execute("""
                UPDATE leads SET
                    opt_out_status = 1,
                    legal_category = 'RED',
                    legal_review_status = 'Rejected',
                    notes = '[OPT-OUT WIDERSPRUCH] Vom Creator am ' || CURRENT_TIMESTAMP || ' eingetragen'
                WHERE business_email = ?
            """, (em,))

    def export_to_csv(self, filepath: Path, category: Optional[LegalCategory] = None) -> int:
        leads = self.list_leads(category=category)
        filepath.parent.mkdir(parents=True, exist_ok=True)
        
        fieldnames = [
            "id", "creator_name", "platform", "business_email", "partnership_intent_score",
            "legal_category", "legal_review_status", "partnership_type",
            "partnership_statement", "proof_snippet", "source_url", "discovery_date",
            "channel_or_profile_url", "opt_out_status", "outreach_status", "notes"
        ]
        
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=";")
            writer.writeheader()
            for l in leads:
                d = l.to_dict()
                row = {k: d.get(k, "") for k in fieldnames}
                writer.writerow(row)
                
        return len(leads)

    def export_to_json(self, filepath: Path, category: Optional[LegalCategory] = None) -> int:
        leads = self.list_leads(category=category)
        filepath.parent.mkdir(parents=True, exist_ok=True)
        data = [l.to_dict() for l in leads]
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        return len(leads)

    def get_stats(self) -> Dict[str, Any]:
        with self._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM leads")
            total = cur.fetchone()[0]
            
            cur.execute("SELECT COUNT(*) FROM leads WHERE legal_category = 'GREEN'")
            green = cur.fetchone()[0]
            
            cur.execute("SELECT COUNT(*) FROM leads WHERE legal_category = 'YELLOW'")
            yellow = cur.fetchone()[0]
            
            cur.execute("SELECT COUNT(*) FROM leads WHERE legal_category = 'RED'")
            red = cur.fetchone()[0]
            
            cur.execute("SELECT COUNT(*) FROM opt_out_registry")
            opt_outs = cur.fetchone()[0]
            
            cur.execute("SELECT AVG(partnership_intent_score) FROM leads")
            avg_score = cur.fetchone()[0] or 0.0

            return {
                "total": total,
                "green": green,
                "yellow": yellow,
                "red": red,
                "opt_outs": opt_outs,
                "average_score": round(avg_score, 1)
            }

    def _row_to_lead(self, row: sqlite3.Row) -> Lead:
        breakdown = None
        if row["score_breakdown_json"]:
            try:
                b_dict = json.loads(row["score_breakdown_json"])
                breakdown = IntentScoreBreakdown(**b_dict)
            except Exception:
                pass
                
        return Lead(
            id=row["id"],
            creator_name=row["creator_name"],
            platform=Platform(row["platform"]),
            channel_or_profile_url=row["channel_or_profile_url"] or "",
            business_email=row["business_email"],
            partnership_statement=row["partnership_statement"],
            source_url=row["source_url"],
            proof_snippet=row["proof_snippet"] or "",
            screenshot_path=row["screenshot_path"],
            discovery_date=row["discovery_date"],
            partnership_type=PartnershipType(row["partnership_type"]),
            partnership_intent_score=row["partnership_intent_score"],
            score_breakdown=breakdown,
            legal_category=LegalCategory(row["legal_category"]),
            legal_review_status=LegalReviewStatus(row["legal_review_status"]),
            opt_out_status=bool(row["opt_out_status"]),
            outreach_status=row["outreach_status"] or "Not Contacted",
            notes=row["notes"] or ""
        )
