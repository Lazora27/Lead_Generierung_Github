# 🛡️ Lead Generation & Partnership Intent Engine

> **Rechtssichere, datengestützte Lead-Generierung für Creator- & Influencer-Kooperationen nach § 7 Abs. 2 Nr. 2 UWG.**

---

## 📌 Über das Projekt

Bei der B2B-Kaltakquise per E-Mail besteht im deutschen Wettbewerbsrecht (§ 7 Abs. 2 Nr. 2 UWG) ein erhebliches Abmahnrisiko, wenn keine wirksame Einwilligung vorliegt. Die bloße Veröffentlichung einer geschäftlichen E-Mail-Adresse im Impressum oder in Social-Media-Bios stellt nach ständiger BGH-Rechtsprechung **keine** Einwilligung dar.

Diese Software löst das Problem, indem sie gezielt nach **ausdrücklichen, öffentlich formulierten Kooperationseinladungen** (*Invitatio ad offerendum*) sucht, diese über einen wissenschaftlich-juristischen **100-Punkte Partnership Intent Score** bewertet und alle Nachweise revisionssicher protokolliert.

---

## 🚀 Kernfunktionen

1. **Partnership Intent Scorer (100 Punkte Modell):**
   - **Ausdrückliche Kooperationseinladung:** max. 25 Punkte
   - **Explizite E-Mail-Aufforderung:** max. 25 Punkte
   - **Interesse an Content-Partnerschaften:** max. 20 Punkte
   - **Interesse an Research & Daten:** max. 15 Punkte
   - **Passende Zielgruppe (Trading, Finance, B2B):** max. 10 Punkte
   - **Aktualität:** max. 5 Punkte

2. **Rechtliche 3-Tier-Klassifizierung:**
   - 🟢 **GRÜN (Score $\ge 65$):** Konkrete, passende Kooperationseinladung $\rightarrow$ Freigegeben.
   - 🟡 **GELB (Score $35 - 64$):** Allgemeine geschäftliche Einladung $\rightarrow$ Manuelle Einzelfallprüfung.
   - 🔴 **ROT (Score $< 35$):** Keine Einladung, *"Open for work"*, reines Impressum, oder Werbewiderspruch $\rightarrow$ Streng blockiert.

3. **Rechtssichere Nachweis-Dokumentation (§ 7 UWG Audit Trail):**
   - Speicherung des exakten Wortlauts (`partnership_statement`).
   - Umgebender Textauszug (`proof_snippet`) und Quell-URL (`source_url`).
   - Automatische Opt-Out-Verwaltung zur Vermeidung wiederholter Kontaktaufnahmen.

4. **Intelligente E-Mail-Filterung:**
   - Bereinigung von Falschpositiven (npm `@version`-Strings wie `handlebars@4.7.8`, Bilddateien, Dummy-E-Mails).
   - Bevorzugung dedizierter Kooperations-Adressen (`partnerships@`, `collab@`).

5. **Interaktives Web Dashboard:**
   - Integrierte HTML5/JavaScript Benutzeroberfläche zur Visualisierung, Filterung nach Rechtskategorien und Durchsicht der Prüfprotokolle.

---

## 📂 Projektstruktur

```
Lead_Generierung_Github/
│
├── config/
│   ├── settings.py           # Konfiguration, Gewichtungen, Schwellenwerte
│   └── keywords.py           # Phrasen-Katalog & Suchbegriffe
│
├── core/
│   ├── models.py             # Datenmodelle (Lead, LegalCategory, Breakdown)
│   ├── intent_scorer.py      # Berechnet den 100-Punkte Intent Score
│   ├── legal_classifier.py   # Juristisches Gatekeeping & Freigabeprüfung
│   └── email_extractor.py    # Robuste E-Mail-Extraktion & Validierung
│
├── database/
│   ├── schema.sql            # SQLite Schema für Revisionssicherheit
│   └── storage.py            # LeadRepository (CRUD, Opt-Out, Export)
│
├── pipeline/
│   ├── query_generator.py    # Kombiniert Phrasen & Nischen für Web-Discovery
│   └── lead_engine.py        # Master-Orchestrierung des Analyse-Workflows
│
├── scrapers/
│   ├── text_analyzer.py      # Extrahiert Zitat & Beweiskontext aus Profilen
│   ├── web_bio_scraper.py    # Scraping von Websites, Blogs und Landingpages
│   └── youtube_scraper.py    # Scraping von YouTube-Kanalbeschreibungen
│
├── ui/
│   └── dashboard.html        # Modernes Standalone-Web-Dashboard
│
├── tests/
│   ├── test_intent_scorer.py # 8 automatische Tests für alle Szenarien
│   └── test_classifier.py    # Tests für Gatekeeper & Opt-Out-Sperre
│
├── cli.py                    # Vollständige Kommandozeilen-Steuerung
├── main.py                   # Haupteinstiegspunkt
├── LEGAL_FRAMEWORK.md        # Juristische Abhandlung & UWG-Leitfaden
└── requirements.txt          # Python-Abhängigkeiten
```

---

## 🛠️ Installation & Schnellstart

### 1. Repository klonen & Abhängigkeiten installieren

```bash
git clone https://github.com/dein-user/Lead_Generierung_Github.git
cd Lead_Generierung_Github

# Virtuelle Umgebung erstellen (optional)
python -m venv .venv
.venv\Scripts\activate

pip install -r requirements.txt
```

### 2. Test-Suite ausführen

```bash
python -m unittest discover tests
```

### 3. Muster-Daten generieren

```bash
python cli.py seed
python cli.py export
python cli.py stats
```

---

## 💻 CLI Befehle

| Befehl | Beschreibung |
|---|---|
| `python cli.py test "<text>"` | Bewertet ein Statement sekundenschnell mit 100-Punkte Aufschlüsselung |
| `python cli.py seed` | Befüllt die Datenbank mit Muster-Profilen für Testzwecke |
| `python cli.py stats` | Zeigt aktuelle Compliance-Statistiken (Grün, Gelb, Rot, Ø Score) |
| `python cli.py export` | Exportiert alle Leads nach `data/leads.json` und `exports/leads_compliance_export.csv` |
| `python cli.py queries` | Gibt optimierte Google / YouTube Suchabfragen aus |
| `python cli.py optout <email>` | Setzt eine E-Mail auf die dauerhafte Blacklist |
| `python cli.py dashboard` | Startet den lokalen Webserver und öffnet das Dashboard im Browser |
| `python cli.py overnight --hours 16` | Startet den 16-stündigen autonomen Discovery-Run über Nacht mit Standby-Sperre |

---

## 🖥️ Live Dashboard Vorschau

Öffnen Sie das Dashboard einfach im Browser:
```bash
python cli.py dashboard
```
Browser öffnet sich unter: `http://127.0.0.1:8088/dashboard.html`

- 🔍 **Echtzeit-Suche:** Nach Namen, E-Mails oder Kooperations-Statements.
- 🚦 **Farb-Filter:** Filtern nach 🟢 Freigegeben, 🟡 Prüfung nötig, 🔴 Blockiert.
- 📋 **Audit-Modal:** Zeigt mit einem Klick das vollständige Beweiszitat, die Quell-URL und die juristische Begründung.

---

## ⚖️ Haftungsausschluss

Dieses Tool stellt ein technisches Filter- und Dokumentationssystem dar und ersetzt keine Rechtsberatung durch einen zugelassenen Rechtsanwalt. Vor großflächigen Kontaktaufnahmen wird empfohlen, dem eigenen Fachanwalt für Wettbewerbsrecht Musterprofile vorzulegen.
