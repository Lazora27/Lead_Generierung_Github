"""
Overnight Autonomous Lead Discovery & Compliance Pipeline.
Runs multi-hour unattended harvesting (e.g. 16 hours) across YouTube, Podcasts,
Substack, Bluesky, GitHub, and recursive network graphs with rate-limit protection,
Windows sleep prevention, periodic checkpoints, and automated Excel exports.
"""
import os
import sys
import time
import math
import random
import logging
import argparse
import signal
from pathlib import Path
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Rich console formatting
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.live import Live

# Core project components
from database.storage_master import MasterLeadRepository
from pipeline.universal_discovery_engine import UniversalDiscoveryEngine
from intelligence.keyword_engine import KeywordIntelligenceEngine
from intelligence.brand_intelligence import PropFirmBrandIntelligence
from intelligence.funnel_telemetry import DiscoveryFunnelTelemetry
from exports.master_exporter import MasterExporter

console = Console()

# --- Windows Sleep Prevention ---
def set_windows_sleep_prevention(enable: bool = True):
    """
    Prevents Windows from automatically sleeping or turning into standby while the script is running.
    """
    if os.name == 'nt':
        try:
            import ctypes
            ES_CONTINUOUS = 0x80000000
            ES_SYSTEM_REQUIRED = 0x00000001
            ES_AWAYMODE_REQUIRED = 0x00000040
            if enable:
                flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_AWAYMODE_REQUIRED
                ctypes.windll.kernel32.SetThreadExecutionState(flags)
                logger.info("Windows Sleep Prevention ENABLED (ES_SYSTEM_REQUIRED).")
            else:
                ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
                logger.info("Windows Sleep Prevention DISABLED.")
        except Exception as e:
            logger.warning(f"Could not configure Windows sleep prevention: {e}")


# --- Logger Setup ---
LOGS_DIR = PROJECT_ROOT / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
log_filename = LOGS_DIR / f"overnight_run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(str(log_filename), encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("OvernightRunner")


class OvernightDiscoveryRunner:
    """
    Orchestrates continuous, polite, multi-hour lead discovery.
    """

    def __init__(
        self,
        duration_hours: float = 16.0,
        platforms: Optional[List[str]] = None,
        min_query_delay: float = 8.0,
        max_query_delay: float = 16.0,
        export_interval_minutes: float = 30.0
    ):
        self.duration_hours = duration_hours
        self.duration_seconds = duration_hours * 3600.0
        self.platforms = platforms or ["YOUTUBE", "PODCAST", "SUBSTACK", "BLUESKY", "GITHUB"]
        self.min_delay = min_query_delay
        self.max_delay = max_query_delay
        self.export_interval_seconds = export_interval_minutes * 60.0

        self.repo = MasterLeadRepository()
        self.engine = UniversalDiscoveryEngine(repo=self.repo)
        self.keyword_engine = KeywordIntelligenceEngine(repo=self.repo)
        self.brand_engine = PropFirmBrandIntelligence(repo=self.repo)
        self.telemetry = DiscoveryFunnelTelemetry(repo=self.repo)
        self.exporter = MasterExporter()

        self.start_time: float = 0.0
        self.end_time: float = 0.0
        self.last_export_time: float = 0.0
        self.is_running: bool = False
        self.executed_queries: set = self._load_executed_queries()

        # Session Metrics
        self.queries_attempted = 0
        self.queries_succeeded = 0
        self.new_creators_found = 0
        self.new_contacts_found = 0
        self.new_invitations_found = 0

    def _load_executed_queries(self) -> set:
        """
        Loads all previously executed queries from discovery_jobs DB and logs
        so we never search the same keyword/query twice.
        """
        import glob
        import re
        done = set()
        try:
            with self.repo._get_connection() as conn:
                rows = conn.execute(
                    "SELECT DISTINCT query_string FROM discovery_jobs WHERE query_string IS NOT NULL"
                ).fetchall()
                for r in rows:
                    q = (r[0] or "").strip().lower()
                    if q:
                        done.add(q)
        except Exception as e:
            logger.warning(f"Could not load executed queries from DB: {e}")

        for lf in glob.glob(str(LOGS_DIR / "*.log")):
            try:
                with open(lf, encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        m = re.search(r"Abfrage '(.+?)' beendet", line)
                        if m:
                            done.add(m.group(1).strip().lower())
            except Exception:
                pass
        logger.info(f"Deduplizierung aktiv: {len(done)} bereits gesuchte Queries werden uebersprungen.")
        return done

    def generate_overnight_query_queue(self) -> List[Dict[str, Any]]:
        """
        Generates a rich, diversified queue of targeted, non-duplicate search queries spanning:
        - Commercial Prop-Firm Brands (FTMO, Topstep, Apex, etc.)
        - Tactical Concepts (Futures, Forex SMC, Orderflow, Footprint)
        - Algo / Quant / EA Development
        - German Prop-Trading Niches & Extended Asset Classes
        - Direct Partnership & Collaboration intent permutations
        """
        raw_queue: List[Dict[str, Any]] = []

        # 1. Prop-Firm Brands Matrix (expanded)
        brand_queries = self.brand_engine.generate_brand_queries(max_per_brand=15)
        for bq in brand_queries:
            raw_queue.append({
                "query": bq["query"],
                "category": "PROP_FIRM_BRANDS",
                "source": "BrandEngine"
            })

        # 2. Category Taxonomies with Extended Intent Modifiers across all 16 asset/role classes
        categories = [
            "PROP_FIRM_BRANDS", "PROP_TRADING", "FUTURES", "FOREX", "ALGO_QUANT", "CRYPTO",
            "TRADING_PSYCHOLOGY", "INVESTING", "STOCKS", "INDICES", "COMMODITIES",
            "ETF", "BOERSE_WALLSTREET", "AUTOMATED_STRATEGIES",
            "FUNDAMENTAL_NEWS", "ROLES_COMMUNITIES"
        ]
        for cat in categories:
            cat_queries = self.keyword_engine.generate_search_queries(
                category=cat,
                with_intent_modifier=True,
                limit=500,
                use_extended_modifiers=True,
            )
            for cq in cat_queries:
                raw_queue.append({
                    "query": cq["query"],
                    "category": cat,
                    "keyword_id": cq.get("keyword_id"),
                    "source": "KeywordTaxonomy"
                })

        # 3. Direct Organic German & International Queries
        german_queries = [
            "Prop Trading Erfahrungen", "FTMO Erfahrungen deutsch",
            "Apex Trader Funding deutsch", "Fremdkapital Trading Test",
            "Futures Trading Deutsch", "Trading Kooperation Business E-Mail",
            "Trading Podcast Fremdkapital", "Daytrading Anfänger Fehler",
            "Automatisierter Handel MT5 MQL5", "DAX 40 Live Trading Analyse",
            "Hebelzertifikate Trading Strategie", "Aktien Trading Community Discord",
            "Trading Telegram Kanal Admin", "Krypto Futures Trading Deutsch",
            "Gold Trading Strategie XAUUSD Deutsch",
            "Prop Trading Steuer Deutschland", "Fremdkapitalkonto Auszahlung",
            "Trading Bot Vergleich Deutsch", "Algorithmisches Trading Python Deutsch",
            "Orderflow Chartanalyse Deutsch", "Smart Money Concepts Deutsch",
            "Trading Mentor Erfahrungen", "Börsenbrief Test Erfahrungen",
        ]
        for gq in german_queries:
            raw_queue.append({
                "query": gq,
                "category": "GERMAN_TRADING",
                "source": "DirectOrganic"
            })

        # 4. High-Authority Sponsor & Agency Reverse-Engineering Queries
        authority_queries = [
            '"Use code" "Apex Trader Funding"', '"Use code" "FTMO"',
            '"Use code" "Topstep"', '"Sponsored by Bybit"',
            '"TradingView link" "discount"', '"FundedNext" "discount code"',
            '"Trading course" "Discord community"', '"For business inquiries" "management@"',
            '"Trading podcast" "sponsor"', '"Media kit" "Trading"',
            '"Apex Trader Funding review" "payout proof"', '"FTMO payout proof" "interview"',
            '"Funded trader interview" "strategy"', '"Prop firm" "business inquiries"',
            '"Algorithmic trading" "newsletter"', '"Quantitative trading" "substack"',
            '"MQL5" "github" "strategy"', '"TradingView" "PineScript" "github"',
            '"Orderflow" "podcast" "guest"', '"Forex" "media kit" "sponsor"',
        ]
        for aq in authority_queries:
            raw_queue.append({
                "query": aq,
                "category": "AUTHORITY_SPONSOR",
                "source": "SponsorReverseEngineering"
            })

        # 5. Cross-Niche x Platform/Format Permutations to ensure full multi-day coverage (52h+)
        extra_topics = [
            "FTMO", "Apex Trader Funding", "Topstep", "FundedNext", "The5ers",
            "FundingPips", "Take Profit Trader", "E8 Markets", "MyFundedFutures",
            "Bulenox", "Earn2Trade", "TradeDay", "Blue Guardian", "BrightFunded",
            "Maven Trading", "AquaFunded", "FXIFY", "Instant Funding", "Tradeify",
            "Prop Trading", "Funded Trader", "Fremdkapital Trading", "Futures Orderflow",
            "Smart Money Concepts", "ICT Trading", "Fair Value Gap", "Order Block",
            "Volume Profile", "Footprint Chart", "Market Profile TPO", "Cumulative Volume Delta",
            "MQL5 Expert Advisor", "MQL4 EA", "PineScript Strategy", "TradingView Indicator",
            "Python Backtesting", "QuantConnect", "NinjaTrader 8", "Sierra Chart", "cTrader cBot",
            "XAUUSD Gold Trading", "NQ Futures", "ES Futures", "DAX40 Trading",
            "EURUSD Scalping", "GBPUSD Price Action", "US30 Day Trading", "NAS100 Scalping",
            "Crypto Perps", "Bybit Futures", "Options Trading 0DTE", "Quantitative Finance",
            "Algorithmic Trading", "Statistical Arbitrage", "Trading Psychology", "Risk Management",
            "Dividend Investing", "Swing Trading Stocks", "Macro Economics Trading", "Forex Signals",
        ]
        extra_angles = [
            "youtube channel", "substack newsletter", "podcast guest", "github repo",
            "discord server", "telegram group", "review 2026", "payout proof",
            "business inquiries", "sponsorship", "affiliate program", "trading journal",
            "indicator script", "ea source code", "live trading stream",
            "kooperation", "erfahrungsbericht", "strategie test", "media kit",
            "partnerships", "business email", "guest post", "interview",
            "community admin", "mentor coaching", "backtest results", "python code",
            "rules explained", "deutsch", "español",
        ]
        for topic in extra_topics:
            for angle in extra_angles:
                raw_queue.append({
                    "query": f"{topic} {angle}",
                    "category": "EXTENDED_MATRIX",
                    "source": "MatrixExpansion"
                })

        # 6. Additional Multi-Keyword Intent Combinations (Niche x Outreach Phrase)
        niche_combos = [
            "Prop Firm", "Futures Trading", "Forex Trading", "Algo Trading",
            "Quant Trading", "Day Trading", "Crypto Trading", "Stock Trading",
            "Options Trading", "Gold XAUUSD", "DAX Trading", "MQL5", "PineScript",
            "Orderflow", "Smart Money", "Trading Bot", "Fremdkapital", "Börse",
            "Funded Account", "Trading Challenge", "Swing Trading", "Scalping",
            "Copy Trading", "Trading Journal", "Backtesting", "Expert Advisor",
            "MetaTrader 5", "TradingView", "NinjaTrader", "Sierra Chart",
            "NQ Futures", "ES Futures", "US30", "NAS100", "EURUSD", "GBPJPY",
            "Bitcoin Futures", "DeFi Perps", "Dividend Stocks", "ETF Investing",
            "Financial Education", "Trading Psychology", "Risk Management",
            "Macro Trading", "News Trading", "Earnings Trading", "0DTE Options",
            "Cuentas Fondeadas", "Mesa Proprietaria", "Prop Trading France",
        ]
        outreach_phrases = [
            '"for business inquiries"', '"business email"', '"open for collaborations"',
            '"looking for partnerships"', '"media kit"', '"sponsor"',
            '"editorial submissions"', '"guest contributions"', '"data partnerships"',
            '"research partnerships"', '"kooperationsanfragen"', '"geschäftliche anfragen"',
            '"offen für kooperationen"', '"partner werden"', '"kontakt impressum"',
            '"discord.gg"', '"t.me/"', '"substack.com"', '"github.com"',
            '"youtube.com"', '"podcast"', '"newsletter"', '"affiliate"',
            '"collaboration inquiries"', '"partnership inquiries"', '"content partnerships"',
            '"community partnerships"', '"send me your proposals"', '"review"',
            '"payout"', '"strategy"', '"indicator"', '"source code"',
            '"erfahrungen"', '"vergleich"', '"test"', '"coaching"',
            '"mentorship"', '"vip group"', '"signal group"', '"webhook"',
            '"trading bot"', '"backtest"', '"live stream"', '"interview"',
            '"guest post"', '"write for us"', '"submit resource"', '"brand deal"',
            '"sponsorship"', '"promo code"', '"discount code"', '"referral"',
            '"creator"', '"influencer"', '"analyst"', '"quant"',
            '"developer"', '"founder"', '"admin"', '"host"',
            '"2025"', '"2026"', '"deutsch"', '"english"',
        ]
        for nc in niche_combos:
            for op in outreach_phrases:
                raw_queue.append({
                    "query": f"{nc} {op}",
                    "category": "INTENT_MATRIX",
                    "source": "IntentExpansion"
                })

        # Filter out already executed queries & deduplicate within queue
        queue: List[Dict[str, Any]] = []
        seen = set(self.executed_queries)
        for item in raw_queue:
            q_norm = (item["query"] or "").strip().lower()
            if q_norm and q_norm not in seen:
                seen.add(q_norm)
                queue.append(item)

        random.shuffle(queue)
        logger.info(f"Frische deduplizierte Query-Queue erstellt: {len(queue)} neue Suchbegriffe.")
        return queue

    def run(self):
        """
        Executes the overnight discovery run for the specified duration.
        """
        self.start_time = time.time()
        self.end_time = self.start_time + self.duration_seconds
        self.last_export_time = self.start_time
        self.is_running = True

        set_windows_sleep_prevention(True)

        target_time_str = datetime.fromtimestamp(self.end_time).strftime("%d.%m.%Y um %H:%M:%S Uhr")
        console.print(Panel(
            f"[bold green]🌙 OVERNIGHT DISCOVERY RUN GESTARTET[/]\n\n"
            f"  • [bold]Dauer:[/] [cyan]{self.duration_hours} Stunden[/]\n"
            f"  • [bold]Geplantes Ende:[/] [cyan]{target_time_str}[/]\n"
            f"  • [bold]Aktive Plattformen:[/] {', '.join(self.platforms)}\n"
            f"  • [bold]Puffer & Jitter:[/] {self.min_delay}s – {self.max_delay}s zwischen Abfragen\n"
            f"  • [bold]Auto-Export Intervall:[/] alle {self.export_interval_seconds / 60:.0f} Minuten\n"
            f"  • [bold]Logdatei:[/] {log_filename}\n"
            f"  • [bold]Windows Standby:[/] Blockiert (PC schläft nicht ein)\n\n"
            f"[dim]Drücken Sie Strg+C für einen sauberen Abbruch mit sofortigem Datenexport.[/]",
            title="🚀 Automation Hub",
            border_style="green"
        ))

        query_queue = self.generate_overnight_query_queue()
        queue_idx = 0

        try:
            while self.is_running and time.time() < self.end_time:
                # Refill queue if exhausted
                if queue_idx >= len(query_queue):
                    logger.info("Query-Queue durchlaufen. Regeneriere frische Permutationen...")
                    query_queue = self.generate_overnight_query_queue()
                    queue_idx = 0

                item = query_queue[queue_idx]
                queue_idx += 1

                query_text = item["query"]
                category = item.get("category", "GENERAL")
                kw_id = item.get("keyword_id")

                now = time.time()
                remaining_sec = max(0, self.end_time - now)
                rem_td = timedelta(seconds=int(remaining_sec))
                elapsed_td = timedelta(seconds=int(now - self.start_time))

                console.print(
                    f"\n[bold cyan]─── [Verbleibend: {rem_td} | Abfrage #{self.queries_attempted + 1}] ───[/]\n"
                    f"🔍 [bold white]Suchbegriff:[/] '{query_text}' [dim]({category})[/]"
                )

                # Execute multi-platform query with isolated safety
                try:
                    res = self.engine.run_multi_platform_query(
                        query=query_text,
                        platforms=self.platforms,
                        limit_per_platform=4
                    )
                    self.queries_succeeded += 1
                    new_creators = res.get("new_creators_persisted", 0)
                    contacts = res.get("contacts_found", 0)
                    invitations = res.get("partnership_invitations_found", 0)

                    self.new_creators_found += new_creators
                    self.new_contacts_found += contacts
                    self.new_invitations_found += invitations

                    logger.info(
                        f"Abfrage '{query_text}' beendet in {res.get('duration_seconds', 0)}s: "
                        f"+{new_creators} Creator, +{contacts} Kontakte, +{invitations} Einladungen."
                    )

                    # Update keyword intelligence
                    if kw_id:
                        self.keyword_engine.record_search_performance(
                            keyword_id=kw_id,
                            results_found=res.get("raw_results_discovered", 0),
                            unique_creators_found=new_creators,
                            qualified_leads_count=invitations
                        )

                except Exception as e:
                    logger.error(f"Fehler bei Abfrage '{query_text}': {e}")
                    self.repo.log_dead_letter("OVERNIGHT_LOOP", query_text, str(e))

                self.executed_queries.add(query_text.strip().lower())
                self.queries_attempted += 1

                # Check if automatic checkpoint export is due
                if (time.time() - self.last_export_time) >= self.export_interval_seconds:
                    self._perform_checkpoint_export()

                # Polite Pacing Jitter
                jitter = random.uniform(self.min_delay, self.max_delay)
                time.sleep(jitter)

        except KeyboardInterrupt:
            console.print("\n[yellow]⚠️ Manueller Abbruch durch Nutzer (Strg+C) empfangen. Fahre sauber herunter...[/]")
        finally:
            self.shutdown()

    def _perform_checkpoint_export(self):
        """
        Exports periodic snapshots to CSV and Excel so no data is lost even on power loss.
        """
        logger.info("⏱️ Führe periodischen Checkpoint-Export aus...")
        self.last_export_time = time.time()
        try:
            csv_path = self.exporter.export_csv()
            logger.info(f"✓ CSV-Checkpoint gesichert nach: {csv_path}")
        except Exception as e:
            logger.warning(f"Fehler beim CSV-Checkpoint-Export: {e}")
        try:
            excel_path = self.exporter.export_excel()
            logger.info(f"✓ Excel-Checkpoint gesichert nach: {excel_path}")
        except Exception as e:
            logger.warning(f"Excel-Checkpoint uebersprungen ({e})")

    def shutdown(self):
        """
        Clean shutdown: final exports, restoring sleep state, and final funnel overview.
        """
        self.is_running = False
        set_windows_sleep_prevention(False)

        console.print("\n[bold cyan]📊 Generiere finalen Abschluss-Export...[/]")
        try:
            excel_path = self.exporter.export_excel()
            csv_path = self.exporter.export_csv()
            console.print(f"[bold green]✓ CSV Master-Datei:[/] {csv_path}")
            console.print(f"[bold green]✓ CSV Kontakte (E-Mails):[/] {self.exporter.exports_dir / 'business_contacts.csv'}")
            console.print(f"[bold green]✓ CSV Communities & Socials:[/] {self.exporter.exports_dir / 'network_and_communities.csv'}")
            console.print(f"[dim]✓ Optional Excel Workbook aktualisiert:[/] {excel_path}")
        except Exception as e:
            console.print(f"[red]Fehler beim finalen Export: {e}[/]")

        # Display Final Run Summary
        elapsed_sec = max(1, int(time.time() - self.start_time))
        el_td = timedelta(seconds=elapsed_sec)

        summary_table = Table(title="🏁 Overnight Discovery Abschlussbericht", border_style="green")
        summary_table.add_column("Metrik", style="bold")
        summary_table.add_column("Wert", justify="center", style="cyan")

        summary_table.add_row("Laufzeit", str(el_td))
        summary_table.add_row("Ausgeführte Suchabfragen", f"{self.queries_succeeded} / {self.queries_attempted}")
        summary_table.add_row("Neu erfasste Creator", str(self.new_creators_found))
        summary_table.add_row("Neu entdeckte Business-E-Mails", str(self.new_contacts_found))
        summary_table.add_row("Kooperations-Hinweise (Intent)", str(self.new_invitations_found))
        console.print(summary_table)

        # Print Lifetime Funnel
        f = self.telemetry.get_lifetime_funnel()
        console.print(Panel(
            f"[bold green]GESAMTER DATENBANK-STAND NACH OVERNIGHT-RUN[/]\n\n"
            f"  • Unique Creator im Master:   [bold cyan]{f['unique_creators']}[/]\n"
            f"  • Verifizierte E-Mail-Kontakte: [bold green]{f['creators_with_business_contacts']}[/]\n"
            f"  • Kooperations-Möglichkeiten:  [bold yellow]{f['partnership_opportunities']}[/]\n"
            f"  • Vollständige Logdatei:       [dim]{log_filename}[/]",
            title="💎 Master Creator Intelligence Status",
            border_style="cyan"
        ))


def main():
    parser = argparse.ArgumentParser(description="Overnight Autonomous Lead Discovery & Compliance Pipeline")
    parser.add_argument("--hours", type=float, default=16.0, help="Geplante Laufzeit in Stunden (Standard: 16.0)")
    parser.add_argument("--min-delay", type=float, default=8.0, help="Minimale Pause zwischen Abfragen in Sekunden")
    parser.add_argument("--max-delay", type=float, default=16.0, help="Maximale Pause zwischen Abfragen in Sekunden")
    parser.add_argument("--export-interval", type=float, default=30.0, help="Intervall für automatische Excel-Sicherungen in Minuten")

    args = parser.parse_args()

    runner = OvernightDiscoveryRunner(
        duration_hours=args.hours,
        min_query_delay=args.min_delay,
        max_query_delay=args.max_delay,
        export_interval_minutes=args.export_interval
    )

    # Register signal handler for clean Ctrl+C
    def sig_handler(sig, frame):
        runner.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGINT, sig_handler)
    runner.run()


if __name__ == "__main__":
    main()
