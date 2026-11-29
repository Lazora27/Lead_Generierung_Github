"""
Hierarchical Keyword Intelligence Engine 2.0.
Manages multi-tier keyword taxonomy, query permutations, and discovery performance tracking.
Features an adaptive 6-factor yield efficiency formula with sample-threshold stabilization.
"""
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
import sqlite3
from database.storage_master import MasterLeadRepository


TAXONOMY_SEEDS = [
    # --- DIMENSION 1: PROP FIRM BRANDS (Core Commercial Alignment) ---
    ("PROP_FIRM_BRANDS", "Apex Trader Funding", 1.8, "en"),
    ("PROP_FIRM_BRANDS", "Topstep", 1.8, "en"),
    ("PROP_FIRM_BRANDS", "FTMO", 1.8, "en"),
    ("PROP_FIRM_BRANDS", "FundedNext", 1.7, "en"),
    ("PROP_FIRM_BRANDS", "The5ers", 1.6, "en"),
    ("PROP_FIRM_BRANDS", "Bulenox", 1.6, "en"),
    ("PROP_FIRM_BRANDS", "FundingPips", 1.7, "en"),
    ("PROP_FIRM_BRANDS", "Take Profit Trader", 1.6, "en"),
    ("PROP_FIRM_BRANDS", "E8 Markets", 1.6, "en"),
    ("PROP_FIRM_BRANDS", "MyFundedFX", 1.5, "en"),
    ("PROP_FIRM_BRANDS", "Alpha Capital Group", 1.5, "en"),
    ("PROP_FIRM_BRANDS", "City Traders Imperium", 1.4, "en"),
    ("PROP_FIRM_BRANDS", "Funded Trading Plus", 1.5, "en"),
    ("PROP_FIRM_BRANDS", "Goat Funded Trader", 1.4, "en"),
    ("PROP_FIRM_BRANDS", "Uprofit Trader", 1.5, "en"),
    ("PROP_FIRM_BRANDS", "Earn2Trade", 1.5, "en"),
    ("PROP_FIRM_BRANDS", "TradeDay", 1.5, "en"),
    ("PROP_FIRM_BRANDS", "Fast Track Trading", 1.4, "en"),
    ("PROP_FIRM_BRANDS", "TickTick Trader", 1.4, "en"),
    ("PROP_FIRM_BRANDS", "Leeloo Trading", 1.4, "en"),
    ("PROP_FIRM_BRANDS", "Blue Guardian", 1.4, "en"),

    # --- DIMENSION 2: PROP TRADING CONCEPTS ---
    ("PROP_TRADING", "Prop Firm Trading", 1.6, "en"),
    ("PROP_TRADING", "Funded Account Rules", 1.5, "en"),
    ("PROP_TRADING", "Prop Trading Payout", 1.6, "en"),
    ("PROP_TRADING", "Trading Combine Review", 1.4, "en"),
    ("PROP_TRADING", "Passing Prop Firm Challenge", 1.5, "en"),
    ("PROP_TRADING", "Prop Firm Trailing Drawdown", 1.4, "en"),
    ("PROP_TRADING", "Prop Firm Consistency Rule", 1.3, "en"),
    ("PROP_TRADING", "Funded Trader Lifestyle", 1.3, "en"),
    ("PROP_TRADING", "Prop Firm EA Passing Bot", 1.5, "en"),

    # --- DIMENSION 3: FUTURES & ORDERFLOW ---
    ("FUTURES", "Futures Order Flow", 1.6, "en"),
    ("FUTURES", "NQ ES Day Trading", 1.6, "en"),
    ("FUTURES", "Volume Profile Trading", 1.5, "en"),
    ("FUTURES", "Footprint Chart Trading", 1.5, "en"),
    ("FUTURES", "CME Futures Trading", 1.3, "en"),
    ("FUTURES", "Cumulative Volume Delta CVD", 1.4, "en"),
    ("FUTURES", "Bookmap Trading Live", 1.5, "en"),
    ("FUTURES", "Tradovate NinjaTrader Setup", 1.4, "en"),
    ("FUTURES", "Rithmic Data Feed Setup", 1.3, "en"),

    # --- DIMENSION 4: FOREX & PRICE ACTION ---
    ("FOREX", "Forex Trading Strategy", 1.4, "en"),
    ("FOREX", "Smart Money Concepts SMC", 1.6, "en"),
    ("FOREX", "ICT Concepts Trading", 1.6, "en"),
    ("FOREX", "Order Block Liquidity", 1.5, "en"),
    ("FOREX", "Fair Value Gap FVG Trading", 1.5, "en"),
    ("FOREX", "Forex Scalping Strategy", 1.4, "en"),
    ("FOREX", "EURUSD Trading Analysis", 1.2, "en"),
    ("FOREX", "Gold XAUUSD Day Trading", 1.5, "en"),

    # --- DIMENSION 5: ALGORITHMIC & QUANT TRADING ---
    ("ALGO_QUANT", "Algorithmic Trading Python", 1.7, "en"),
    ("ALGO_QUANT", "MQL5 EA Automated Trading", 1.6, "en"),
    ("ALGO_QUANT", "PineScript Trading Strategy", 1.5, "en"),
    ("ALGO_QUANT", "Backtesting Trading System", 1.6, "en"),
    ("ALGO_QUANT", "Quant Trading Machine Learning", 1.6, "en"),
    ("ALGO_QUANT", "MetaTrader 5 Expert Advisor", 1.6, "en"),
    ("ALGO_QUANT", "VectorBT Python Trading", 1.5, "en"),
    ("ALGO_QUANT", "Quantitative Hedge Fund Strategy", 1.4, "en"),

    # --- DIMENSION 6: CRYPTO & PERPETUALS ---
    ("CRYPTO", "Crypto Leverage Trading", 1.3, "en"),
    ("CRYPTO", "Bybit Perpetuals Trading", 1.4, "en"),
    ("CRYPTO", "Binance Futures Strategy", 1.3, "en"),
    ("CRYPTO", "Bitcoin Scalping Live", 1.3, "en"),
    ("CRYPTO", "Crypto Funding Rate Arbitrage", 1.4, "en"),

    # --- DIMENSION 7: TRADING PSYCHOLOGY & RISK ---
    ("TRADING_PSYCHOLOGY", "Trading Psychology Discipline", 1.4, "en"),
    ("TRADING_PSYCHOLOGY", "Trader Mindset Emotions", 1.3, "en"),
    ("TRADING_PSYCHOLOGY", "Trading Risk of Ruin", 1.4, "en"),
    ("TRADING_PSYCHOLOGY", "Overcoming FOMO Trading", 1.3, "en"),

    # --- DIMENSION 8: WEALTH & INVESTING ---
    ("INVESTING", "Dividend Growth Investing", 1.2, "en"),
    ("INVESTING", "Macro Economics Analysis", 1.3, "en"),
    ("INVESTING", "Options Selling Strategy Wheel", 1.4, "en"),

    # --- INTERNATIONAL: GERMAN (DE) ---
    ("PROP_TRADING", "Prop Trading Deutsch", 1.7, "de"),
    ("PROP_TRADING", "Fremdkapital Trading Erfahrungen", 1.7, "de"),
    ("PROP_TRADING", "FTMO Erfahrungen Test", 1.6, "de"),
    ("PROP_TRADING", "Apex Trader Funding Deutsch", 1.6, "de"),
    ("FUTURES", "Futures Trading Deutsch Lernen", 1.5, "de"),
    ("FUTURES", "Orderflow Trading Deutsch", 1.5, "de"),
    ("FOREX", "Forex Trading Deutsch", 1.3, "de"),
    ("ALGO_QUANT", "Automatisiertes Trading MQL5", 1.6, "de"),
    ("ALGO_QUANT", "Trading Bot Programmieren", 1.5, "de"),

    # --- INTERNATIONAL: SPANISH (ES) ---
    ("PROP_TRADING", "Cuentas Fondeadas Trading", 1.7, "es"),
    ("PROP_TRADING", "Prueba de Fondeo FTMO", 1.6, "es"),
    ("PROP_TRADING", "Apex Trader Funding Español", 1.6, "es"),
    ("FUTURES", "Trading Futuros NQ ES", 1.5, "es"),
    ("FOREX", "Trading Institucional SMC Español", 1.5, "es"),

    # --- INTERNATIONAL: PORTUGUESE (PT) ---
    ("PROP_TRADING", "Mesa Proprietaria Trading", 1.6, "pt"),
    ("PROP_TRADING", "Conta Financiada Day Trade", 1.6, "pt"),
    ("FUTURES", "Day Trade Futuros Mini Indice", 1.4, "pt"),

    # --- INTERNATIONAL: FRENCH (FR) ---
    ("PROP_TRADING", "Prop Trading France", 1.5, "fr"),
    ("PROP_TRADING", "Compte Finance Trading", 1.5, "fr"),

    # --- USER EXPANSION: STOCKS & EQUITIES ---
    ("STOCKS", "Stock Trading Strategy", 1.5, "en"),
    ("STOCKS", "Penny Stocks Day Trading", 1.4, "en"),
    ("STOCKS", "Earnings Season Stock Plays", 1.5, "en"),
    ("STOCKS", "US Stock Market Analysis", 1.4, "en"),
    ("STOCKS", "Small Cap Momentum Stocks", 1.4, "en"),
    ("STOCKS", "Aktien Trading Analyse", 1.5, "de"),
    ("STOCKS", "Daytrading Aktien Strategie", 1.5, "de"),

    # --- USER EXPANSION: INDICES ---
    ("INDICES", "SP500 Day Trading Strategy", 1.6, "en"),
    ("INDICES", "Nasdaq 100 Trading Analysis", 1.6, "en"),
    ("INDICES", "DAX 40 Trading Strategie", 1.7, "de"),
    ("INDICES", "DAX Scalping Live", 1.6, "de"),
    ("INDICES", "Dow Jones Live Trading", 1.4, "en"),
    ("INDICES", "Russell 2000 Trading Setups", 1.4, "en"),

    # --- USER EXPANSION: COMMODITIES ---
    ("COMMODITIES", "Gold Trading Strategy XAUUSD", 1.6, "en"),
    ("COMMODITIES", "Crude Oil Futures Trading WTI", 1.5, "en"),
    ("COMMODITIES", "Silver Trading XAGUSD", 1.4, "en"),
    ("COMMODITIES", "Gold Trading Deutsch", 1.5, "de"),
    ("COMMODITIES", "Rohstoffe Trading Erfahrungen", 1.4, "de"),

    # --- USER EXPANSION: ETF & INVESTING ---
    ("ETF", "ETF Trading Strategies", 1.3, "en"),
    ("ETF", "Leveraged ETF Trading TQQQ", 1.5, "en"),
    ("ETF", "ETF Sparplan Analyse", 1.4, "de"),
    ("ETF", "MSCI World ETF Analyse", 1.3, "de"),

    # --- USER EXPANSION: BÖRSE & WALLSTREET ---
    ("BOERSE_WALLSTREET", "Wall Street Trading Desk", 1.5, "en"),
    ("BOERSE_WALLSTREET", "Institutional Order Flow Wall Street", 1.6, "en"),
    ("BOERSE_WALLSTREET", "Frankfurter Börse Trading", 1.5, "de"),
    ("BOERSE_WALLSTREET", "Hebelzertifikate Trading Strategie", 1.6, "de"),
    ("BOERSE_WALLSTREET", "Optionsscheine Trading Lernen", 1.5, "de"),
    ("BOERSE_WALLSTREET", "Börsenanalyse Täglich", 1.5, "de"),

    # --- USER EXPANSION: AUTOMATED STRATEGIES & ALGO BOTS ---
    ("AUTOMATED_STRATEGIES", "TradingView PineScript Strategy", 1.6, "en"),
    ("AUTOMATED_STRATEGIES", "Automated Trading Bot MT5", 1.7, "en"),
    ("AUTOMATED_STRATEGIES", "MQL4 MQL5 Expert Advisor", 1.7, "en"),
    ("AUTOMATED_STRATEGIES", "Python Trading Bot Backtesting", 1.7, "en"),
    ("AUTOMATED_STRATEGIES", "cTrader cBot Automated Trading", 1.5, "en"),
    ("AUTOMATED_STRATEGIES", "Trading Bot Erfahrungen Deutsch", 1.6, "de"),
    ("AUTOMATED_STRATEGIES", "Expert Advisor Test Deutsch", 1.6, "de"),

    # --- USER EXPANSION: FUNDAMENTAL NEWS & MACRO ---
    ("FUNDAMENTAL_NEWS", "Forex Economic Calendar Trading", 1.5, "en"),
    ("FUNDAMENTAL_NEWS", "Trading Non Farm Payrolls NFP", 1.6, "en"),
    ("FUNDAMENTAL_NEWS", "Fed Rate Decision FOMC Trading", 1.6, "en"),
    ("FUNDAMENTAL_NEWS", "CPI Inflation Report Trading", 1.5, "en"),
    ("FUNDAMENTAL_NEWS", "Wirtschaftskalender Trading Deutsch", 1.5, "de"),
    ("FUNDAMENTAL_NEWS", "Trading News Live Analyse", 1.5, "de"),

    # --- USER EXPANSION: ROLES & COMMUNITIES (Admin, Influencer, Siteowner) ---
    ("ROLES_COMMUNITIES", "Trading Discord Community Admin", 1.7, "en"),
    ("ROLES_COMMUNITIES", "Trading Telegram Channel Admin", 1.7, "en"),
    ("ROLES_COMMUNITIES", "Trading Influencer Partnership", 1.8, "en"),
    ("ROLES_COMMUNITIES", "Financial Blog Site Owner Contact", 1.6, "en"),
    ("ROLES_COMMUNITIES", "Trading Coach Erfahrungen", 1.6, "de"),
    ("ROLES_COMMUNITIES", "Trading Community Leiter Discord", 1.6, "de"),
    # --- EXTENDED MULTI-DAY EXPANSION (2026-11-28) ---
    ("PROP_FIRM_BRANDS", "BrightFunded", 1.5, "en"),
    ("PROP_FIRM_BRANDS", "Maven Trading", 1.5, "en"),
    ("PROP_FIRM_BRANDS", "AquaFunded", 1.5, "en"),
    ("PROP_FIRM_BRANDS", "FXIFY", 1.5, "en"),
    ("PROP_FIRM_BRANDS", "Instant Funding", 1.5, "en"),
    ("PROP_FIRM_BRANDS", "Blueberry Funded", 1.4, "en"),
    ("PROP_FIRM_BRANDS", "ThinkCapital", 1.4, "en"),
    ("PROP_FIRM_BRANDS", "MyFundedFutures", 1.6, "en"),
    ("PROP_FIRM_BRANDS", "Tradeify", 1.5, "en"),
    ("PROP_FIRM_BRANDS", "Top One Trader", 1.4, "en"),
    ("PROP_FIRM_BRANDS", "Lark Funding", 1.4, "en"),
    ("PROP_FIRM_BRANDS", "FundedNext Futures", 1.6, "en"),
    ("PROP_TRADING", "Prop Firm Comparison Review", 1.6, "en"),
    ("PROP_TRADING", "Best Futures Prop Firm", 1.6, "en"),
    ("PROP_TRADING", "Prop Firm Scaling Plan", 1.5, "en"),
    ("PROP_TRADING", "Prop Firm Copy Trading", 1.5, "en"),
    ("PROP_TRADING", "Prop Firm News Trading Rules", 1.5, "en"),
    ("PROP_TRADING", "Fremdkapital Konto Anbieter", 1.6, "de"),
    ("PROP_TRADING", "Prop Trading Auszahlung Nachweis", 1.6, "de"),
    ("FUTURES", "ES Futures Scalping Strategy", 1.5, "en"),
    ("FUTURES", "NQ Nasdaq Futures Live Trading", 1.6, "en"),
    ("FUTURES", "Market Profile TPO Trading", 1.5, "en"),
    ("FUTURES", "Sierra Chart Orderflow Setup", 1.5, "en"),
    ("FUTURES", "NinjaTrader 8 Automated Strategy", 1.6, "en"),
    ("FUTURES", "Jigsaw Trading DOM Orderflow", 1.4, "en"),
    ("FOREX", "Forex Swing Trading Strategy", 1.4, "en"),
    ("FOREX", "GBPUSD EURUSD Price Action", 1.4, "en"),
    ("FOREX", "GBPJPY London Session Breakout", 1.4, "en"),
    ("FOREX", "Liquidity Sweep Trading Strategy", 1.5, "en"),
    ("FOREX", "Wyckoff Method Trading Forex", 1.4, "en"),
    ("FOREX", "Elliott Wave Forex Analysis", 1.3, "en"),
    ("FOREX", "W.D. Gann Trading Cycles", 1.4, "en"),
    ("ALGO_QUANT", "QuantConnect Algorithmic Trading", 1.6, "en"),
    ("ALGO_QUANT", "Backtrader Python Strategy", 1.5, "en"),
    ("ALGO_QUANT", "Freqtrade Crypto Bot Python", 1.5, "en"),
    ("ALGO_QUANT", "Walk Forward Optimization Trading", 1.6, "en"),
    ("ALGO_QUANT", "Monte Carlo Simulation Trading", 1.5, "en"),
    ("ALGO_QUANT", "Statistical Arbitrage Pairs Trading", 1.5, "en"),
    ("ALGO_QUANT", "Hidden Markov Model Trading Regime", 1.5, "en"),
    ("ALGO_QUANT", "Numba Python Fast Backtesting", 1.5, "en"),
    ("ALGO_QUANT", "MQL5 Prop Firm EA", 1.7, "en"),
    ("AUTOMATED_STRATEGIES", "MetaTrader 4 Expert Advisor", 1.6, "en"),
    ("AUTOMATED_STRATEGIES", "TradingView Webhook Bot", 1.6, "en"),
    ("AUTOMATED_STRATEGIES", "MT5 Copy Trader Software", 1.5, "en"),
    ("AUTOMATED_STRATEGIES", "Handelsroboter MT5 Deutsch", 1.6, "de"),
    ("STOCKS", "Options Trading 0DTE SPX", 1.5, "en"),
    ("STOCKS", "Swing Trading US Stocks", 1.4, "en"),
    ("STOCKS", "Momentum Scanner Day Trading", 1.4, "en"),
    ("INDICES", "US30 Dow Jones Scalping", 1.5, "en"),
    ("INDICES", "GER40 DAX Futures Trading", 1.6, "en"),
    ("INDICES", "SPX500 Intraday Analysis", 1.5, "en"),
    ("COMMODITIES", "XAUUSD Gold Scalping Strategy", 1.6, "en"),
    ("COMMODITIES", "Natural Gas Futures Trading", 1.3, "en"),
    ("ETF", "Covered Call ETF Strategy", 1.3, "en"),
    ("BOERSE_WALLSTREET", "Börse Frankfurt Live Analyse", 1.5, "de"),
    ("BOERSE_WALLSTREET", "Trading Journal Software Review", 1.5, "en"),
    ("FUNDAMENTAL_NEWS", "Central Bank Interest Rate Trading", 1.5, "en"),
    ("FUNDAMENTAL_NEWS", "EZB Zinsentscheid DAX Trading", 1.5, "de"),
    ("TRADING_PSYCHOLOGY", "Funded Trader Risk Management", 1.6, "en"),
    ("TRADING_PSYCHOLOGY", "Trading Disziplin Psychologie Deutsch", 1.5, "de"),
    ("ROLES_COMMUNITIES", "Trading Newsletter Substack", 1.7, "en"),
    ("ROLES_COMMUNITIES", "Quantitative Finance Podcast", 1.6, "en"),
    ("ROLES_COMMUNITIES", "Prop Trading YouTube Channel", 1.7, "en"),
    ("ROLES_COMMUNITIES", "Trading Börsenbrief Deutschland", 1.6, "de"),
    ("ROLES_COMMUNITIES", "Finanz Podcast Kooperation", 1.7, "de"),
    ("INVESTING", "Value Investing Research Blog", 1.3, "en"),
    ("INVESTING", "Finanzielle Freiheit Podcast Deutsch", 1.4, "de"),
    ("CRYPTO", "Solana Perps Trading Strategy", 1.3, "en"),
    ("CRYPTO", "Krypto Trading Bot Erfahrungen", 1.5, "de"),
]

EXTENDED_MODIFIERS_BY_LANG: Dict[str, List[str]] = {
    "en": [
        "for business inquiries", "business email", "partnerships",
        "open for collaboration", "looking for partnerships", "sponsor",
        "media kit", "affiliate", "discord", "telegram", "podcast",
        "newsletter", "review", "payout", "strategy", "backtest",
        "expert advisor", "contact", "community", "collab",
    ],
    "de": [
        "kooperationsanfragen", "offen für kooperationen", "geschäftliche anfragen",
        "business email", "impressum kontakt", "sponsoring", "partner werden",
        "erfahrungen", "test", "discord", "telegram", "strategie",
        "backtest", "podcast", "newsletter", "review", "analyse", "community",
    ],
    "es": [
        "colaboraciones", "propuestas comerciales", "contacto", "patrocinio",
        "discord", "telegram", "estrategia", "reseña", "podcast", "newsletter",
    ],
    "pt": [
        "parcerias", "contato comercial", "colaborações", "patrocínio",
        "discord", "telegram", "estratégia", "análise", "podcast",
    ],
    "fr": [
        "partenariats", "contact professionnel", "collaborations", "sponsoring",
        "discord", "telegram", "stratégie", "analyse", "podcast",
    ],
}

# Partnership & Outreach trigger phrases to combine with search queries
PARTNERSHIP_DISCOVERY_MODIFIERS = [
    "for business inquiries",
    "business email",
    "partnerships",
    "open for collaboration",
    "looking for partnerships",
    "sponsor",
    "contact",
    "discord",
    "telegram",
    "media kit",
    "collaborate",
    "kooperation",
    "geschäftliche anfragen",
    "partner werden",
    "sponsor werden",
    "kontakt impressum",
]

PARTNERSHIP_DISCOVERY_MODIFIERS_BY_LANG: Dict[str, List[str]] = {
    "en": PARTNERSHIP_DISCOVERY_MODIFIERS[:3],
    "de": ["kooperationsanfragen", "offen für kooperationen", "geschäftliche anfragen"],
    "es": ["colaboraciones", "propuestas comerciales", "contacto"],
    "pt": ["parcerias", "contato comercial", "colaborações"],
    "fr": ["partenariats", "contact professionnel", "collaborations"],
}


class KeywordIntelligenceEngine:
    """
    Manages keyword taxonomy, adaptive search permutations, and
    6-variable yield efficiency analytics with sample stabilization.
    """

    MIN_SAMPLE_THRESHOLD = 3  # Minimum searches before prioritizing a keyword

    def __init__(self, repo: Optional[MasterLeadRepository] = None):
        self.repo = repo or MasterLeadRepository()
        self.seed_taxonomy()

    def seed_taxonomy(self):
        """
        Seeds default multi-tier taxonomy if not already present.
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

        query += """
            ORDER BY (
                CASE
                    WHEN COALESCE(p.search_count, 0) >= ? THEN COALESCE(p.efficiency_score, 40.0)
                    ELSE 40.0
                END * 0.6 + t.relevance_weight * 20.0
            ) DESC, t.relevance_weight DESC
        """
        params.append(self.MIN_SAMPLE_THRESHOLD)

        with self.repo._get_connection() as conn:
            cur = conn.cursor()
            cur.execute(query, params)
            return [dict(r) for r in cur.fetchall()]

    def generate_search_queries(
        self,
        category: Optional[str] = None,
        language: Optional[str] = None,
        with_intent_modifier: bool = True,
        limit: int = 20,
        use_extended_modifiers: bool = False
    ) -> List[Dict[str, Any]]:
        """
        Generates search queries for crawlers/extractors.
        Combines domain keyword with language-appropriate high-intent partnership terms.
        """
        keywords = self.get_keywords(category=category, language=language)
        queries: List[Dict[str, Any]] = []
        seen_queries = set()
        mod_map = EXTENDED_MODIFIERS_BY_LANG if use_extended_modifiers else PARTNERSHIP_DISCOVERY_MODIFIERS_BY_LANG

        for kw in keywords[:limit]:
            term = kw["keyword_term"]
            kw_lang = (kw.get("language") or language or "en").lower()
            if term not in seen_queries:
                seen_queries.add(term)
                queries.append({
                    "keyword_id": kw["keyword_id"],
                    "category": kw["parent_category"],
                    "language": kw_lang,
                    "query": term,
                    "type": "BASE"
                })

            if with_intent_modifier:
                modifiers = mod_map.get(
                    kw_lang, PARTNERSHIP_DISCOVERY_MODIFIERS[:3]
                )
                for mod in modifiers:
                    q_str = f'"{term}" "{mod}"'
                    if q_str not in seen_queries:
                        seen_queries.add(q_str)
                        queries.append({
                            "keyword_id": kw["keyword_id"],
                            "category": kw["parent_category"],
                            "language": kw_lang,
                            "query": q_str,
                            "type": "INTENT_FOCUSED"
                        })

        return queries

    def calculate_efficiency_score(
        self,
        total_results: int,
        unique_creators: int,
        qualified_creators: int,
        business_contacts: int,
        partnership_invitations: int,
        free_collab_fit: int,
        execution_seconds: float = 3.0,
        search_count: int = 1
    ) -> float:
        """
        6-Factor Business-Value Efficiency Formula:
        - 15% Unique Creator Rate (unique / max(results, 1))
        - 25% Qualified Creator Rate (qualified / max(unique, 1))
        - 15% Public Business Contact Rate (contacts / max(unique, 1))
        - 25% Relevant Partnership Invitation Rate (invitations / max(unique, 1))
        - 10% Free Collaboration Fit (free_collab / max(unique, 1))
        - 10% Execution Speed Efficiency (min(1.0, 5.0 / max(exec_sec, 0.5)))
        
        Applies Bayesian shrinkage for small sample sizes (< MIN_SAMPLE_THRESHOLD).
        """
        tr = max(total_results, 1)
        uc = max(unique_creators, 1)

        r_unique = min(unique_creators / tr, 1.0)
        r_qualified = min(qualified_creators / uc, 1.0)
        r_contact = min(business_contacts / uc, 1.0)
        r_invitation = min(partnership_invitations / uc, 1.0)
        r_collab = min(free_collab_fit / uc, 1.0)
        r_speed = min(1.0, 5.0 / max(execution_seconds, 0.5))

        raw_score = (
            (r_unique * 15.0) +
            (r_qualified * 25.0) +
            (r_contact * 15.0) +
            (r_invitation * 25.0) +
            (r_collab * 10.0) +
            (r_speed * 10.0)
        )

        # Bayesian shrinkage: If under MIN_SAMPLE_THRESHOLD, pull towards prior 40.0
        if search_count < self.MIN_SAMPLE_THRESHOLD:
            weight = search_count / self.MIN_SAMPLE_THRESHOLD
            stabilized_score = (raw_score * weight) + (40.0 * (1.0 - weight))
        else:
            stabilized_score = raw_score

        return round(min(max(stabilized_score, 0.0), 100.0), 2)

    def record_search_performance(
        self,
        keyword_id: int,
        results_found: int,
        unique_creators_found: int,
        qualified_leads_count: int,
        business_contacts_found: int = 0,
        partnership_invitations_found: int = 0,
        free_collab_fit_count: int = 0,
        execution_seconds: float = 3.0
    ):
        """
        Updates keyword yield metrics after a search job using the 6-factor formula.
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

            efficiency = self.calculate_efficiency_score(
                total_results=tr,
                unique_creators=uc,
                qualified_creators=ql,
                business_contacts=business_contacts_found,
                partnership_invitations=partnership_invitations_found,
                free_collab_fit=free_collab_fit_count,
                execution_seconds=execution_seconds,
                search_count=sc
            )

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
