"""
Hierarchical Keyword Intelligence Engine.
Manages multi-tier keyword taxonomy, query permutations, and discovery performance tracking.
"""
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
import sqlite3
from database.storage_master import MasterLeadRepository


TAXONOMY_SEEDS = [
    # Tier 1: Prop Trading Ecosystem (Highest priority for Lazora / Quantica)
    ("PROP_TRADING", "Apex Trader Funding", 1.5, "en"),
    ("PROP_TRADING", "FTMO Challenge", 1.5, "en"),
    ("PROP_TRADING", "Topstep Trading", 1.5, "en"),
    ("PROP_TRADING", "Funded Next", 1.4, "en"),
    ("PROP_TRADING", "Prop Firm Trading", 1.5, "en"),
    ("PROP_TRADING", "Funded Account Rules", 1.3, "en"),
    ("PROP_TRADING", "Prop Trading Payout", 1.4, "en"),
    ("PROP_TRADING", "Take Profit Trader", 1.3, "en"),
    ("PROP_TRADING", "MyForexFunds alternative", 1.2, "en"),
    ("PROP_TRADING", "E8 Markets", 1.3, "en"),

    # Tier 2: Futures & Orderflow
    ("FUTURES", "Futures Order Flow", 1.4, "en"),
    ("FUTURES", "NQ ES Day Trading", 1.4, "en"),
    ("FUTURES", "Volume Profile Trading", 1.3, "en"),
    ("FUTURES", "CME Futures Trading", 1.2, "en"),
    ("FUTURES", "Footprint Chart Trading", 1.3, "en"),
    ("FUTURES", "Orderflow Delta Trading", 1.3, "en"),

    # Tier 3: Forex & Price Action
    ("FOREX", "Forex Trading Strategy", 1.3, "en"),
    ("FOREX", "Forex Price Action", 1.3, "en"),
    ("FOREX", "ICT Concepts Forex", 1.4, "en"),
    ("FOREX", "Smart Money Concepts SMC", 1.4, "en"),
    ("FOREX", "Forex Scalping Strategy", 1.2, "en"),
    ("FOREX", "EURUSD Trading Live", 1.1, "en"),

    # Tier 4: Algorithmic & Quantitative Trading
    ("ALGO_QUANT", "Algorithmic Trading Python", 1.5, "en"),
    ("ALGO_QUANT", "MQL5 EA Trading", 1.4, "en"),
    ("ALGO_QUANT", "PineScript Strategy", 1.3, "en"),
    ("ALGO_QUANT", "Backtesting Trading System", 1.4, "en"),
    ("ALGO_QUANT", "Quant Trading Machine Learning", 1.3, "en"),
    ("ALGO_QUANT", "MetaTrader 5 Automated Trading", 1.4, "en"),

    # Tier 5: Crypto & High-Beta
    ("CRYPTO", "Crypto Leverage Trading", 1.2, "en"),
    ("CRYPTO", "Bybit Trading Strategy", 1.1, "en"),
    ("CRYPTO", "Bitcoin Futures Scalping", 1.1, "en"),

    # Tier 6: Trading Psychology & Risk Management
    ("TRADING_PSYCHOLOGY", "Trading Psychology Discipline", 1.3, "en"),
    ("TRADING_PSYCHOLOGY", "Trader Mindset", 1.2, "en"),
    ("TRADING_PSYCHOLOGY", "Trading Risk Management", 1.4, "en"),

    # German Language Targets
    ("PROP_TRADING", "Prop Trading Deutsch", 1.5, "de"),
    ("PROP_TRADING", "Fremdkapital Trading", 1.5, "de"),
    ("PROP_TRADING", "FTMO Erfahrungen", 1.4, "de"),
    ("FOREX", "Trading Lernen Deutsch", 1.2, "de"),
    ("FUTURES", "Futures Trading Deutsch", 1.3, "de"),
    ("ALGO_QUANT", "Automatisiertes Trading", 1.4, "de"),
]

# Partnership & Outreach trigger phrases to combine with search queries
PARTNERSHIP_DISCOVERY_MODIFIERS = [
    "for business inquiries",
    "business email",
    "partnerships",
    "open for collaboration",
    "contact",
    "sponsor",
    "discord",
    "telegram",
]


class KeywordIntelligenceEngine:
    """
    Manages keyword taxonomy and generates high-yield search permutations.
    """

    def __init__(self, repo: Optional[MasterLeadRepository] = None):
        self.repo = repo or MasterLeadRepository()
        self.seed_taxonomy()

    def seed_taxonomy(self):
        """
        Seeds default taxonomy if not already present.
        """
        with self.repo._get_connection() as conn:
            cur = conn.cursor()
            for cat, term, weight, lang in TAXONOMY_SEEDS:
                cur.execute("""
                    INSERT INTO keyword_taxonomy (parent_category, keyword_term, relevance_weight, language)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(keyword_term) DO UPDATE SET
                        relevance_weight = excluded.relevance_weight
                """, (cat, term, weight, lang))
                
                # Ensure entry in keyword_performance
                cur.execute("""
                    INSERT OR IGNORE INTO keyword_performance (keyword_id)
                    SELECT keyword_id FROM keyword_taxonomy WHERE keyword_term = ?
                """, (term,))

    def get_keywords(self, category: Optional[str] = None, language: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Retrieves active keywords ordered by relevance and efficiency.
        """
        query = """
            SELECT t.keyword_id, t.parent_category, t.keyword_term, t.relevance_weight, t.language,
                   p.search_count, p.total_results_count, p.unique_creators_found, 
                   p.qualified_leads_count, p.efficiency_score, p.last_searched_at
            FROM keyword_taxonomy t
            LEFT JOIN keyword_performance p ON t.keyword_id = p.keyword_id
            WHERE 1=1
        """
        params = []
        if category:
            query += " AND t.parent_category = ?"
            params.append(category)
        if language:
            query += " AND t.language = ?"
            params.append(language)

        query += " ORDER BY t.relevance_weight DESC, p.efficiency_score DESC"

        with self.repo._get_connection() as conn:
            cur = conn.cursor()
            cur.execute(query, params)
            return [dict(r) for r in cur.fetchall()]

    def generate_search_queries(
        self,
        category: Optional[str] = None,
        language: Optional[str] = None,
        with_intent_modifier: bool = True,
        limit: int = 20
    ) -> List[Dict[str, Any]]:
        """
        Generates search queries for crawlers/extractors.
        Combines domain keyword with high-intent partnership terms.
        """
        keywords = self.get_keywords(category=category, language=language)
        queries = []

        for kw in keywords[:limit]:
            term = kw["keyword_term"]
            # Base query
            queries.append({
                "keyword_id": kw["keyword_id"],
                "category": kw["parent_category"],
                "query": term,
                "type": "BASE"
            })

            # Permutations with partnership triggers
            if with_intent_modifier:
                for mod in PARTNERSHIP_DISCOVERY_MODIFIERS[:3]:
                    queries.append({
                        "keyword_id": kw["keyword_id"],
                        "category": kw["parent_category"],
                        "query": f'"{term}" "{mod}"',
                        "type": "INTENT_FOCUSED"
                    })

        return queries

    def record_search_performance(
        self,
        keyword_id: int,
        results_found: int,
        unique_creators_found: int,
        qualified_leads_count: int
    ):
        """
        Updates keyword yield metrics after a search job.
        Efficiency score: (unique_creators / max(results, 1)) * 0.4 + (qualified / max(unique, 1)) * 0.6
        """
        with self.repo._get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT search_count, total_results_count, unique_creators_found, qualified_leads_count
                FROM keyword_performance WHERE keyword_id = ?
            """, (keyword_id,))
            row = cur.fetchone()
            if not row:
                return

            sc = (row["search_count"] or 0) + 1
            tr = (row["total_results_count"] or 0) + results_found
            uc = (row["unique_creators_found"] or 0) + unique_creators_found
            ql = (row["qualified_leads_count"] or 0) + qualified_leads_count

            # Calculate efficiency
            c_yield = uc / max(tr, 1)
            q_yield = ql / max(uc, 1)
            efficiency = round((c_yield * 40.0) + (q_yield * 60.0), 2)

            cur.execute("""
                UPDATE keyword_performance
                SET search_count = ?,
                    total_results_count = ?,
                    unique_creators_found = ?,
                    qualified_leads_count = ?,
                    efficiency_score = ?,
                    last_searched_at = CURRENT_TIMESTAMP
                WHERE keyword_id = ?
            """, (sc, tr, uc, ql, efficiency, keyword_id))
