"""
Command Line Interface for the Partnership Intent & Compliance Engine.
"""
import argparse
import json
import sys
import webbrowser
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from core.models import Platform, LegalCategory
from core.intent_scorer import PartnershipIntentScorer
from database.storage import LeadRepository
from pipeline.lead_engine import LeadGenerationEngine
from pipeline.query_generator import QueryGenerator
from config.settings import default_settings
from config.keywords import SEARCH_KEYWORDS
from database.storage_master import MasterLeadRepository
from discovery.youtube_discovery_engine import YouTubeDiscoveryEngine
from discovery.substack_adapter import SubstackDiscoveryAdapter
from discovery.reddit_adapter import RedditDiscoveryAdapter
from discovery.podcast_adapter import PodcastDiscoveryAdapter
from discovery.bluesky_adapter import BlueskyDiscoveryAdapter
from discovery.github_adapter import GitHubDiscoveryAdapter
from intelligence.keyword_engine import KeywordIntelligenceEngine
from intelligence.funnel_telemetry import DiscoveryFunnelTelemetry
from exports.master_exporter import MasterExporter
from pipeline.universal_discovery_engine import UniversalDiscoveryEngine

console = Console()


def cmd_funnel():
    """
    Displays the visual discovery funnel and platform efficiency matrix.
    """
    telemetry = DiscoveryFunnelTelemetry()
    f = telemetry.get_lifetime_funnel()

    # 1. Visual Global Funnel
    console.print(Panel(
        f"[bold cyan]LIFETIME DISCOVERY CONVERSION FUNNEL[/]\n\n"
        f"  1. Erfasste Such-Kandidaten (Raw)       │  [bold white]{f['raw_search_results']:>6}[/]\n"
        f"                                          ▼\n"
        f"  2. Eindeutige Creator (Unique)          │  [bold cyan]{f['unique_creators']:>6}[/]  [dim](Direkt: {f['direct_discovery_creators']} | Rekursiv: {f['recursive_network_creators']})[/]\n"
        f"                                          ▼\n"
        f"  3. Thematisch relevante Creator         │  [bold blue]{f['thematically_relevant']:>6}[/]  [dim]({f['conversion_rates']['unique_to_thematic_pct']}% d. Creator)[/]\n"
        f"                                          ▼\n"
        f"  4. Reichweiten-Status                   │  [bold blue]{f['active_creators']:>6}[/]  [dim](Aktiv: {f['active_creators']} | Dormant: {f['dormant_creators']} | Unbekannt: {f['unknown_reach_creators']})[/]\n"
        f"                                          ▼\n"
        f"  5. Eindeutige E-Mail-Kontakte           │  [bold green]{f['creators_with_business_contacts']:>6}[/]  [dim]({f['conversion_rates']['unique_to_contact_pct']}% d. Creator)[/]\n"
        f"                                          ▼\n"
        f"  6. Passende Kooperationshinweise        │  [bold yellow]{f['partnership_opportunities']:>6}[/]  [dim]({f['conversion_rates']['unique_to_intent_pct']}% d. Creator)[/]\n"
        f"                                          ▼\n"
        f"  7. Geprüfte Kooperationsanfragen        │  [bold yellow]{f['reviewed_for_outreach']:>6}[/]\n"
        f"                                          ▼\n"
        f"  8. ⚖️ Freigegebene Partner (§ 7 UWG)     │  [bold green]{f['outreach_approved']:>6}[/]  [dim](Streng 0 ohne manuelle Freigabe)[/]\n\n"
        f"  [dim]🔗 Getrackte Creator-Netzwerkkanten:[/] [bold magenta]{f['network_edges_tracked']}[/]",
        title="📊 End-to-End Lifetime Discovery Funnel",
        border_style="cyan"
    ))

    # 2. Platform Efficiency Matrix Table
    matrix = telemetry.get_platform_efficiency_matrix()
    tbl = Table(title="⚡ Plattform-Effizienz-Matrix", border_style="green")
    tbl.add_column("Plattform", style="bold")
    tbl.add_column("Accounts", justify="center")
    tbl.add_column("Business E-Mails", justify="center", style="green")
    tbl.add_column("Contact Rate", justify="center")
    tbl.add_column("High-Intent Leads", justify="center", style="yellow")
    tbl.add_column("Fehlerquote", justify="center")
    tbl.add_column("Status", justify="center")

    for row in matrix:
        tbl.add_row(
            row["platform"],
            str(row["accounts_captured"]),
            str(row["business_contacts"]),
            row["contact_discovery_rate"],
            str(row["high_intent_leads"]),
            row["error_rate"],
            row["status"]
        )

    console.print(tbl)


def cmd_master_stats():
    """
    Displays real-time relational counts across master database tables.
    """
    repo = MasterLeadRepository()
    stats = repo.get_master_stats()
    
    table = Table(title="💎 Master Creator Database Relational Telemetry", border_style="cyan")
    table.add_column("Entity / Metrik", style="bold")
    table.add_column("Anzahl", justify="center", style="bold green")

    table.add_row("Total Creators", str(stats["creators"]))
    table.add_row("Connected Accounts", str(stats["accounts"]))
    table.add_row("Verified Business Emails", str(stats["business_emails"]))
    table.add_row("Prop-Firm Sponsor Alignments", str(stats["prop_firm_sponsorships"]))
    table.add_row("🟢 High-Intent Qualified Leads", str(stats["green_intent_leads"]))
    table.add_row("⚖️ Outreach Approved (§ 7 UWG)", str(stats["outreach_approved"]))
    
    console.print(table)


def cmd_discover_youtube(query: str, max_results: int = 5):
    console.print(f"[cyan]🚀 Starte YouTube Discovery für Query: '[bold]{query}[/]' (Max: {max_results})...[/]")
    engine = YouTubeDiscoveryEngine()
    bundles = engine.discover_from_query(query=query, max_results=max_results)
    console.print(f"[bold green]✓ Discovery abgeschlossen: {len(bundles)} neue Creator-Profile extrahiert und in DB persistiert.[/]")
    cmd_master_stats()


def cmd_discover_substack(query: str, limit: int = 5):
    console.print(f"[cyan]🚀 Starte Substack Discovery für: '[bold]{query}[/]'...[/]")
    adapter = SubstackDiscoveryAdapter()
    bundles = adapter.discover_newsletters(query=query, limit=limit)
    console.print(f"[bold green]✓ Substack Discovery abgeschlossen: {len(bundles)} Newsletter erfasst.[/]")
    cmd_master_stats()


def cmd_discover_reddit(query: str, limit: int = 5):
    console.print(f"[cyan]🚀 Starte Reddit Community Discovery für: '[bold]{query}[/]'...[/]")
    adapter = RedditDiscoveryAdapter()
    bundles = adapter.discover_communities(query=query, limit=limit)
    console.print(f"[bold green]✓ Reddit Discovery abgeschlossen: {len(bundles)} Subreddits erfasst.[/]")
    cmd_master_stats()


def cmd_discover_podcast(query: str, limit: int = 5):
    console.print(f"[cyan]🚀 Starte Podcast Discovery für: '[bold]{query}[/]'...[/]")
    adapter = PodcastDiscoveryAdapter()
    bundles = adapter.discover_podcasts(query=query, limit=limit)
    console.print(f"[bold green]✓ Podcast Discovery abgeschlossen: {len(bundles)} Podcasts & RSS Feeds analysiert.[/]")
    cmd_master_stats()


def cmd_discover_bluesky(query: str, limit: int = 5):
    console.print(f"[cyan]🚀 Starte Bluesky Discovery über AT Protocol für: '[bold]{query}[/]'...[/]")
    adapter = BlueskyDiscoveryAdapter()
    bundles = adapter.discover_creators(query=query, limit=limit)
    console.print(f"[bold green]✓ Bluesky Discovery abgeschlossen: {len(bundles)} Trader/Analysten erfasst.[/]")
    cmd_master_stats()


def cmd_discover_github(query: str, limit: int = 5):
    console.print(f"[cyan]🚀 Starte GitHub Quant Discovery für: '[bold]{query}[/]'...[/]")
    adapter = GitHubDiscoveryAdapter()
    bundles = adapter.discover_quant_creators(query=query, limit=limit)
    console.print(f"[bold green]✓ GitHub Quant Discovery abgeschlossen: {len(bundles)} Algo-Trader & Repos erfasst.[/]")
    cmd_master_stats()


def cmd_discover_batch(category: str = "PROP_TRADING", max_queries: int = 3, results_per_query: int = 5):
    console.print(f"[bold cyan]⚡ Starte automatisierten Discovery-Batch für Kategorie: {category}...[/]")
    engine = YouTubeDiscoveryEngine()
    bundles = engine.run_discovery_batch(category=category, max_queries=max_queries, results_per_query=results_per_query)
    console.print(f"[bold green]✓ Batch Discovery erfolgreich abgeschlossen! {len(bundles)} Profile verarbeitet.[/]")
    cmd_master_stats()


def _print_truncation_warning(res: Dict[str, Any]) -> None:
    """Prints a CLI warning when discovery pagination was truncated by max_pages."""
    telemetry = res.get("telemetry") or {}
    if not telemetry.get("pagination_truncated"):
        return
    entries = [
        entry
        for entry in (telemetry.get("truncated_platforms") or [])
        if isinstance(entry, dict)
    ]
    platforms = sorted({entry.get("platform") or "UNKNOWN" for entry in entries})
    platform_str = ", ".join(platforms) if platforms else "unbekannt"
    detail_parts = []
    for entry in entries:
        meta = []
        if entry.get("max_pages") is not None:
            meta.append(f"max_pages={entry['max_pages']}")
        if entry.get("limit") is not None:
            meta.append(f"limit={entry['limit']}")
        if entry.get("collected") is not None:
            meta.append(f"collected={entry['collected']}")
        if meta:
            detail_parts.append(f"{entry.get('platform') or 'UNKNOWN'} ({', '.join(meta)})")
    detail_str = f" — Details: {'; '.join(detail_parts)}" if detail_parts else ""
    console.print(
        f"[yellow]⚠ Pagination-Limit erreicht ({len(entries)} gekürzt; gekürzte Plattformen: {platform_str}){detail_str}.[/]"
    )


def cmd_discover_universal(query: str, limit: int = 5):
    console.print(f"[cyan]🚀 Starte Universal Multi-Platform Discovery für: '[bold]{query}[/]' (Limit: {limit} je Plattform)...[/]")
    engine = UniversalDiscoveryEngine()
    res = engine.run_multi_platform_query(query=query, limit_per_platform=limit)
    console.print(
        f"[bold green]✓ Universal Discovery abgeschlossen in {res['duration_seconds']}s:[/] "
        f"Erfasst: {res['raw_results_discovered']} Roh-Kandidaten, {res['new_creators_persisted']} neue Creator, "
        f"{res['contacts_found']} Kontakte, {res['partnership_invitations_found']} Kooperations-Hinweise."
    )
    _print_truncation_warning(res)
    cmd_master_stats()


def cmd_discover_brand_matrix(brands: int = 5, limit: int = 5):
    console.print(f"[bold cyan]⚡ Starte Prop-Firm Brand Discovery Matrix (Top {brands} Brands, {limit} je Plattform)...[/]")
    engine = UniversalDiscoveryEngine()
    res = engine.run_brand_discovery_matrix(max_brands=brands, limit_per_platform=limit)
    console.print(
        f"[bold green]✓ Brand Matrix Discovery abgeschlossen:[/] "
        f"{res['queries_executed']} Abfragen ausgeführt, {res['total_new_creators']} neue Creator, "
        f"{res['total_contacts']} Kontakte erfasst."
    )
    _print_truncation_warning(res)
    cmd_master_stats()


def cmd_export_master(session_id: Optional[str] = None):
    console.print("[cyan]📊 Generiere Master Excel Workbook und CSV...[/]")
    exporter = MasterExporter()
    excel_path = exporter.export_excel(session_id=session_id)
    csv_path = exporter.export_csv()
    telemetry_path = exporter.export_telemetry_json(session_id=session_id)
    console.print(f"[bold green]✓ Excel Workbook erstellt:[/] {excel_path}")
    console.print(f"[bold green]✓ Flat CSV erstellt:[/] {csv_path}")
    if telemetry_path is not None:
        console.print(f"[bold green]✓ Discovery Telemetry JSON erstellt:[/] {telemetry_path}")


def cmd_test_statement(statement: str, email: str = "partner@example.com"):
    """
    Evaluates any statement or bio on the fly and prints a rich legal breakdown.
    """
    scorer = PartnershipIntentScorer()
    res = scorer.evaluate(text=statement, detected_email=email)

    table = Table(title="📊 Partnership Intent Score Aufschlüsselung (100 Pkt. Max)", border_style="cyan")
    table.add_column("Kriterium", style="bold")
    table.add_column("Max", justify="center")
    table.add_column("Erreicht", justify="center", style="bold green")

    b = res.breakdown
    table.add_row("Ausdrückliche Einladung zu Kooperationen", "25", str(b.invitation_to_collaborate))
    table.add_row("Ausdrückliche Einladung per E-Mail", "25", str(b.invitation_via_email))
    table.add_row("Interesse an Content-Partnerschaften", "20", str(b.content_partnership_interest))
    table.add_row("Interesse an Research und Daten", "15", str(b.research_and_data_interest))
    table.add_row("Passende Zielgruppe (Trading/Finance)", "10", str(b.niche_relevance))
    table.add_row("Aktualität der Einladung", "5", str(b.recency_bonus))
    table.add_section()
    table.add_row("GESAMTERGEBNIS", "100", f"{res.score} Punkte")

    console.print(table)

    badge = "[bold green]🟢 KATEGORIE GRÜN (Freigegeben)[/]" if res.category == LegalCategory.GREEN else (
        "[bold yellow]🟡 KATEGORIE GELB (Prüfung nötig)[/]" if res.category == LegalCategory.YELLOW else
        "[bold red]🔴 KATEGORIE ROT (Blockiert)[/]"
    )

    console.print(Panel(
        f"{badge}\n\n[bold]Rechtliche Begründung (§ 7 UWG):[/]\n{res.legal_justification}\n\n"
        f"[bold]Erkannte Phrasen:[/]\n- " + ("\n- ".join(res.matched_phrases) if res.matched_phrases else "Keine"),
        title="Juristisches Prüfergebnis"
    ))


def cmd_seed_demo():
    """
    Seeds database with exemplary creator profiles representing all legal tiers.
    """
    engine = LeadGenerationEngine()
    demo_profiles = [
        {
            "creator_name": "TradingEdge Insights",
            "platform": Platform.YOUTUBE,
            "raw_bio_text": "Daily Prop Trading & Market analysis. Please email me your content partnership proposals to partnerships@tradingedge.com. Open to research data.",
            "source_url": "https://youtube.com/@tradingedge/about",
            "explicit_email": "partnerships@tradingedge.com",
            "niche": "Trading"
        },
        {
            "creator_name": "QuantData Research",
            "platform": Platform.WEBSITE,
            "raw_bio_text": "Quantitative trading research and statistics. Looking for research and data partnerships. Submit your research or backtest data to data@quantresearch.io.",
            "source_url": "https://quantresearch.io/collaborate",
            "explicit_email": "data@quantresearch.io",
            "niche": "Trading"
        },
        {
            "creator_name": "Forex DayTrader Community",
            "platform": Platform.YOUTUBE,
            "raw_bio_text": "Live trading streams every morning. Send me useful trading resources for my community to contact@forexdaytrader.com.",
            "source_url": "https://youtube.com/@forexdaytrader/about",
            "explicit_email": "contact@forexdaytrader.com",
            "niche": "Forex"
        },
        {
            "creator_name": "CryptoBull Daily",
            "platform": Platform.INSTAGRAM,
            "raw_bio_text": "Crypto market trends & Bitcoin updates. Open for business. Inquiries welcome at business@cryptobull.com.",
            "source_url": "https://instagram.com/cryptobull",
            "explicit_email": "business@cryptobull.com",
            "niche": "Crypto"
        },
        {
            "creator_name": "Python Quant Dev",
            "platform": Platform.LINKEDIN,
            "raw_bio_text": "Algorithmic trader & backtester. Open for work. Seeking full-time quant analyst roles. Email: alex@quantdev.com.",
            "source_url": "https://linkedin.com/in/quantdev",
            "explicit_email": "alex@quantdev.com",
            "niche": "Trading"
        },
        {
            "creator_name": "Scalping Pro",
            "platform": Platform.YOUTUBE,
            "raw_bio_text": "Scalping setups for futures. Business email: scalper@pro.com. NO UNSOLICITED OFFERS. NO MARKETING.",
            "source_url": "https://youtube.com/@scalpingpro/about",
            "explicit_email": "scalper@pro.com",
            "niche": "Futures"
        }
    ]

    console.print(f"[cyan]Verarbeite {len(demo_profiles)} Test-Profile durch die Lead Engine...[/]")
    leads = engine.batch_process(demo_profiles)
    console.print(f"[green]Erfolgreich {len(leads)} Leads analysiert, bewertet und in die Datenbank geschrieben![/]")


def cmd_stats():
    repo = LeadRepository()
    stats = repo.get_stats()
    table = Table(title="📈 Datenbank Statistik & Compliance Status", border_style="green")
    table.add_column("Metrik", style="bold")
    table.add_column("Wert", justify="center", style="cyan")

    table.add_row("Gesamt Leads", str(stats["total"]))
    table.add_row("🟢 Freigegeben (GRÜN)", str(stats["green"]))
    table.add_row("🟡 Manuelle Prüfung (GELB)", str(stats["yellow"]))
    table.add_row("🔴 Blockiert (ROT)", str(stats["red"]))
    table.add_row("Ø Partnership Intent Score", f"{stats['average_score']}/100")
    table.add_row("Eingetragene Opt-Outs", str(stats["opt_outs"]))
    console.print(table)


def cmd_export():
    repo = LeadRepository()
    json_path = default_settings.data_dir / "leads.json"
    csv_path = default_settings.exports_dir / "leads_compliance_export.csv"
    
    n_json = repo.export_to_json(json_path)
    n_csv = repo.export_to_csv(csv_path)
    telemetry_json = MasterExporter().export_telemetry_json(
        default_settings.data_dir / "discovery_telemetry.json"
    )

    console.print(f"[green]✓ Exportiert: {n_json} Leads nach {json_path}[/]")
    console.print(f"[green]✓ Exportiert: {n_csv} Leads nach {csv_path}[/]")
    if telemetry_json is not None:
        console.print(f"[green]✓ Exportiert: Discovery-Telemetrie nach {telemetry_json}[/]")


def cmd_optout(email: str):
    repo = LeadRepository()
    repo.register_opt_out(email)
    console.print(f"[red]✓ Opt-Out erfolgreich registriert für: {email}[/]")
    console.print("[dim]Alle zukünftigen und bestehenden Datensätze dieser E-Mail wurden dauerhaft blockiert.[/]")


def cmd_queries():
    console.print("[bold cyan]Generierte Google / YouTube Suchabfragen für Lead-Discovery:[/]")
    queries = QueryGenerator.generate_google_queries("Trading", "youtube.com")
    for i, q in enumerate(queries, 1):
        console.print(f"[dim]{i:2d}.[/] {q}")


def create_dashboard_handler(
    ui_dir: Path,
    repo: Optional[MasterLeadRepository] = None,
    lead_repo: Optional[LeadRepository] = None,
):
    """Creates an HTTP request handler serving the dashboard UI and local telemetry/leads API."""
    telemetry_repo = repo or MasterLeadRepository()
    leads_repository = lead_repo or LeadRepository()

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(ui_dir), **kwargs)

        def _send_json(self, status: int, payload: Dict[str, Any]):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/api/leads":
                query = parse_qs(parsed.query)
                raw_category = (query.get("category", [None])[0] or "").strip().upper()
                category = None
                if raw_category:
                    try:
                        category = LegalCategory(raw_category)
                    except ValueError:
                        self._send_json(400, {"error": "Invalid category", "category": raw_category})
                        return

                raw_min_score = query.get("min_score", [None])[0]
                min_score = 0
                if raw_min_score is not None and raw_min_score.strip() != "":
                    try:
                        min_score = int(raw_min_score.strip())
                    except ValueError:
                        self._send_json(400, {"error": "Invalid min_score", "min_score": raw_min_score})
                        return
                    if min_score < 0 or min_score > 100:
                        self._send_json(400, {"error": "min_score must be between 0 and 100"})
                        return

                raw_limit = query.get("limit", [None])[0]
                limit = 1000
                if raw_limit is not None and raw_limit.strip() != "":
                    try:
                        limit = int(raw_limit.strip())
                    except ValueError:
                        self._send_json(400, {"error": "Invalid limit", "limit": raw_limit})
                        return
                    if limit < 1:
                        self._send_json(400, {"error": "limit must be >= 1"})
                        return

                leads = leads_repository.list_leads(category=category, min_score=min_score, limit=limit)
                payload = [lead.to_dict() for lead in leads]
                self._send_json(200, {"leads": payload, "count": len(payload)})
                return

            if parsed.path == "/api/telemetry/sessions":
                sessions = telemetry_repo.list_discovery_telemetry_sessions()
                self._send_json(200, {"sessions": sessions})
                return

            if parsed.path == "/api/telemetry":
                query = parse_qs(parsed.query)
                raw_session_id = query.get("session_id", [None])[0]
                session_id = raw_session_id.strip() if raw_session_id else None
                telemetry = telemetry_repo.get_latest_discovery_telemetry(session_id=session_id)
                if telemetry is None:
                    if session_id:
                        self._send_json(404, {"error": "Session not found", "session_id": session_id})
                    else:
                        self._send_json(200, {"pagination_truncated": False, "truncated_platforms": []})
                    return
                self._send_json(200, telemetry)
                return

            super().do_GET()

    return Handler


def _resolve_server_port(server: Any, default_port: int) -> int:
    """Extracts a valid integer port (1-65535) from server.server_address, falling back to default_port."""
    addr = getattr(server, "server_address", None)
    if isinstance(addr, (tuple, list)) and len(addr) >= 2:
        candidate = addr[1]
        if isinstance(candidate, int) and not isinstance(candidate, bool) and 1 <= candidate <= 65535:
            return candidate
    return default_port


def cmd_serve(port: int = 8088, open_browser: bool = True, server_factory=HTTPServer):
    cmd_export()
    ui_dir = Path(__file__).parent / "ui"
    handler_cls = create_dashboard_handler(
        ui_dir,
        repo=MasterLeadRepository(),
        lead_repo=LeadRepository(),
    )

    server = server_factory(("127.0.0.1", port), handler_cls)
    actual_port = _resolve_server_port(server, port)
    url = f"http://127.0.0.1:{actual_port}/dashboard.html"
    console.print(f"[bold green]🚀 Dashboard gestartet auf {url}[/]")
    console.print("[dim]Drücke Strg+C zum Beenden.[/]")
    try:
        if open_browser:
            webbrowser.open(url)
        server.serve_forever()
    except KeyboardInterrupt:
        console.print("\n[yellow]Dashboard beendet.[/]")
    finally:
        if hasattr(server, "server_close"):
            server.server_close()


def cmd_overnight(hours: float = 16.0, min_delay: float = 8.0, max_delay: float = 16.0, export_interval: float = 30.0):
    from scripts.overnight_runner import OvernightDiscoveryRunner
    runner = OvernightDiscoveryRunner(
        duration_hours=hours,
        min_query_delay=min_delay,
        max_query_delay=max_delay,
        export_interval_minutes=export_interval
    )
    runner.run()


def main():
    parser = argparse.ArgumentParser(description="Lead Generation & Partnership Intent Engine (§ 7 UWG)")
    subparsers = parser.add_subparsers(dest="command")

    # test-statement
    p_test = subparsers.add_parser("test", help="Testet ein Kooperations-Statement auf Score & UWG-Eignung")
    p_test.add_argument("statement", type=str, help="Wortlaut der Bio / Einladung")
    p_test.add_argument("--email", type=str, default="partner@trading.com", help="Erkannte E-Mail")

    # seed
    subparsers.add_parser("seed", help="Füllt die Datenbank mit Muster-Profilen für Testzwecke")

    # stats
    subparsers.add_parser("stats", help="Zeigt aktuelle Kennzahlen und Compliance-Statistiken")

    # export
    subparsers.add_parser("export", help="Exportiert alle Leads nach JSON und CSV")

    # queries
    subparsers.add_parser("queries", help="Listet generierte Suchabfragen für die Akquise auf")

    # optout
    p_opt = subparsers.add_parser("optout", help="Registriert einen Werbewiderspruch (Opt-out)")
    p_opt.add_argument("email", type=str, help="E-Mail-Adresse des Creators")

    # dashboard
    p_serve = subparsers.add_parser("dashboard", help="Startet das interaktive Web Dashboard")
    p_serve.add_argument("--port", type=int, default=8088)

    # master-stats
    subparsers.add_parser("master-stats", help="Zeigt relationale Master-Datenbank Kennzahlen über alle 22 Tabellen")

    # discover-youtube
    p_yt = subparsers.add_parser("discover-youtube", help="Startet YouTube Discovery über Keyword-Suche ohne API-Key")
    p_yt.add_argument("--query", type=str, required=True, help="Suchbegriff (z.B. 'Apex Trader Funding')")
    p_yt.add_argument("--max", type=int, default=5, help="Maximale Anzahl Kanäle")

    # discover-substack
    p_sub = subparsers.add_parser("discover-substack", help="Startet Substack Newsletter Discovery")
    p_sub.add_argument("--query", type=str, required=True, help="Suchbegriff (z.B. 'Futures Trading')")
    p_sub.add_argument("--limit", type=int, default=5, help="Anzahl Newsletter")

    # discover-reddit
    p_red = subparsers.add_parser("discover-reddit", help="Startet Reddit Community Discovery")
    p_red.add_argument("--query", type=str, required=True, help="Suchbegriff (z.B. 'Daytrading')")
    p_red.add_argument("--limit", type=int, default=5, help="Anzahl Subreddits")

    # discover-podcast
    p_pod = subparsers.add_parser("discover-podcast", help="Startet Apple Podcasts & RSS Host-Email Discovery")
    p_pod.add_argument("--query", type=str, required=True, help="Suchbegriff (z.B. 'Prop Trading')")
    p_pod.add_argument("--limit", type=int, default=5, help="Anzahl Podcasts")

    # discover-bluesky
    p_bsky = subparsers.add_parser("discover-bluesky", help="Startet Bluesky Discovery über offenes AT Protocol")
    p_bsky.add_argument("--query", type=str, required=True, help="Suchbegriff (z.B. 'Prop Trading')")
    p_bsky.add_argument("--limit", type=int, default=5, help="Anzahl Profile")

    # discover-github
    p_gh = subparsers.add_parser("discover-github", help="Startet GitHub Quant & Algo Trader Discovery")
    p_gh.add_argument("--query", type=str, default="algorithmic trading", help="Suchbegriff (z.B. 'backtesting trading')")
    p_gh.add_argument("--limit", type=int, default=5, help="Anzahl Repos")

    # discover-batch
    p_batch = subparsers.add_parser("discover-batch", help="Führt einen automatisierten Multi-Keyword Discovery Run aus")
    p_batch.add_argument("--category", type=str, default="PROP_TRADING", help="Kategorie aus Keyword-Taxonomie")
    p_batch.add_argument("--max-queries", type=int, default=3, help="Anzahl Suchbegriffe")
    p_batch.add_argument("--results-per-query", type=int, default=5, help="Ergebnisse je Suchbegriff")

    # discover-universal
    p_univ = subparsers.add_parser("discover-universal", help="Startet Multi-Plattform Discovery über alle Adapter")
    p_univ.add_argument("--query", type=str, required=True, help="Suchbegriff (z.B. 'Topstep Trader')")
    p_univ.add_argument("--limit", type=int, default=5, help="Anzahl Resultate je Plattform")

    # discover-brand-matrix
    p_bm = subparsers.add_parser("discover-brand-matrix", help="Startet Discovery Matrix über alle Prop-Firm Brands")
    p_bm.add_argument("--brands", type=int, default=5, help="Anzahl Prop-Firm Brands")
    p_bm.add_argument("--limit", type=int, default=5, help="Anzahl Resultate je Plattform & Brand")

    # export-master
    p_em = subparsers.add_parser("export-master", help="Exportiert Master Excel Workbook (5 Reiter) und Flat CSV")
    p_em.add_argument("--session-id", type=str, default=None, help="Optionale Discovery Session-ID für Telemetrie-Export")

    # funnel
    subparsers.add_parser("funnel", help="Zeigt den visuellen Discovery Conversion Funnel und die Plattform-Effizienz-Matrix")

    # overnight
    p_ov = subparsers.add_parser("overnight", help="Startet die mehrstündige autonome Discovery-Pipeline (z.B. 16h über Nacht)")
    p_ov.add_argument("--hours", type=float, default=16.0, help="Laufzeit in Stunden (Standard: 16.0)")
    p_ov.add_argument("--min-delay", type=float, default=8.0, help="Minimale Pause zwischen Abfragen in Sekunden")
    p_ov.add_argument("--max-delay", type=float, default=16.0, help="Maximale Pause zwischen Abfragen in Sekunden")
    p_ov.add_argument("--export-interval", type=float, default=30.0, help="Intervall für automatische Excel-Sicherungen in Minuten")

    args = parser.parse_args()

    if args.command == "test":
        cmd_test_statement(args.statement, args.email)
    elif args.command == "seed":
        cmd_seed_demo()
    elif args.command == "stats":
        cmd_stats()
    elif args.command == "master-stats":
        cmd_master_stats()
    elif args.command == "funnel":
        cmd_funnel()
    elif args.command == "discover-youtube":
        cmd_discover_youtube(args.query, args.max)
    elif args.command == "discover-substack":
        cmd_discover_substack(args.query, args.limit)
    elif args.command == "discover-reddit":
        cmd_discover_reddit(args.query, args.limit)
    elif args.command == "discover-podcast":
        cmd_discover_podcast(args.query, args.limit)
    elif args.command == "discover-bluesky":
        cmd_discover_bluesky(args.query, args.limit)
    elif args.command == "discover-github":
        cmd_discover_github(args.query, args.limit)
    elif args.command == "discover-batch":
        cmd_discover_batch(args.category, args.max_queries, args.results_per_query)
    elif args.command == "discover-universal":
        cmd_discover_universal(args.query, args.limit)
    elif args.command == "discover-brand-matrix":
        cmd_discover_brand_matrix(args.brands, args.limit)
    elif args.command == "export-master":
        cmd_export_master(session_id=args.session_id)
    elif args.command == "export":
        cmd_export()
    elif args.command == "queries":
        cmd_queries()
    elif args.command == "optout":
        cmd_optout(args.email)
    elif args.command == "dashboard":
        cmd_serve(args.port)
    elif args.command == "overnight":
        cmd_overnight(args.hours, args.min_delay, args.max_delay, args.export_interval)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
