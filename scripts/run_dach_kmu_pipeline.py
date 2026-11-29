"""End-to-End DACH KMU Lead Pipeline Runner.

Connects:
1. Google Maps DACH KMU Discovery (with or without website)
2. Website Health & Tech Audit (flags missing/outdated sites)
3. HTML Cleaner + Impressum Subpage Discovery + LiteLLM Contact Extraction
4. Multi-layer Email Verification (DoH MX/SPF/DMARC + optional SMTP)
5. UWG-compliant Outreach Draft Generation + Daily Throttle Plan
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from discovery.dach_kmu_maps_adapter import scrape_google_maps_kmu  # noqa: E402
from intelligence.email_verifier import verify_email  # noqa: E402
from intelligence.html_cleaner import discover_contact_subpages, html_to_clean_markdown  # noqa: E402
from intelligence.llm_extractor import extract_structured_contacts  # noqa: E402
from intelligence.outreach_sequencer import build_kmu_website_draft, plan_daily_throttle  # noqa: E402
from intelligence.website_auditor import audit_website  # noqa: E402


def _fetch_html(url: str, timeout: float = 8.0) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 Chrome/126.0 Safari/537.36"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read(300_000).decode("utf-8", errors="ignore")
    except Exception:
        return ""


def run_pipeline(
    category: str,
    city: str,
    max_results: int = 25,
    only_without_website: bool = False,
    probe_smtp: bool = False,
    out_dir: Path | None = None,
) -> Dict[str, Any]:
    leads = scrape_google_maps_kmu(
        category=category,
        city=city,
        max_results=max_results,
        only_without_website=only_without_website,
    )

    enriched: List[Dict[str, Any]] = []
    for lead in leads:
        row: Dict[str, Any] = lead.to_dict()
        audit = audit_website(lead.website)
        row["redesign_score"] = audit.redesign_score
        row["website_issues"] = "; ".join(audit.issues)
        row["detected_tech"] = ", ".join(audit.detected_tech)

        emails_found: List[str] = []
        if lead.website:
            html = _fetch_html(lead.website)
            pages_to_scan = [html] if html else []
            for sub in discover_contact_subpages(html, lead.website)[:2]:
                sub_html = _fetch_html(sub)
                if sub_html:
                    pages_to_scan.append(sub_html)
            combined_md = "\n\n".join(html_to_clean_markdown(h, max_chars=4000) for h in pages_to_scan)
            if combined_md.strip():
                ext = extract_structured_contacts(combined_md)
                emails_found.extend(ext.get("emails") or [])

        verified_emails = []
        best_score = 0
        for em in list(dict.fromkeys(emails_found))[:3]:
            vr = verify_email(em, probe_smtp=probe_smtp)
            verified_emails.append({"email": vr.email, "score": vr.deliverability_score, "mx": vr.has_mx})
            best_score = max(best_score, vr.deliverability_score)

        draft = build_kmu_website_draft(lead.name, category, city)
        row["emails_verified"] = verified_emails
        row["best_email"] = verified_emails[0]["email"] if verified_emails else ""
        row["email_score"] = best_score
        row["draft_subject"] = draft.subject
        row["draft_body"] = draft.body
        enriched.append(row)

    target_dir = out_dir or (ROOT / "exports" / "dach_kmu")
    target_dir.mkdir(parents=True, exist_ok=True)
    slug = f"{category}_{city}".lower().replace(" ", "_")
    json_path = target_dir / f"{slug}.json"
    csv_path = target_dir / f"{slug}.csv"

    json_path.write_text(json.dumps(enriched, ensure_ascii=False, indent=2), encoding="utf-8")
    if enriched:
        keys = ["name", "category", "city", "has_website", "website", "redesign_score", "website_issues", "phone", "best_email", "email_score", "rating", "review_count", "draft_subject"]
        with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
            w.writeheader()
            w.writerows(enriched)

    return {
        "total_leads": len(enriched),
        "without_website": sum(1 for r in enriched if not r["has_website"]),
        "with_verified_email": sum(1 for r in enriched if r["best_email"]),
        "throttle_plan": plan_daily_throttle(len(enriched)),
        "json_path": str(json_path),
        "csv_path": str(csv_path),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="End-to-End DACH KMU Lead Pipeline")
    ap.add_argument("--category", required=True, help="z.B. Musiker, Sportler, Gaertner")
    ap.add_argument("--city", required=True, help="z.B. Wien, Muenchen, Zuerich")
    ap.add_argument("--max-results", type=int, default=25)
    ap.add_argument("--only-no-website", action="store_true")
    ap.add_argument("--probe-smtp", action="store_true")
    args = ap.parse_args()

    summary = run_pipeline(
        category=args.category,
        city=args.city,
        max_results=args.max_results,
        only_without_website=args.only_no_website,
        probe_smtp=args.probe_smtp,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
