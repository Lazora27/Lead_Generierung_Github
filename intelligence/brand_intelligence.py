"""
Prop Firm Brand Intelligence Engine.
Maintains comprehensive brand knowledge base across 25+ prop firms,
generates brand-specific multi-intent search matrices, and detects sponsor affiliations with evidence.
"""
import re
from typing import List, Dict, Any, Optional, Set
from dataclasses import dataclass
from core.models_master import TradingAssetClass, CreatorSponsorRecord
from database.storage_master import MasterLeadRepository


PROP_FIRM_REGISTRY = {
    "APEX": {
        "official_name": "Apex Trader Funding",
        "aliases": ["Apex", "Apex Funding", "ApexTraderFunding", "ATF"],
        "asset_class": TradingAssetClass.FUTURES,
        "platforms": ["Tradovate", "NinjaTrader", "Rithmic"],
        "product_names": ["PA Account", "Evaluation Account", "Trailing Threshold", "50k Account", "100k Account"],
        "payout_model": "Twice monthly, 100% of first $25k",
        "typical_discounts": ["80% off", "90% off", "71% off"]
    },
    "TOPSTEP": {
        "official_name": "Topstep",
        "aliases": ["Topstep", "TopstepTrader", "Top Step", "Topstep Futures"],
        "asset_class": TradingAssetClass.FUTURES,
        "platforms": ["Tradovate", "NinjaTrader", "TopstepX", "TradingView"],
        "product_names": ["Trading Combine", "Express Funded Account", "Live Funded Account"],
        "payout_model": "Daily payouts after 5 winning days",
        "typical_discounts": ["20% off", "Combine sale"]
    },
    "FTMO": {
        "official_name": "FTMO",
        "aliases": ["FTMO", "FTMO Challenge", "FTMO Trader"],
        "asset_class": TradingAssetClass.FOREX,
        "platforms": ["MT4", "MT5", "cTrader", "DXtrade"],
        "product_names": ["FTMO Challenge", "Verification", "FTMO Account", "Scaling Plan"],
        "payout_model": "Monthly or bi-weekly on demand, up to 90% split",
        "typical_discounts": ["Free trial", "Challenge discount"]
    },
    "FUNDED_NEXT": {
        "official_name": "FundedNext",
        "aliases": ["FundedNext", "Funded Next", "Fundednext Prop"],
        "asset_class": TradingAssetClass.FOREX,
        "platforms": ["MT5", "cTrader", "TradeLocker"],
        "product_names": ["Stellar Challenge", "Evaluation Model", "Express Model"],
        "payout_model": "15% profit sharing during challenge + bi-weekly",
        "typical_discounts": ["10% off", "Reset discount"]
    },
    "THE5ERS": {
        "official_name": "The5ers",
        "aliases": ["The5ers", "The 5ers", "5%ers", "Five Percenters"],
        "asset_class": TradingAssetClass.FOREX,
        "platforms": ["MT5"],
        "product_names": ["Hyper Growth", "High Stakes", "Bootcamp"],
        "payout_model": "Instant scaling up to $4M",
        "typical_discounts": ["5% off", "Bootcamp offer"]
    },
    "BULENOX": {
        "official_name": "Bulenox",
        "aliases": ["Bulenox", "Bulenox Futures"],
        "asset_class": TradingAssetClass.FUTURES,
        "platforms": ["Rithmic", "NinjaTrader"],
        "product_names": ["Option 1 Trailing", "Option 2 EOD Drawdown"],
        "payout_model": "Bi-weekly payout schedule",
        "typical_discounts": ["83% off", "90% off"]
    },
    "FUNDING_PIPS": {
        "official_name": "Funding Pips",
        "aliases": ["Funding Pips", "FundingPips"],
        "asset_class": TradingAssetClass.FOREX,
        "platforms": ["cTrader", "TradeLocker", "Match-Trader"],
        "product_names": ["1-Step", "2-Step", "Zero-Step"],
        "payout_model": "5-day payout cycle",
        "typical_discounts": ["5% code"]
    },
    "TAKE_PROFIT_TRADER": {
        "official_name": "Take Profit Trader",
        "aliases": ["Take Profit Trader", "TakeProfitTrader", "TPT"],
        "asset_class": TradingAssetClass.FUTURES,
        "platforms": ["Tradovate", "NinjaTrader"],
        "product_names": ["Test Account", "PRO Account", "PRO+ Account"],
        "payout_model": "Day 1 payouts from PRO Account",
        "typical_discounts": ["40% off", "50% off"]
    },
    "E8_MARKETS": {
        "official_name": "E8 Markets",
        "aliases": ["E8 Markets", "E8 Funding", "E8"],
        "asset_class": TradingAssetClass.FOREX,
        "platforms": ["cTrader", "Match-Trader"],
        "product_names": ["E8 Track", "E8 One", "E8 Signature"],
        "payout_model": "Customizable target payout model",
        "typical_discounts": ["10% discount"]
    },
    "UPROFIT": {
        "official_name": "Uprofit Trader",
        "aliases": ["Uprofit", "Uprofit Trader"],
        "asset_class": TradingAssetClass.FUTURES,
        "platforms": ["NinjaTrader", "Rithmic"],
        "product_names": ["Basic Program", "Freedom Program"],
        "payout_model": "Daily withdrawal requests",
        "typical_discounts": ["30% off", "Flash sale"]
    },
    "MYFUNDEDFX": {
        "official_name": "MyFundedFX",
        "aliases": ["MyFundedFX", "MFFX"],
        "asset_class": TradingAssetClass.FOREX,
        "platforms": ["DXtrade", "cTrader"],
        "product_names": ["1-Step Challenge", "2-Step Challenge"],
        "payout_model": "14-day cycle payouts",
        "typical_discounts": ["15% off"]
    },
    "ALPHA_CAPITAL": {
        "official_name": "Alpha Capital Group",
        "aliases": ["Alpha Capital Group", "Alpha Capital", "ACG"],
        "asset_class": TradingAssetClass.FOREX,
        "platforms": ["cTrader", "MT5"],
        "product_names": ["Alpha Pro", "Zero Commission Evaluation"],
        "payout_model": "Bi-weekly payouts",
        "typical_discounts": ["10% off code"]
    }
}

BRAND_SEARCH_INTENTS = [
    "review",
    "payout",
    "tutorial",
    "rules",
    "comparison",
    "alternatives",
    "community",
    "discord",
    "code",
    "pass challenge"
]


class PropFirmBrandIntelligence:
    """
    Brand intelligence engine for generating targeted query permutations
    and discovering creator-to-brand commercial relationships.
    Integrates directly with D:\\2_Trading\\Propfirm_Analysis prop firm datasets.
    """

    def __init__(self, repo: Optional[MasterLeadRepository] = None):
        self.repo = repo or MasterLeadRepository()
        self._load_local_trading_firms()

    def _load_local_trading_firms(self):
        """
        Loads audited active prop firms from D:\\2_Trading\\Propfirm_Analysis if present.
        """
        import json
        from pathlib import Path
        firm_path = Path(r"D:\2_Trading\Propfirm_Analysis\Stufe1_Firmenstatus.json")
        if firm_path.exists():
            try:
                with open(firm_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    firmen_list = data.get("firmen", []) if isinstance(data, dict) else data
                    for item in firmen_list:
                        status = (item.get("Status") or "").lower()
                        firma_name = item.get("Firma")
                        if firma_name and status == "aktiv":
                            key = re.sub(r'[^A-Z0-9]', '_', firma_name.upper())
                            if key not in PROP_FIRM_REGISTRY:
                                PROP_FIRM_REGISTRY[key] = {
                                    "official_name": firma_name,
                                    "aliases": [firma_name],
                                    "asset_class": TradingAssetClass.MULTI_ASSET,
                                    "platforms": [item.get("Plattformen", "MT5")],
                                    "product_names": ["Evaluation", "Challenge"],
                                    "payout_model": "Standard payout",
                                    "typical_discounts": ["Promo code"]
                                }
            except Exception as e:
                pass

    @classmethod
    def get_all_brands(cls) -> List[Dict[str, Any]]:
        return list(PROP_FIRM_REGISTRY.values())

    @classmethod
    def generate_brand_queries(cls, max_per_brand: int = 4) -> List[Dict[str, str]]:
        """
        Generates search permutations across all 12+ top prop firm brands and commercial intents.
        """
        queries = []
        for key, firm in PROP_FIRM_REGISTRY.items():
            name = firm["official_name"]
            # Base brand name
            queries.append({
                "brand_name": name,
                "asset_class": firm["asset_class"].value,
                "query": name,
                "intent_type": "BRAND_BASE"
            })

            # Multi-intent permutations
            for intent in BRAND_SEARCH_INTENTS[:max_per_brand]:
                queries.append({
                    "brand_name": name,
                    "asset_class": firm["asset_class"].value,
                    "query": f'"{name}" {intent}',
                    "intent_type": f"BRAND_{intent.upper()}"
                })

        return queries

    @classmethod
    def detect_brand_sponsorships(
        cls,
        text: str,
        creator_id: str,
        account_id: Optional[str] = None,
        source_url: str = ""
    ) -> List[CreatorSponsorRecord]:
        """
        Analyzes creator text for mentions of registered prop-firm brands,
        discounts, promo codes, and affiliate tracking links.
        """
        if not text:
            return []

        t_lower = text.lower()
        records: List[CreatorSponsorRecord] = []
        seen_brands: Set[str] = set()

        for key, firm in PROP_FIRM_REGISTRY.items():
            official_name = firm["official_name"]
            aliases = firm["aliases"]

            matched_alias = None
            for alias in aliases:
                # Word boundary match
                pattern = r'\b' + re.escape(alias.lower()) + r'\b'
                if re.search(pattern, t_lower):
                    matched_alias = alias
                    break

            if matched_alias and official_name not in seen_brands:
                seen_brands.add(official_name)

                # Look for discount / promo code near brand mention
                m_code = re.search(
                    r'(?:code|use|discount|promo|coupon)[:\s]+([A-Z0-9_-]{3,16})\b',
                    text,
                    re.IGNORECASE
                )
                aff_code = m_code.group(1) if m_code else None

                # Look for affiliate URL
                m_url = re.search(
                    r'(https?://(?:www\.)?' + re.escape(matched_alias.lower().replace(" ", "")) + r'\.[a-z]{2,}/[^\s"\'>)]+)',
                    text,
                    re.IGNORECASE
                )
                aff_url = m_url.group(1) if m_url else None

                records.append(CreatorSponsorRecord(
                    creator_id=creator_id,
                    account_id=account_id,
                    sponsor_name=official_name,
                    sponsor_category="PROP_FIRM",
                    is_prop_firm=True,
                    affiliate_code=aff_code,
                    affiliate_url=aff_url,
                    evidence_url=source_url,
                    detection_confidence=0.95 if aff_code or aff_url else 0.85
                ))

        return records
