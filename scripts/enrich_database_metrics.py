"""
Database Enrichment & Metric Harmonization Script.
1. Populates missing PropFirmMatcher evaluations across all non-YouTube platforms (Podcasts, Substack, GitHub).
2. Fixes the overall_lead_score bug by properly multiplying with niche_relevance_score (eliminates 100-score non-trading outliers).
3. Replaces static 0.95 confidence in creator_network_edges with dynamic handle & context similarity scoring.
4. Refreshes all CSV exports with the complete suite of 18+ rich metrics.
"""
import re
import sys
import json
import sqlite3
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from database.storage_master import MasterLeadRepository
from intelligence.prop_firm_matcher import PropFirmMatcher
from intelligence.topic_classifier import TopicClassifier
from core.models_master import (
    FullCreatorProfileBundle, CreatorMasterRecord, PlatformAccountRecord,
    CreatorTopicsRecord, StrategicLeadScoreRecord, LeadTier, TradingAssetClass,
    PlatformType, PerformanceSnapshotRecord
)
from exports.master_exporter import MasterExporter

def compute_edge_confidence(creator_name: str, target_platform: str, target_handle: str) -> float:
    clean_name = re.sub(r'[^a-zA-Z0-9]', '', (creator_name or '')).lower()
    clean_handle = re.sub(r'[^a-zA-Z0-9]', '', (target_handle or '')).lower()
    
    # 1. Exact or strong substring match (e.g. Flo Piesch -> flo_piesch)
    if clean_name and (clean_name in clean_handle or clean_handle in clean_name):
        return 0.98
    
    # 2. Token overlap (e.g. 'Trading with Matt' -> 'propscore' vs 'tradingde')
    name_tokens = set(re.findall(r'[a-zA-Z0-9]{3,}', (creator_name or '').lower()))
    handle_tokens = set(re.findall(r'[a-zA-Z0-9]{3,}', (target_handle or '').lower()))
    if name_tokens and handle_tokens and (name_tokens & handle_tokens):
        return 0.92

    # 3. Platform-specific defaults
    if target_platform in ("DISCORD", "TELEGRAM"):
        # Channel invites placed in profile descriptions
        return 0.85
    elif target_platform in ("WHOP", "SKOOL"):
        return 0.88
    elif target_platform in ("INSTAGRAM", "TWITTER_X", "TIKTOK"):
        return 0.72
    
    return 0.65

def run_enrichment():
    repo = MasterLeadRepository()
    db_path = repo.db_path
    conn = sqlite3.connect(str(db_path), timeout=60.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=60000")
    cur = conn.cursor()

    print("=== STEP 1: Updating Dynamic Confidence in creator_network_edges ===")
    cur.execute("""
        SELECT e.edge_id, c.canonical_name, e.target_platform, e.target_handle
        FROM creator_network_edges e
        JOIN creators c ON e.source_creator_id = c.creator_id
    """)
    edges = cur.fetchall()
    updated_edges = 0
    for edge_id, creator_name, platform, handle in edges:
        conf = compute_edge_confidence(creator_name, platform, handle)
        cur.execute("UPDATE creator_network_edges SET confidence = ? WHERE edge_id = ?", (conf, edge_id))
        updated_edges += 1
    conn.commit()
    print(f"✓ Updated {updated_edges} network edges with dynamic confidence scores.")

    print("\n=== STEP 2: Running PropFirmMatcher on All Creators ===")
    cur.execute("""
        SELECT c.creator_id, c.canonical_name, t.trading_asset_class,
               t.prop_trading_relevance_score, t.forex_relevance_score,
               t.futures_relevance_score, t.crypto_relevance_score,
               s.partnership_intent_score, s.reach_score
        FROM creators c
        LEFT JOIN creator_topics t ON c.creator_id = t.creator_id
        LEFT JOIN creator_scores s ON c.creator_id = s.creator_id
    """)
    creators = cur.fetchall()
    
    enriched_fits = 0
    updated_scores = 0

    for cid, name, asset_class_str, prop_rel, forex_rel, futures_rel, crypto_rel, intent_score, reach_score in creators:
        prop_rel = prop_rel or 0.0
        forex_rel = forex_rel or 0.0
        futures_rel = futures_rel or 0.0
        crypto_rel = crypto_rel or 0.0
        intent_score = intent_score or 0.0
        reach_score = reach_score or 0.0

        # Calculate max niche relevance
        max_niche_rel = max(prop_rel, forex_rel, futures_rel, crypto_rel)

        # Asset Class enum
        try:
            asset_class = TradingAssetClass(asset_class_str) if asset_class_str else TradingAssetClass.UNKNOWN
        except ValueError:
            asset_class = TradingAssetClass.UNKNOWN

        # Build synthetic bundle for matcher
        mock_creator = CreatorMasterRecord(creator_id=cid, canonical_name=name)
        mock_account = PlatformAccountRecord(
            account_id=f"acc_{cid}",
            creator_id=cid,
            platform=PlatformType.PODCAST,
            platform_native_id=cid,
            handle=name or "Creator",
            canonical_url=""
        )
        mock_perf = PerformanceSnapshotRecord(
            account_id=f"acc_{cid}",
            follower_count=1000
        )
        mock_topics = CreatorTopicsRecord(
            creator_id=cid,
            trading_asset_class=asset_class,
            prop_trading_relevance_score=prop_rel,
            forex_relevance_score=forex_rel,
            futures_relevance_score=futures_rel,
            crypto_relevance_score=crypto_rel
        )
        mock_bundle = FullCreatorProfileBundle(
            creator=mock_creator,
            account=mock_account,
            performance=mock_perf,
            topics=mock_topics
        )

        # Generate Prop Firm Matches
        fits = PropFirmMatcher.evaluate_creator(mock_bundle)
        if fits:
            for fit in fits:
                cur.execute("""
                    INSERT OR REPLACE INTO creator_prop_firm_fit (
                        creator_id, prop_firm_name, fit_score, recommended_pitch
                    ) VALUES (?, ?, ?, ?)
                """, (cid, fit.prop_firm_name, fit.fit_score, fit.recommended_pitch))
            enriched_fits += 1

        # Calculate Collaboration Scores
        collab_scores = PropFirmMatcher.calculate_collaboration_scores(mock_bundle)
        free_collab = collab_scores.get("free_collaboration_fit_score", 50.0)
        research_fit = collab_scores.get("research_content_fit_score", 40.0)
        commercial = round(min(max_niche_rel * 0.8 + 15.0, 100.0), 1)

        # CORRECTED OVERALL LEAD SCORE FORMULA:
        # Heavily penalizes non-trading / off-niche profiles
        raw_reach_intent = min((reach_score * 0.4) + (intent_score * 0.6) + (commercial * 0.2), 100.0)
        if max_niche_rel >= 40.0:
            final_lead_score = round(raw_reach_intent * (max_niche_rel / 100.0), 1)
        elif max_niche_rel >= 15.0:
            final_lead_score = round(raw_reach_intent * 0.35, 1)
        else:
            final_lead_score = round(raw_reach_intent * 0.05, 1)

        # Determine Tier
        if final_lead_score >= 65.0:
            tier = LeadTier.TIER_A
        elif final_lead_score >= 35.0:
            tier = LeadTier.TIER_B
        elif final_lead_score >= 15.0:
            tier = LeadTier.TIER_C
        else:
            tier = LeadTier.TIER_D

        cur.execute("""
            UPDATE creator_scores
            SET niche_relevance_score = ?,
                commercial_alignment_score = ?,
                free_collaboration_fit_score = ?,
                research_content_fit_score = ?,
                overall_lead_score = ?,
                lead_tier = ?
            WHERE creator_id = ?
        """, (max_niche_rel, commercial, free_collab, research_fit, final_lead_score, tier.value, cid))
        updated_scores += 1

        if updated_scores % 100 == 0:
            conn.commit()

    conn.commit()
    conn.close()
    print(f"✓ Generated PropFirm Fits for {enriched_fits} creators.")
    print(f"✓ Recalculated calibrated overall lead scores for {updated_scores} creators.")

    print("\n=== STEP 3: Refreshing CSV Exports ===")
    exporter = MasterExporter()
    p = exporter.export_csv()
    print(f"✓ All CSVs freshly exported to: {p.parent}")

if __name__ == "__main__":
    run_enrichment()
