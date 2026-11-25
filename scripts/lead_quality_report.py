"""
Internal Lead Quality Report (Read-Only).

Reads the local Lead-DB strictly in SQLite read-only mode (URI ``mode=ro``)
and outputs aggregated quality & compliance metrics without exposing PII
(no names, handles, emails, or URLs). Optionally includes a list of
YELLOW leads (IDs and non-PII reasons only) for owner review.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union

# Allow running directly via `python scripts/lead_quality_report.py`
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from config.settings import default_settings  # noqa: E402
from core.email_extractor import EMAIL_REGEX  # noqa: E402


def open_readonly_connection(db_path: Union[Path, str]) -> sqlite3.Connection:
    """
    Opens an existing SQLite database strictly in read-only mode using URI ``mode=ro``.

    Raises:
        TypeError: If ``db_path`` is not a Path or str.
        FileNotFoundError: If ``db_path`` does not exist.
        ValueError: If ``db_path`` is not a regular file.
    """
    if not isinstance(db_path, (Path, str)):
        raise TypeError(f"db_path must be a Path or str, got {type(db_path).__name__}")

    path = Path(db_path)
    if not path.exists():
        raise FileNotFoundError(f"Database file not found: {path}")
    if not path.is_file():
        raise ValueError(f"Database path is not a file: {path}")

    uri = f"{path.resolve().as_uri()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn


def _pct(part: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return round((part / total) * 100.0, 2)


def _fetch_unique_leads_count(cur: sqlite3.Cursor) -> int:
    cur.execute("SELECT COUNT(DISTINCT creator_id) FROM creators")
    return int(cur.fetchone()[0] or 0)


def _fetch_legal_distribution(cur: sqlite3.Cursor, total_leads: int) -> Dict[str, Any]:
    cur.execute(
        """
        SELECT
            COALESCE(NULLIF(UPPER(TRIM(r.legal_category)), ''), 'UNREVIEWED') AS category,
            COUNT(DISTINCT c.creator_id) AS cnt
        FROM creators c
        LEFT JOIN creator_legal_reviews r ON c.creator_id = r.creator_id
        GROUP BY category
        """
    )
    counts = {"GREEN": 0, "YELLOW": 0, "RED": 0, "UNREVIEWED": 0}
    for row in cur.fetchall():
        cat = row["category"]
        cnt = int(row["cnt"] or 0)
        if cat in counts:
            counts[cat] += cnt
        else:
            counts["UNREVIEWED"] += cnt

    return {
        key: {"count": val, "pct": _pct(val, total_leads)}
        for key, val in counts.items()
    }


def _fetch_audit_trail_completeness(cur: sqlite3.Cursor, total_leads: int) -> Dict[str, Any]:
    """
    Checks completeness of § 7 UWG audit trail per unique lead:
    at least one invitation with non-empty invitation_statement, proof_snippet, and source_url.
    """
    cur.execute(
        """
        SELECT COUNT(DISTINCT c.creator_id)
        FROM creators c
        INNER JOIN creator_partnership_invitations i ON c.creator_id = i.creator_id
        WHERE TRIM(COALESCE(i.invitation_statement, '')) != ''
          AND TRIM(COALESCE(i.proof_snippet, '')) != ''
          AND TRIM(COALESCE(i.source_url, '')) != ''
        """
    )
    complete_count = int(cur.fetchone()[0] or 0)
    incomplete_count = max(0, total_leads - complete_count)
    return {
        "complete_count": complete_count,
        "incomplete_count": incomplete_count,
        "completeness_rate_pct": _pct(complete_count, total_leads),
    }


def _fetch_opt_out_stats(cur: sqlite3.Cursor, total_leads: int) -> Dict[str, Any]:
    cur.execute(
        """
        SELECT COUNT(DISTINCT c.creator_id)
        FROM creators c
        INNER JOIN creator_legal_reviews r ON c.creator_id = r.creator_id
        WHERE r.do_not_contact = 1 OR r.opt_out_timestamp IS NOT NULL
        """
    )
    opt_out_count = int(cur.fetchone()[0] or 0)
    return {
        "opt_out_count": opt_out_count,
        "opt_out_rate_pct": _pct(opt_out_count, total_leads),
    }


def _fetch_platform_coverage(cur: sqlite3.Cursor, total_leads: int) -> Dict[str, Any]:
    cur.execute(
        """
        SELECT
            platform,
            COUNT(DISTINCT creator_id) AS unique_leads,
            COUNT(*) AS accounts_count
        FROM creator_platform_accounts
        GROUP BY platform
        ORDER BY unique_leads DESC, platform ASC
        """
    )
    by_platform: List[Dict[str, Any]] = []
    total_accounts = 0
    for row in cur.fetchall():
        unique_leads = int(row["unique_leads"] or 0)
        accounts_count = int(row["accounts_count"] or 0)
        total_accounts += accounts_count
        by_platform.append(
            {
                "platform": row["platform"],
                "unique_leads": unique_leads,
                "share_of_leads_pct": _pct(unique_leads, total_leads),
                "accounts_count": accounts_count,
            }
        )

    return {
        "platforms_count": len(by_platform),
        "total_accounts_count": total_accounts,
        "by_platform": by_platform,
    }


def _fetch_target_audience_share(cur: sqlite3.Cursor, total_leads: int) -> Dict[str, Any]:
    """
    Computes share of leads matching Trading / Finance / Prop-Trading target audience.
    """
    cur.execute(
        """
        SELECT COUNT(DISTINCT c.creator_id)
        FROM creators c
        LEFT JOIN creator_topics t ON c.creator_id = t.creator_id
        LEFT JOIN creator_sponsors s ON c.creator_id = s.creator_id
        WHERE (
            (t.trading_asset_class IS NOT NULL AND UPPER(TRIM(t.trading_asset_class)) NOT IN ('', 'UNKNOWN'))
            OR COALESCE(t.prop_trading_relevance_score, 0) > 0
            OR COALESCE(t.forex_relevance_score, 0) > 0
            OR COALESCE(t.futures_relevance_score, 0) > 0
            OR COALESCE(t.crypto_relevance_score, 0) > 0
            OR COALESCE(t.investing_relevance_score, 0) > 0
            OR COALESCE(t.quant_finance_relevance_score, 0) > 0
            OR COALESCE(t.economics_relevance_score, 0) > 0
            OR COALESCE(t.algorithmic_trading_score, 0) > 0
            OR COALESCE(t.technical_analysis_score, 0) > 0
            OR COALESCE(t.fundamental_analysis_score, 0) > 0
        )
        OR COALESCE(s.is_prop_firm, 0) = 1
        """
    )
    matching_leads = int(cur.fetchone()[0] or 0)
    return {
        "matching_leads_count": matching_leads,
        "share_pct": _pct(matching_leads, total_leads),
    }


def _fetch_duplicate_rate(cur: sqlite3.Cursor, total_leads: int) -> Dict[str, Any]:
    """
    Detects potential duplicate creator records sharing the same normalized business email
    or the same (platform, platform_native_id) across distinct creator_id values.
    """
    duplicate_creator_ids = set()

    # Duplicate emails across different creator_ids (keep earliest/lexicographically first)
    cur.execute(
        """
        SELECT LOWER(TRIM(contact_value)) AS norm_email,
               GROUP_CONCAT(DISTINCT creator_id) AS creator_ids
        FROM creator_business_contacts
        WHERE UPPER(contact_type) = 'EMAIL'
          AND TRIM(COALESCE(contact_value, '')) != ''
        GROUP BY norm_email
        HAVING COUNT(DISTINCT creator_id) > 1
        """
    )
    for row in cur.fetchall():
        ids = sorted(cid for cid in (row["creator_ids"] or "").split(",") if cid)
        duplicate_creator_ids.update(ids[1:])

    # Duplicate platform native IDs across different creator_ids
    cur.execute(
        """
        SELECT LOWER(TRIM(platform)) AS norm_platform,
               TRIM(platform_native_id) AS native_id,
               GROUP_CONCAT(DISTINCT creator_id) AS creator_ids
        FROM creator_platform_accounts
        WHERE TRIM(COALESCE(platform_native_id, '')) != ''
        GROUP BY norm_platform, native_id
        HAVING COUNT(DISTINCT creator_id) > 1
        """
    )
    for row in cur.fetchall():
        ids = sorted(cid for cid in (row["creator_ids"] or "").split(",") if cid)
        duplicate_creator_ids.update(ids[1:])

    duplicate_count = len(duplicate_creator_ids)
    return {
        "duplicate_leads_count": duplicate_count,
        "duplicate_rate_pct": _pct(duplicate_count, total_leads),
    }


def _sanitize_reason(reason: str) -> str:
    """
    Normalizes whitespace and redacts email addresses from free-text review reasons.
    """
    cleaned = " ".join(reason.split())
    return EMAIL_REGEX.sub("[REDACTED_EMAIL]", cleaned)


def _fetch_yellow_leads(cur: sqlite3.Cursor) -> List[Dict[str, Any]]:
    """
    Returns YELLOW leads with ONLY creator_id and non-PII review reasons.
    """
    cur.execute(
        """
        SELECT
            c.creator_id,
            r.legal_review_status,
            r.contact_permission_basis,
            r.contact_restriction_reason,
            i.offer_scope_match,
            i.partnership_intent_score
        FROM creators c
        INNER JOIN creator_legal_reviews r ON c.creator_id = r.creator_id
        LEFT JOIN creator_partnership_invitations i ON c.creator_id = i.creator_id
        WHERE UPPER(TRIM(r.legal_category)) = 'YELLOW'
        ORDER BY c.creator_id ASC
        """
    )
    by_id: Dict[str, List[str]] = {}
    for row in cur.fetchall():
        cid = row["creator_id"]
        reasons = by_id.setdefault(cid, [])
        if row["contact_restriction_reason"]:
            reason = _sanitize_reason(str(row["contact_restriction_reason"]))
            if reason and reason not in reasons:
                reasons.append(reason)
        if row["legal_review_status"]:
            status_note = f"Review-Status: {row['legal_review_status']}"
            if status_note not in reasons:
                reasons.append(status_note)
        if row["offer_scope_match"]:
            scope_note = f"Scope-Match: {row['offer_scope_match']}"
            if scope_note not in reasons:
                reasons.append(scope_note)
        if row["partnership_intent_score"] is not None:
            score_note = f"Intent-Score: {int(row['partnership_intent_score'])}/100"
            if score_note not in reasons:
                reasons.append(score_note)
        if not reasons:
            reasons.append("Manuelle Einzelfallpruefung erforderlich (YELLOW)")

    return [{"creator_id": cid, "reasons": reasons} for cid, reasons in by_id.items()]


def generate_lead_quality_report(
    db_path: Union[Path, str],
    include_yellow: bool = True,
) -> Dict[str, Any]:
    """
    Generates an aggregated lead quality report from the SQLite database in read-only mode.
    """
    with contextlib.closing(open_readonly_connection(db_path)) as conn:
        cur = conn.cursor()
        total_leads = _fetch_unique_leads_count(cur)
        report: Dict[str, Any] = {
            "read_only_mode": True,
            "unique_leads_count": total_leads,
            "legal_distribution": _fetch_legal_distribution(cur, total_leads),
            "audit_trail_completeness": _fetch_audit_trail_completeness(cur, total_leads),
            "opt_out": _fetch_opt_out_stats(cur, total_leads),
            "platform_coverage": _fetch_platform_coverage(cur, total_leads),
            "target_audience_trading_finance_prop": _fetch_target_audience_share(cur, total_leads),
            "duplicates": _fetch_duplicate_rate(cur, total_leads),
        }
        if include_yellow:
            report["yellow_leads"] = _fetch_yellow_leads(cur)
    return report


def format_report_markdown(report: Dict[str, Any]) -> str:
    """
    Formats the aggregated lead quality report as Markdown (strictly without PII).
    """
    legal = report["legal_distribution"]
    audit = report["audit_trail_completeness"]
    opt_out = report["opt_out"]
    platforms = report["platform_coverage"]
    audience = report["target_audience_trading_finance_prop"]
    dups = report["duplicates"]

    lines: List[str] = [
        "# Interner Lead-Qualitaetsbericht (Read-Only)",
        "",
        "## Aggregierte Kennzahlen",
        "",
        f"- **Eindeutige Leads:** {report['unique_leads_count']}",
        (
            f"- **Verteilung Gruen / Gelb / Rot / Ungeprueft:** "
            f"Gruen {legal['GREEN']['count']} ({legal['GREEN']['pct']:.2f}%), "
            f"Gelb {legal['YELLOW']['count']} ({legal['YELLOW']['pct']:.2f}%), "
            f"Rot {legal['RED']['count']} ({legal['RED']['pct']:.2f}%), "
            f"Ungeprueft {legal['UNREVIEWED']['count']} ({legal['UNREVIEWED']['pct']:.2f}%)"
        ),
        (
            f"- **Vollstaendigkeit Audit Trail:** "
            f"{audit['complete_count']}/{report['unique_leads_count']} "
            f"({audit['completeness_rate_pct']:.2f}%)"
        ),
        f"- **Opt-out-Quote:** {opt_out['opt_out_count']} ({opt_out['opt_out_rate_pct']:.2f}%)",
        (
            f"- **Anteil Zielgruppe Trading/Finance/Prop:** "
            f"{audience['matching_leads_count']} ({audience['share_pct']:.2f}%)"
        ),
        f"- **Duplikatrate:** {dups['duplicate_leads_count']} ({dups['duplicate_rate_pct']:.2f}%)",
        "",
        f"## Plattformabdeckung ({platforms['platforms_count']} Plattformen, {platforms['total_accounts_count']} Accounts)",
        "",
    ]

    if platforms["by_platform"]:
        lines.append("| Plattform | Eindeutige Leads | Anteil Leads | Accounts |")
        lines.append("|---|---:|---:|---:|")
        for entry in platforms["by_platform"]:
            lines.append(
                f"| {entry['platform']} | {entry['unique_leads']} | "
                f"{entry['share_of_leads_pct']:.2f}% | {entry['accounts_count']} |"
            )
    else:
        lines.append("_Keine Plattform-Accounts vorhanden._")

    if "yellow_leads" in report:
        lines.extend(["", "## Gelb-Leads zur Einzelfallpruefung (nur IDs und Gruende)", ""])
        yellow_leads = report["yellow_leads"]
        if yellow_leads:
            lines.append("| Lead-ID | Gruende |")
            lines.append("|---|---|")
            for item in yellow_leads:
                reasons_text = "; ".join(item["reasons"]).replace("|", "\\|")
                lines.append(f"| `{item['creator_id']}` | {reasons_text} |")
        else:
            lines.append("_Keine Gelb-Leads vorhanden._")

    lines.append("")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only Lead Quality Report (aggregated metrics only, no PII)."
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=default_settings.data_dir / "omni_creators_master.db",
        help="Path to SQLite database (opened with mode=ro).",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format (default: markdown).",
    )
    parser.add_argument(
        "--no-yellow",
        action="store_true",
        help="Omit the optional list of YELLOW lead IDs and reasons.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional file path to write the report.",
    )
    args = parser.parse_args(argv)

    report = generate_lead_quality_report(args.db, include_yellow=not args.no_yellow)
    rendered = (
        json.dumps(report, indent=2, ensure_ascii=False)
        if args.format == "json"
        else format_report_markdown(report)
    )

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
