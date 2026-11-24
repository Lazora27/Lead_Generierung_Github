"""
Prop Firm Matching & Strategic Fit Engine.
Calculates creator-to-prop-firm alignment matrix, collaboration fit scores,
and pitch angle recommendations based on detected asset class, audience reach, and monetization DNA.
"""
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
from core.models_master import (
    FullCreatorProfileBundle,
    TradingAssetClass,
    AudienceReachGrade,
    CreatorMasterRecord,
    PerformanceSnapshotRecord,
    CreatorTopicsRecord,
    LeadTier
)


PROP_FIRM_PROFILES = {
    "APEX_TRADER_FUNDING": {
        "name": "Apex Trader Funding",
        "asset_classes": [TradingAssetClass.FUTURES],
        "instruments": ["NQ", "ES", "YM", "RTY", "CL", "GC"],
        "pitch_template": (
            "Exclusive evaluation accounts and high-leverage trailing drawdown risk management tools "
            "for {creator_name}'s active futures community."
        ),
        "target_formats": ["LIVESTREAM", "LONG_FORM"]
    },
    "TOPSTEP": {
        "name": "Topstep",
        "asset_classes": [TradingAssetClass.FUTURES],
        "instruments": ["NQ", "ES"],
        "pitch_template": (
            "Trading Combine partnership with structured risk parameters and educational funding sponsorship "
            "tailored for {creator_name}."
        ),
        "target_formats": ["LONG_FORM"]
    },
    "FTMO": {
        "name": "FTMO",
        "asset_classes": [TradingAssetClass.FOREX, TradingAssetClass.MULTI_ASSET],
        "instruments": ["EURUSD", "GBPUSD", "XAUUSD", "US30"],
        "pitch_template": (
            "Premium funded account challenge sponsorship with custom institutional liquidity data and "
            "co-branded educational resources for {creator_name}."
        ),
        "target_formats": ["LONG_FORM", "COMMUNITY"]
    },
    "FUNDED_NEXT": {
        "name": "FundedNext",
        "asset_classes": [TradingAssetClass.FOREX, TradingAssetClass.CRYPTO],
        "instruments": ["Forex Pairs", "Crypto Pairs", "Indices"],
        "pitch_template": (
            "Stellar challenge partnership featuring no-time-limit profit sharing and affiliate scaling "
            "for {creator_name}'s community."
        ),
        "target_formats": ["LONG_FORM", "SHORT_FORM"]
    },
    "QUANTICA_RESEARCH_PARTNER": {
        "name": "Quantica Research & Backtesting Lab",
        "asset_classes": [TradingAssetClass.MULTI_ASSET, TradingAssetClass.FOREX, TradingAssetClass.FUTURES, TradingAssetClass.CRYPTO],
        "instruments": ["Multi-Asset", "Algorithmic Models", "Python / MQL5"],
        "pitch_template": (
            "Collaborative quantitative backtesting and institutional edge research provided free of charge "
            "to enhance content quality and community value for {creator_name}."
        ),
        "target_formats": ["LONG_FORM", "COMMUNITY", "NEWSLETTER"]
    }
}


@dataclass
class PropFirmFitResult:
    prop_firm_name: str
    fit_score: float  # 0.0 - 100.0
    recommended_pitch: str
    alignment_reasons: List[str]


class PropFirmMatcher:
    """
    Evaluates creator bundles and determines optimal prop firm alignments and collaboration pitches.
    """

    @classmethod
    def evaluate_creator(cls, bundle: FullCreatorProfileBundle) -> List[PropFirmFitResult]:
        """
        Analyzes creator topics, performance, and current sponsorships to generate prop firm fits.
        """
        results: List[PropFirmFitResult] = []
        creator_name = bundle.creator.canonical_name or "Creator"

        # Extract topics and detected asset class
        detected_asset = TradingAssetClass.UNKNOWN
        topic_scores = {}
        if bundle.topics:
            detected_asset = bundle.topics.trading_asset_class
            topic_scores = {
                "prop_trading": bundle.topics.prop_trading_relevance_score or 0.0,
                "futures": bundle.topics.futures_relevance_score or 0.0,
                "forex": bundle.topics.forex_relevance_score or 0.0,
                "crypto": bundle.topics.crypto_relevance_score or 0.0,
                "quant": bundle.topics.quant_finance_relevance_score or 0.0,
                "algo": bundle.topics.algorithmic_trading_score or 0.0,
            }

        existing_sponsors = [s.sponsor_name.lower() for s in bundle.sponsors]

        for firm_key, firm_data in PROP_FIRM_PROFILES.items():
            score = 40.0  # Base score
            reasons = []

            # 1. Asset Class Match
            if detected_asset in firm_data["asset_classes"]:
                score += 30.0
                reasons.append(f"Direct asset class match ({detected_asset.value})")
            elif detected_asset == TradingAssetClass.UNKNOWN:
                score += 10.0
                reasons.append("General financial markets coverage")

            # 2. Existing Prop Firm Sponsorship Affinity
            firm_name_lower = firm_data["name"].lower()
            if any(firm_name_lower in s for s in existing_sponsors):
                score += 15.0
                reasons.append(f"Active existing sponsor alignment with {firm_data['name']}")
            elif len(existing_sponsors) > 0:
                score += 10.0
                reasons.append("Demonstrated willingness to partner with prop firms")

            # 3. Audience Reach Calibration
            reach_grade = bundle.performance.audience_reach_grade
            if reach_grade in (AudienceReachGrade.GRADE_A, "A"):
                score += 15.0
                reasons.append("High reach tier (Grade A)")
            elif reach_grade in (AudienceReachGrade.GRADE_B, "B"):
                score += 10.0
                reasons.append("Solid engaged reach tier (Grade B)")
            elif reach_grade in (AudienceReachGrade.DEAD, "DEAD"):
                score -= 30.0
                reasons.append("Low view velocity / inactive account")

            # 4. Quantica Research Specific Alignment
            if firm_key == "QUANTICA_RESEARCH_PARTNER":
                if topic_scores.get("quant", 0) > 0.4 or topic_scores.get("algo", 0) > 0.4:
                    score += 25.0
                    reasons.append("Strong quantitative & algorithmic content focus")
                if bundle.invitation and bundle.invitation.offer_scope_match == "DIRECT_MATCH":
                    score += 15.0
                    reasons.append("Explicit invitation for research / data partnerships")

            final_score = min(max(round(score, 1), 0.0), 100.0)
            pitch = firm_data["pitch_template"].format(creator_name=creator_name)

            results.append(PropFirmFitResult(
                prop_firm_name=firm_data["name"],
                fit_score=final_score,
                recommended_pitch=pitch,
                alignment_reasons=reasons
            ))

        # Sort descending by fit score
        results.sort(key=lambda x: x.fit_score, reverse=True)
        return results

    @classmethod
    def calculate_collaboration_scores(cls, bundle: FullCreatorProfileBundle) -> Dict[str, float]:
        """
        Calculates free_collaboration_fit_score and research_content_fit_score (0.0 to 100.0).
        """
        free_collab = 50.0
        research_fit = 40.0

        if bundle.invitation:
            intent = bundle.invitation.partnership_intent_score
            free_collab = intent * 0.8
            if bundle.invitation.offer_scope_match == "DIRECT_MATCH":
                free_collab += 20.0
                research_fit += 30.0

        if bundle.topics:
            if (bundle.topics.algorithmic_trading_score or 0) > 0.3:
                research_fit += 25.0
            if (bundle.topics.quant_finance_relevance_score or 0) > 0.3:
                research_fit += 20.0

        return {
            "free_collaboration_fit_score": min(round(free_collab, 1), 100.0),
            "research_content_fit_score": min(round(research_fit, 1), 100.0),
        }
