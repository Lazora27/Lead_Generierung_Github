"""
Database Migrations for Omni Creator Intelligence Engine.
Safely migrates existing SQLite schema to include provenance, recursive discovery,
and contact classification columns without data loss.
"""
import sys
import sqlite3
from pathlib import Path
from typing import Optional

# Ensure project root in sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))
from config.settings import default_settings


def run_migrations(db_path: Optional[Path] = None):
    target_path = db_path or (default_settings.data_dir / "omni_creators_master.db")
    if not target_path.exists():
        return

    conn = sqlite3.connect(str(target_path))
    cur = conn.cursor()

    # 1. Check columns in `creators`
    cur.execute("PRAGMA table_info(creators)")
    creator_cols = [col[1] for col in cur.fetchall()]
    
    new_creator_columns = [
        ("discovery_parent_id", "VARCHAR(36)"),
        ("discovery_root_keyword", "TEXT"),
        ("discovery_depth", "INTEGER DEFAULT 0"),
        ("discovery_path", "TEXT"),
        ("network_expansion_yield", "INTEGER DEFAULT 0"),
        ("discovery_source_confidence", "REAL DEFAULT 1.0"),
    ]
    for col_name, col_type in new_creator_columns:
        if col_name not in creator_cols:
            cur.execute(f"ALTER TABLE creators ADD COLUMN {col_name} {col_type}")

    # 2. Check columns in `creator_business_contacts`
    cur.execute("PRAGMA table_info(creator_business_contacts)")
    contact_cols = [col[1] for col in cur.fetchall()]

    new_contact_columns = [
        ("verification_status", "VARCHAR(32) DEFAULT 'SYNTAX_VALIDATED'"),
        ("provenance", "VARCHAR(32) DEFAULT 'OBSERVED'"),
        ("confidence_score", "REAL DEFAULT 1.0"),
    ]
    for col_name, col_type in new_contact_columns:
        if col_name not in contact_cols:
            cur.execute(f"ALTER TABLE creator_business_contacts ADD COLUMN {col_name} {col_type}")

    # 3. Check columns in `creator_network_edges`
    cur.execute("PRAGMA table_info(creator_network_edges)")
    edge_cols = [col[1] for col in cur.fetchall()]

    new_edge_columns = [
        ("target_handle", "TEXT"),
        ("confidence", "REAL DEFAULT 1.0"),
    ]
    for col_name, col_type in new_edge_columns:
        if col_name not in edge_cols:
            cur.execute(f"ALTER TABLE creator_network_edges ADD COLUMN {col_name} {col_type}")

    conn.commit()
    conn.close()


if __name__ == "__main__":
    run_migrations()
    print("Database migrations applied successfully.")
