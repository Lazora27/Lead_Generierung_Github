"""
Unified Thematic & Asset Class Classifier.
Analyzes bio, titles, descriptions, and repository tags to classify trading topics and asset classes.
Used across all platform adapters to ensure uniform thematic qualification.
"""
import re
from typing import List, Optional
from core.models_master import CreatorTopicsRecord, TradingAssetClass


class TopicClassifier:
    """
    Evaluates raw textual content and maps it to domain relevance scores and asset classes.
    """

    @classmethod
    def calculate_relevance(cls, text: str, keywords: List[str]) -> float:
        if not text:
            return 0.0
        t = text.lower()
        matches = sum(len(re.findall(r'\b' + re.escape(kw) + r'\b', t)) for kw in keywords)
        return min(100.0, float(matches * 20.0))

    @classmethod
    def determine_asset_class(cls, text: str) -> TradingAssetClass:
        if not text:
            return TradingAssetClass.UNKNOWN
        t = text.lower()
        futures_cnt = len(re.findall(r'\b(futures|cme|nq|es|rty|tradovate|ninjatrader)\b', t))
        forex_cnt = len(re.findall(r'\b(forex|eurusd|gbpusd|xauusd|gold|pips|mt4|mt5)\b', t))
        crypto_cnt = len(re.findall(r'\b(crypto|bitcoin|btc|eth|solana|bybit|binance)\b', t))
        stocks_cnt = len(re.findall(r'\b(stocks|equities|options|spx|spy|dividend|shares)\b', t))

        counts = [
            (futures_cnt, TradingAssetClass.FUTURES),
            (forex_cnt, TradingAssetClass.FOREX),
            (crypto_cnt, TradingAssetClass.CRYPTO),
            (stocks_cnt, TradingAssetClass.STOCKS_OPTIONS)
        ]
        counts.sort(key=lambda x: x[0], reverse=True)
        if counts[0][0] > 0:
            return counts[0][1]
        
        # Check if broad multi-asset or finance
        if any(w in t for w in ["trading", "investing", "finance", "markets", "macro"]):
            return TradingAssetClass.MULTI_ASSET
        return TradingAssetClass.UNKNOWN

    @classmethod
    def classify(cls, creator_id: str, text: str, extra_tags: Optional[List[str]] = None) -> CreatorTopicsRecord:
        """
        Generates a normalized CreatorTopicsRecord from unstructured creator content.
        """
        tags = extra_tags or []
        full_text = f"{text} {' '.join(tags)}"

        asset_class = cls.determine_asset_class(full_text)

        prop_score = cls.calculate_relevance(full_text, ["prop", "funded", "combine", "evaluation", "payout", "ftmo", "apex", "topstep"])
        forex_score = cls.calculate_relevance(full_text, ["forex", "fx", "eurusd", "pips", "mt4", "mt5", "smc", "ict"])
        futures_score = cls.calculate_relevance(full_text, ["futures", "nq", "es", "nasdaq", "cme", "ninjatrader", "orderflow", "delta"])
        crypto_score = cls.calculate_relevance(full_text, ["crypto", "bitcoin", "btc", "solana", "bybit", "perpetuals"])
        psych_score = cls.calculate_relevance(full_text, ["psychology", "mindset", "discipline", "risk management", "emotions"])
        algo_score = cls.calculate_relevance(full_text, ["algo", "python", "backtest", "expert advisor", "ea", "mql5", "pinescript", "quant"])

        return CreatorTopicsRecord(
            creator_id=creator_id,
            prop_trading_relevance_score=prop_score,
            forex_relevance_score=forex_score,
            futures_relevance_score=futures_score,
            crypto_relevance_score=crypto_score,
            trading_psychology_score=psych_score,
            algorithmic_trading_score=algo_score,
            trading_asset_class=asset_class,
            dominant_keywords=tags[:10]
        )
