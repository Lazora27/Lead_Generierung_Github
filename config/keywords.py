"""
Keyword catalog and Phrase Suitability Mapping according to the Partnership Intent Engine specification.
"""
from typing import Dict, List, Any


# 1. Official Search Keywords from specification for automated search & discovery
SEARCH_KEYWORDS: List[str] = [
    "Open for collaborations",
    "Open to partnerships",
    "Looking for partnerships",
    "Seeking business partners",
    "Business proposals welcome",
    "Collaboration inquiries",
    "Partnership inquiries",
    "Content partnerships",
    "Research partnerships",
    "Data partnerships",
    "Media partnerships",
    "Editorial submissions",
    "Guest contributions",
    "Community partnerships",
    "Resource submissions",
    "Submit your research",
    "Submit your content",
    "Send me your proposals",
]


# 2. Target Niches to combine with search keywords (especially Trading, Prop Trading, Finance, B2B)
NICHE_KEYWORDS: Dict[str, List[str]] = {
    "trading": [
        "Trading", "Prop Trading", "Prop Firm", "FTMO", "Topstep", "Apex Trader",
        "Funded", "Fremdkapital", "Forex", "Day Trading", "Futures", "Orderflow",
        "Order Flow", "Stock Trading", "Crypto", "Financial Markets",
        "Technical Analysis", "Algorithmic Trading", "Backtesting", "Quant",
        "MQL5", "PineScript"
    ],
    "finance": [
        "Personal Finance", "Fintech", "Investing", "Passive Income", "Financial Education",
        "Börse", "Aktien", "Finanzen"
    ],
    "business_b2b": [
        "B2B", "SaaS", "Creator Economy", "Marketing", "Business Podcasts"
    ]
}


# 3. Legal Suitability Classification of typical Bio/Description phrases
# Colors: 🟢 Green (sehr gut), 🟡 Yellow (auslegungsbedürftig / vielversprechend), 🔴 Red (blockiert)
PHRASE_SUITABILITY: Dict[str, Dict[str, Any]] = {
    # 🟢 SEHR GUT (Konkrete, passende Kooperationseinladung)
    "please email me your content partnership proposals": {
        "tier": "GREEN",
        "verdict": "Sehr gut",
        "score_intent": 25,
        "score_email": 25,
        "score_content": 20,
        "score_data": 0,
        "explanation": "Explizite Aufforderung zur Zusendung von Content-Kooperationsvorschlägen per E-Mail. Rechtlich hervorragend begründbar."
    },
    "looking for research and data partnerships": {
        "tier": "GREEN",
        "verdict": "Sehr gut",
        "score_intent": 25,
        "score_email": 15,
        "score_content": 10,
        "score_data": 15,
        "explanation": "Gezielte Einladung zu Daten- und Research-Partnerschaften. Perfekt für Daten- und Informationsangebote."
    },
    "send me useful trading resources for my community": {
        "tier": "GREEN",
        "verdict": "Sehr gut",
        "score_intent": 25,
        "score_email": 20,
        "score_content": 20,
        "score_data": 15,
        "explanation": "Ausdrückliche Einladung zur Zusendung von Fachressourcen/Inhalten für das Publikum."
    },
    "accepting content submissions": {
        "tier": "GREEN",
        "verdict": "Sehr gut",
        "score_intent": 20,
        "score_email": 15,
        "score_content": 20,
        "score_data": 10,
        "explanation": "Offene Annahme von Content-Einreichungen und Gastbeiträgen."
    },

    # 🟡 VIELVERSPRECHEND / AUSLEGUNGSBEDÜRFTIG
    "looking for partnerships": {
        "tier": "YELLOW",
        "verdict": "Vielversprechend",
        "score_intent": 20,
        "score_email": 10,
        "score_content": 10,
        "score_data": 5,
        "explanation": "Partnerschaftsabsicht signalisiert, konkrete Art der Zusammenarbeit jedoch offen."
    },
    "open for collaborations": {
        "tier": "YELLOW",
        "verdict": "Vielversprechend",
        "score_intent": 20,
        "score_email": 10,
        "score_content": 10,
        "score_data": 5,
        "explanation": "Offen für Kollaborationen. Rechtlich vielversprechend, sollte inhaltlich passend adressiert werden."
    },
    "for collaboration inquiries, please email me": {
        "tier": "YELLOW",
        "verdict": "Vielversprechend",
        "score_intent": 20,
        "score_email": 25,
        "score_content": 10,
        "score_data": 5,
        "explanation": "Aufforderung zur E-Mail bei Kollaborationsanfragen."
    },
    "open for business": {
        "tier": "YELLOW",
        "verdict": "Zu allgemein",
        "score_intent": 10,
        "score_email": 5,
        "score_content": 5,
        "score_data": 0,
        "explanation": "Zu vage. Bezieht sich oft auf generelle Kundengeschäfte oder Dienstleistungen, keine spezifische Partnerschaftseinladung."
    },
    "business inquiries welcome": {
        "tier": "YELLOW",
        "verdict": "Auslegungsbedürftig",
        "score_intent": 15,
        "score_email": 15,
        "score_content": 5,
        "score_data": 0,
        "explanation": "Geschäftliche Anfragen erwünscht. Kann aber rein kaufmännische Anfragen meinen."
    },
    "open for sponsorships": {
        "tier": "YELLOW",
        "verdict": "Abhängig vom Angebot",
        "score_intent": 15,
        "score_email": 10,
        "score_content": 10,
        "score_data": 0,
        "explanation": "Meint in der Regel bezahlte Sponsorings. Kostenlose Datenaustausch-Angebote passen eventuell nicht zur Einladung."
    },

    # 🔴 BLOCKIERT / NICHT AUSREICHEND (Keine Kaltakquise)
    "open for work": {
        "tier": "RED",
        "verdict": "Bezieht sich häufig auf Arbeitssuche",
        "score_intent": 0,
        "score_email": 0,
        "score_content": 0,
        "score_data": 0,
        "explanation": "SIGNALISIERT ARBEITSSUCHE/FREELANCER. Keine rechtliche Grundlage für B2B-Kooperationswerbung!"
    },
    "business email": {
        "tier": "RED",
        "verdict": "Keine ausreichende Einwilligung allein",
        "score_intent": 5,
        "score_email": 10,
        "score_content": 0,
        "score_data": 0,
        "explanation": "Die bloße Nennung einer geschäftlichen E-Mail-Adresse stellt nach § 7 Abs. 2 Nr. 2 UWG keine Einwilligung dar."
    },
    "contact me": {
        "tier": "RED",
        "verdict": "Keine ausreichende Einwilligung allein",
        "score_intent": 5,
        "score_email": 5,
        "score_content": 0,
        "score_data": 0,
        "explanation": "Allgemeine Kontaktfloskel ohne Kooperationsbezug."
    },
    "impressum": {
        "tier": "RED",
        "verdict": "Keine ausreichende Einwilligung allein",
        "score_intent": 0,
        "score_email": 0,
        "score_content": 0,
        "score_data": 0,
        "explanation": "Gesetzliche Pflichtangabe gem. § 5 DDG. Absolut keine werberechtliche Einwilligung."
    },
    "no unsolicited offers": {
        "tier": "RED",
        "verdict": "Nicht kontaktieren",
        "score_intent": -100,
        "score_email": -100,
        "score_content": -100,
        "score_data": -100,
        "explanation": "Ausdrückliches Werbeverbot (Widerspruch). Kontaktaufnahme stellt schwere UWG-Verletzung dar!"
    },
    "no marketing": {
        "tier": "RED",
        "verdict": "Nicht kontaktieren",
        "score_intent": -100,
        "score_email": -100,
        "score_content": -100,
        "score_data": -100,
        "explanation": "Ausdrückliches Verbot von Werbe-/Marketing-Mails."
    }
}


KEYWORD_REGISTRY = {
    "search_keywords": SEARCH_KEYWORDS,
    "niches": NICHE_KEYWORDS,
    "phrase_suitability": PHRASE_SUITABILITY,
}
