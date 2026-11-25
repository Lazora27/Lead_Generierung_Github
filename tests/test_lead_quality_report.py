"""
Tests for scripts/lead_quality_report.py using a temporary fixture SQLite database.
"""
import json
import sqlite3
from pathlib import Path

import pytest

from core.models_master import (
    BusinessContactRecord,
    CreatorMasterRecord,
    CreatorTopicsRecord,
    FullCreatorProfileBundle,
    LegalReviewRecord,
    PartnershipInvitationRecord,
    PerformanceSnapshotRecord,
    PlatformAccountRecord,
    PlatformType,
    TradingAssetClass,
)
from database.storage_master import MasterLeadRepository
from scripts.lead_quality_report import (
    format_report_markdown,
    generate_lead_quality_report,
    main as report_main,
    open_readonly_connection,
)


def _build_fixture_db(db_path: Path) -> Path:
    """
    Creates a temporary master SQLite database with 6 unique leads:
    - Legal: 2 GREEN, 2 YELLOW, 2 RED
    - Audit trail complete: 4/6 (c-5 missing proof_snippet, c-6 has no invitation)
    - Opt-out: 1/6 (c-5 has do_not_contact=1 and opt_out_timestamp)
    - Platforms: YouTube (4 leads), Bluesky (2 leads), GitHub (1 lead; c-1 has YouTube + GitHub) -> 7 accounts
    - Target audience Trading/Finance/Prop: 4/6 (c-1..c-4 match; c-5, c-6 UNKNOWN/0)
    - Duplicates: 1/6 (c-6 shares normalized email with c-1)
    """
    repo = MasterLeadRepository(db_path=db_path)

    bundles = [
        # c-1: GREEN, complete audit, YouTube, Trading (FUTURES), primary email
        FullCreatorProfileBundle(
            creator=CreatorMasterRecord(
                creator_id="lead-001",
                canonical_name="Alice Futures Alpha",
                first_name="Alice",
            ),
            account=PlatformAccountRecord(
                account_id="yt_alpha_001",
                creator_id="lead-001",
                platform=PlatformType.YOUTUBE,
                platform_native_id="UC_ALPHA_001",
                handle="@alicefutures",
                canonical_url="https://youtube.com/@alicefutures",
            ),
            performance=PerformanceSnapshotRecord(account_id="yt_alpha_001", follower_count=25000),
            topics=CreatorTopicsRecord(
                creator_id="lead-001",
                prop_trading_relevance_score=0.9,
                futures_relevance_score=0.85,
                trading_asset_class=TradingAssetClass.FUTURES,
            ),
            contacts=[
                BusinessContactRecord(
                    creator_id="lead-001",
                    account_id="yt_alpha_001",
                    contact_type="EMAIL",
                    contact_value="partnerships@alicefutures.example",
                    source_url="https://youtube.com/@alicefutures/about",
                    is_primary=True,
                )
            ],
            invitation=PartnershipInvitationRecord(
                creator_id="lead-001",
                account_id="yt_alpha_001",
                invitation_statement="For brand partnerships email partnerships@alicefutures.example",
                proof_snippet="For brand partnerships email partnerships@alicefutures.example",
                source_url="https://youtube.com/@alicefutures/about",
                partnership_intent_score=85,
                offer_scope_match="DIRECT_MATCH",
            ),
            legal_review=LegalReviewRecord(
                creator_id="lead-001",
                legal_category="GREEN",
                legal_review_status="APPROVED",
                outreach_approved=True,
            ),
        ),
        # c-2: GREEN, complete audit, YouTube, Trading (FOREX)
        FullCreatorProfileBundle(
            creator=CreatorMasterRecord(
                creator_id="lead-002",
                canonical_name="Bob Forex Desk",
                first_name="Bob",
            ),
            account=PlatformAccountRecord(
                account_id="yt_bob_002",
                creator_id="lead-002",
                platform=PlatformType.YOUTUBE,
                platform_native_id="UC_BOB_002",
                handle="@bobforex",
                canonical_url="https://youtube.com/@bobforex",
            ),
            performance=PerformanceSnapshotRecord(account_id="yt_bob_002", follower_count=18000),
            topics=CreatorTopicsRecord(
                creator_id="lead-002",
                forex_relevance_score=0.8,
                trading_asset_class=TradingAssetClass.FOREX,
            ),
            contacts=[
                BusinessContactRecord(
                    creator_id="lead-002",
                    account_id="yt_bob_002",
                    contact_type="EMAIL",
                    contact_value="collab@bobforex.example",
                    source_url="https://youtube.com/@bobforex/about",
                )
            ],
            invitation=PartnershipInvitationRecord(
                creator_id="lead-002",
                account_id="yt_bob_002",
                invitation_statement="Collaborations: collab@bobforex.example",
                proof_snippet="Collaborations: collab@bobforex.example",
                source_url="https://youtube.com/@bobforex/about",
                partnership_intent_score=78,
                offer_scope_match="DIRECT_MATCH",
            ),
            legal_review=LegalReviewRecord(
                creator_id="lead-002",
                legal_category="GREEN",
                legal_review_status="APPROVED",
                outreach_approved=True,
            ),
        ),
        # c-3: YELLOW, complete audit, Bluesky, Trading (CRYPTO)
        FullCreatorProfileBundle(
            creator=CreatorMasterRecord(
                creator_id="lead-003",
                canonical_name="Clara Quant Notes",
                first_name="Clara",
            ),
            account=PlatformAccountRecord(
                account_id="bsky_clara_003",
                creator_id="lead-003",
                platform=PlatformType.BLUESKY,
                platform_native_id="did:plc:clara003",
                handle="claraquant.bsky.social",
                canonical_url="https://bsky.app/profile/claraquant.bsky.social",
            ),
            performance=PerformanceSnapshotRecord(account_id="bsky_clara_003", follower_count=5400),
            topics=CreatorTopicsRecord(
                creator_id="lead-003",
                crypto_relevance_score=0.7,
                trading_asset_class=TradingAssetClass.CRYPTO,
            ),
            contacts=[
                BusinessContactRecord(
                    creator_id="lead-003",
                    account_id="bsky_clara_003",
                    contact_type="EMAIL",
                    contact_value="hello@claraquant.example",
                    source_url="https://bsky.app/profile/claraquant.bsky.social",
                )
            ],
            invitation=PartnershipInvitationRecord(
                creator_id="lead-003",
                account_id="bsky_clara_003",
                invitation_statement="Business inquiries welcome",
                proof_snippet="Business inquiries welcome",
                source_url="https://bsky.app/profile/claraquant.bsky.social",
                partnership_intent_score=50,
                offer_scope_match="POSSIBLE_MATCH",
            ),
            legal_review=LegalReviewRecord(
                creator_id="lead-003",
                legal_category="YELLOW",
                legal_review_status="PENDING_REVIEW",
                outreach_approved=False,
                contact_restriction_reason="Allgemeine Geschaeftseinladung ohne explizite Kooperationsnennung",
            ),
        ),
        # c-4: YELLOW, complete audit, Bluesky, Trading (MULTI_ASSET)
        FullCreatorProfileBundle(
            creator=CreatorMasterRecord(
                creator_id="lead-004",
                canonical_name="David Macro Brief",
                first_name="David",
            ),
            account=PlatformAccountRecord(
                account_id="bsky_david_004",
                creator_id="lead-004",
                platform=PlatformType.BLUESKY,
                platform_native_id="did:plc:david004",
                handle="davidmacro.bsky.social",
                canonical_url="https://bsky.app/profile/davidmacro.bsky.social",
            ),
            performance=PerformanceSnapshotRecord(account_id="bsky_david_004", follower_count=3200),
            topics=CreatorTopicsRecord(
                creator_id="lead-004",
                investing_relevance_score=0.65,
                trading_asset_class=TradingAssetClass.MULTI_ASSET,
            ),
            invitation=PartnershipInvitationRecord(
                creator_id="lead-004",
                account_id="bsky_david_004",
                invitation_statement="Reach out for research exchange",
                proof_snippet="Reach out for research exchange",
                source_url="https://bsky.app/profile/davidmacro.bsky.social",
                partnership_intent_score=48,
                offer_scope_match="POSSIBLE_MATCH",
            ),
            legal_review=LegalReviewRecord(
                creator_id="lead-004",
                legal_category="YELLOW",
                legal_review_status="PENDING_REVIEW",
                outreach_approved=False,
                contact_restriction_reason="Einzelfallpruefung UWG erforderlich",
            ),
        ),
        # c-5: RED, incomplete audit (empty proof_snippet), opt-out=1, YouTube, non-target audience
        FullCreatorProfileBundle(
            creator=CreatorMasterRecord(
                creator_id="lead-005",
                canonical_name="Eve Lifestyle Vlog",
                first_name="Eve",
            ),
            account=PlatformAccountRecord(
                account_id="yt_eve_005",
                creator_id="lead-005",
                platform=PlatformType.YOUTUBE,
                platform_native_id="UC_EVE_005",
                handle="@evelifestyle",
                canonical_url="https://youtube.com/@evelifestyle",
            ),
            performance=PerformanceSnapshotRecord(account_id="yt_eve_005", follower_count=9000),
            topics=CreatorTopicsRecord(
                creator_id="lead-005",
                trading_asset_class=TradingAssetClass.UNKNOWN,
            ),
            contacts=[
                BusinessContactRecord(
                    creator_id="lead-005",
                    account_id="yt_eve_005",
                    contact_type="EMAIL",
                    contact_value="eve@lifestyle.example",
                    source_url="https://youtube.com/@evelifestyle/about",
                )
            ],
            invitation=PartnershipInvitationRecord(
                creator_id="lead-005",
                account_id="yt_eve_005",
                invitation_statement="No sponsorships please",
                proof_snippet="",
                source_url="https://youtube.com/@evelifestyle/about",
                partnership_intent_score=0,
                offer_scope_match="UNLIKELY",
            ),
            legal_review=LegalReviewRecord(
                creator_id="lead-005",
                legal_category="RED",
                legal_review_status="REJECTED",
                outreach_approved=False,
                do_not_contact=True,
                opt_out_timestamp="2026-11-24T12:00:00",
                contact_restriction_reason="Opt-out / Werbewiderspruch",
            ),
        ),
        # c-6: RED, no invitation (incomplete audit), YouTube, non-target, duplicate email of lead-001
        FullCreatorProfileBundle(
            creator=CreatorMasterRecord(
                creator_id="lead-006",
                canonical_name="Alice Futures Mirror",
                first_name="Alice",
            ),
            account=PlatformAccountRecord(
                account_id="yt_alpha_dup_006",
                creator_id="lead-006",
                platform=PlatformType.YOUTUBE,
                platform_native_id="UC_ALPHA_DUP_006",
                handle="@alicefuturesmirror",
                canonical_url="https://youtube.com/@alicefuturesmirror",
            ),
            performance=PerformanceSnapshotRecord(account_id="yt_alpha_dup_006", follower_count=1200),
            topics=CreatorTopicsRecord(
                creator_id="lead-006",
                trading_asset_class=TradingAssetClass.UNKNOWN,
            ),
            contacts=[
                BusinessContactRecord(
                    creator_id="lead-006",
                    account_id="yt_alpha_dup_006",
                    contact_type="EMAIL",
                    contact_value="PARTNERSHIPS@alicefutures.example",
                    source_url="https://youtube.com/@alicefuturesmirror/about",
                )
            ],
            legal_review=LegalReviewRecord(
                creator_id="lead-006",
                legal_category="RED",
                legal_review_status="REJECTED",
                outreach_approved=False,
            ),
        ),
    ]

    for bundle in bundles:
        repo.save_creator_bundle(bundle)

    # Add second platform account (GitHub) for lead-001 to verify multi-platform accounting
    with repo._get_connection() as conn:
        conn.execute(
            """
            INSERT INTO creator_platform_accounts (
                account_id, creator_id, platform, platform_native_id, handle, canonical_url
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                "gh_alpha_001",
                "lead-001",
                PlatformType.GITHUB.value,
                "gh_1001",
                "alice-quant",
                "https://github.com/alice-quant",
            ),
        )

    return db_path


def test_open_readonly_rejects_writes_and_missing_file(tmp_path: Path):
    missing = tmp_path / "does_not_exist.db"
    with pytest.raises(FileNotFoundError):
        open_readonly_connection(missing)
    assert not missing.exists(), "Read-only open must never create a missing database file"

    db_path = _build_fixture_db(tmp_path / "ro_test.db")
    conn = open_readonly_connection(db_path)
    try:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("CREATE TABLE should_fail (id INTEGER)")
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("DELETE FROM creators")
    finally:
        conn.close()


def test_report_metrics_against_fixture_db(tmp_path: Path):
    db_path = _build_fixture_db(tmp_path / "fixture.db")
    report = generate_lead_quality_report(db_path, include_yellow=True)

    assert report["read_only_mode"] is True
    assert report["unique_leads_count"] == 6

    legal = report["legal_distribution"]
    assert legal["GREEN"] == {"count": 2, "pct": 33.33}
    assert legal["YELLOW"] == {"count": 2, "pct": 33.33}
    assert legal["RED"] == {"count": 2, "pct": 33.33}
    assert legal["UNREVIEWED"] == {"count": 0, "pct": 0.0}

    audit = report["audit_trail_completeness"]
    assert audit["complete_count"] == 4
    assert audit["incomplete_count"] == 2
    assert audit["completeness_rate_pct"] == 66.67

    opt_out = report["opt_out"]
    assert opt_out["opt_out_count"] == 1
    assert opt_out["opt_out_rate_pct"] == 16.67

    platforms = report["platform_coverage"]
    assert platforms["platforms_count"] == 3
    assert platforms["total_accounts_count"] == 7
    by_plat = {p["platform"]: p for p in platforms["by_platform"]}
    assert by_plat["YouTube"]["unique_leads"] == 4
    assert by_plat["Bluesky"]["unique_leads"] == 2
    assert by_plat["GitHub"]["unique_leads"] == 1

    audience = report["target_audience_trading_finance_prop"]
    assert audience["matching_leads_count"] == 4
    assert audience["share_pct"] == 66.67

    dups = report["duplicates"]
    assert dups["duplicate_leads_count"] == 1
    assert dups["duplicate_rate_pct"] == 16.67


def test_report_contains_no_pii(tmp_path: Path):
    db_path = _build_fixture_db(tmp_path / "pii_check.db")
    report = generate_lead_quality_report(db_path, include_yellow=True)
    rendered_md = format_report_markdown(report)
    rendered_json = json.dumps(report, ensure_ascii=False)

    forbidden_pii = [
        "Alice Futures Alpha",
        "Bob Forex Desk",
        "Clara Quant Notes",
        "David Macro Brief",
        "Eve Lifestyle Vlog",
        "Alice Futures Mirror",
        "@alicefutures",
        "@bobforex",
        "claraquant.bsky.social",
        "davidmacro.bsky.social",
        "@evelifestyle",
        "alice-quant",
        "partnerships@alicefutures.example",
        "collab@bobforex.example",
        "hello@claraquant.example",
        "eve@lifestyle.example",
    ]
    for pii in forbidden_pii:
        assert pii not in rendered_md, f"PII leaked in Markdown output: {pii}"
        assert pii not in rendered_json, f"PII leaked in JSON output: {pii}"


def test_yellow_leads_optional_and_cli_output(tmp_path: Path):
    db_path = _build_fixture_db(tmp_path / "cli_test.db")

    report_with_yellow = generate_lead_quality_report(db_path, include_yellow=True)
    yellow_ids = [item["creator_id"] for item in report_with_yellow["yellow_leads"]]
    assert yellow_ids == ["lead-003", "lead-004"]
    for item in report_with_yellow["yellow_leads"]:
        assert set(item.keys()) == {"creator_id", "reasons"}
        assert len(item["reasons"]) >= 1

    report_no_yellow = generate_lead_quality_report(db_path, include_yellow=False)
    assert "yellow_leads" not in report_no_yellow

    out_file = tmp_path / "report.md"
    exit_code = report_main(["--db", str(db_path), "--output", str(out_file)])
    assert exit_code == 0
    content = out_file.read_text(encoding="utf-8")
    assert "lead-003" in content
    assert "lead-004" in content
    assert "**Eindeutige Leads:** 6" in content


def test_empty_db_handled_gracefully(tmp_path: Path):
    db_path = tmp_path / "empty.db"
    MasterLeadRepository(db_path=db_path)

    report = generate_lead_quality_report(db_path, include_yellow=True)
    assert report["unique_leads_count"] == 0
    assert report["audit_trail_completeness"]["completeness_rate_pct"] == 0.0
    assert report["opt_out"]["opt_out_rate_pct"] == 0.0
    assert report["duplicates"]["duplicate_rate_pct"] == 0.0
    assert report["yellow_leads"] == []


def test_yellow_reason_redacts_email_and_escapes_pipes(tmp_path: Path):
    db_path = _build_fixture_db(tmp_path / "sanitize_test.db")
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            UPDATE creator_legal_reviews
            SET contact_restriction_reason = ?
            WHERE creator_id = ?
            """,
            ("Bereits per hans.mueller@x.de kontaktiert | Rueckfrage offen", "lead-003"),
        )

    report = generate_lead_quality_report(db_path, include_yellow=True)
    rendered_md = format_report_markdown(report)
    rendered_json = json.dumps(report, ensure_ascii=False)

    assert "hans.mueller@x.de" not in rendered_md
    assert "hans.mueller@x.de" not in rendered_json
    assert "[REDACTED_EMAIL]" in rendered_json

    yellow_row = next(
        line for line in rendered_md.splitlines() if line.startswith("| `lead-003` |")
    )
    assert "Bereits per [REDACTED_EMAIL] kontaktiert \\| Rueckfrage offen" in yellow_row
    # Unescaped pipe inside cell would produce more than 3 pipe delimiters on the row
    assert yellow_row.replace("\\|", "").count("|") == 3
