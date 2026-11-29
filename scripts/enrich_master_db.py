"""Enrich existing leads & contacts in omni_creators_master.db.

Adds/updates deliverability verification (Syntax, DoH MX/SPF/DMARC, optional SMTP)
for contacts in `creator_business_contacts` and optionally runs cross-platform
handle OSINT without disturbing the running crawler (uses WAL-safe timeouts).
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from intelligence.email_verifier import verify_email  # noqa: E402
from intelligence.social_osint import enrich_handle_osint  # noqa: E402

DEFAULT_DB = ROOT / "data" / "omni_creators_master.db"


def enrich_contacts(
    db_path: Path = DEFAULT_DB,
    limit: int = 100,
    probe_smtp: bool = False,
    dry_run: bool = False,
) -> Dict[str, Any]:
    if not db_path.exists():
        raise FileNotFoundError(f"DB not found: {db_path}")

    conn = sqlite3.connect(str(db_path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    rows = cur.execute(
        """
        SELECT contact_id, contact_value, verification_status
        FROM creator_business_contacts
        WHERE LOWER(contact_type) = 'email'
          AND (verification_status IS NULL OR (verification_status NOT LIKE 'verified_mx_%' AND verification_status NOT LIKE 'invalid_%'))
        ORDER BY contact_id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()

    stats = {"checked": 0, "valid_mx": 0, "invalid": 0, "avg_score": 0.0}
    scores: List[int] = []
    for row in rows:
        res = verify_email(row["contact_value"], probe_smtp=probe_smtp)
        stats["checked"] += 1
        scores.append(res.deliverability_score)
        if res.has_mx and not res.disposable:
            stats["valid_mx"] += 1
            new_status = f"verified_mx_{res.deliverability_score}"
        else:
            stats["invalid"] += 1
            new_status = f"invalid_{res.deliverability_score}"

        if not dry_run:
            cur.execute(
                """
                UPDATE creator_business_contacts
                SET email_syntax_valid = ?,
                    email_domain_has_mx = ?,
                    verification_status = ?,
                    confidence_score = ?,
                    verified_at = datetime('now')
                WHERE contact_id = ?
                """,
                (1 if res.syntax_valid else 0, 1 if res.has_mx else 0, new_status, res.deliverability_score / 100.0, row["contact_id"]),
            )

    if not dry_run:
        conn.commit()
    conn.close()
    stats["avg_score"] = round(sum(scores) / len(scores), 1) if scores else 0.0
    return stats


def sample_osint_enrichment(db_path: Path = DEFAULT_DB, limit: int = 10) -> List[Dict[str, Any]]:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=15.0)
    rows = conn.execute(
        "SELECT handle FROM creator_platform_accounts WHERE handle IS NOT NULL AND handle != '' ORDER BY account_id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    conn.close()
    return [enrich_handle_osint(r[0]) for r in rows]


def main() -> None:
    ap = argparse.ArgumentParser(description="Enrich contacts in omni_creators_master.db")
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--probe-smtp", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    res = enrich_contacts(db_path=args.db, limit=args.limit, probe_smtp=args.probe_smtp, dry_run=args.dry_run)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
