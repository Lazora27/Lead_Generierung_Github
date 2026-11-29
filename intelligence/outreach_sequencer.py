"""UWG-compliant outreach draft generator & throttling planner.

Inspired by OpenOutreach / openleads: builds personalized, spam-safe drafts
for (a) DACH KMUs without a website and (b) Prop-Firm / Creator partnerships,
with rotating subject lines, throttling schedule, and mandatory opt-out notice.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


SUBJECT_VARIANTS_KMU = [
    "Kurze Frage zu Ihrem Online-Auftritt für {name}",
    "{name} in {city} – kleine Idee zur Kundengewinnung",
    "Rückfrage zu {name} ({category})",
]

SUBJECT_VARIANTS_CREATOR = [
    "Kooperation mit {name} – verifizierte Prop-Firm-Daten",
    "Kurze Partnerschaftsidee für Ihre {category}-Community",
    "Frage zu einer Zusammenarbeit mit {name}",
]

SPAM_TRIGGERS = ("100% kostenlos!!!", "garantiert reich", "jetzt sofort kaufen", "act now", "free money")


@dataclass
class OutreachDraft:
    recipient_name: str
    channel: str
    subject: str
    body: str
    spam_clean: bool
    has_opt_out: bool


def build_kmu_website_draft(name: str, category: str, city: str, variant_idx: int = 0) -> OutreachDraft:
    subj = SUBJECT_VARIANTS_KMU[variant_idx % len(SUBJECT_VARIANTS_KMU)].format(
        name=name, category=category, city=city
    )
    body = (
        f"Hallo Team von {name},\n\n"
        f"bei meiner Recherche nach lokalen {category}-Anbietern in {city} bin ich auf Ihr Profil gestoßen – "
        f"mir ist aufgefallen, dass aktuell noch keine eigene Website verlinkt ist.\n\n"
        f"Ich entwickle schlanke, mobile Webseiten speziell für Betriebe aus dem Bereich {category}, "
        f"damit neue Kunden Sie direkt finden und anfragen können. Wenn Sie möchten, zeige ich Ihnen "
        f"unverbindlich einen kurzen Entwurf für {name}.\n\n"
        f"Viele Grüße\nNikola Cekic\n\n"
        f"---\nFalls Sie keine weiteren Nachrichten wünschen, genügt eine kurze Antwort mit 'Abmelden'."
    )
    low = (subj + " " + body).lower()
    return OutreachDraft(
        recipient_name=name,
        channel="email",
        subject=subj,
        body=body,
        spam_clean=not any(t in low for t in SPAM_TRIGGERS),
        has_opt_out="abmelden" in low,
    )


def build_creator_partner_draft(name: str, category: str = "Trading", variant_idx: int = 0) -> OutreachDraft:
    subj = SUBJECT_VARIANTS_CREATOR[variant_idx % len(SUBJECT_VARIANTS_CREATOR)].format(
        name=name, category=category
    )
    body = (
        f"Hallo {name},\n\n"
        f"ich verfolge deine Inhalte im Bereich {category} und habe gesehen, dass du offen für passende "
        f"Kooperationen bist.\n\n"
        f"Wir pflegen einen transparenten, faktisch geprüften Prop-Firm-Vergleich (inkl. echten Trustpilot-Checks "
        f"und Regelwerks-Analysen gegen versteckte Fallen) und würden dir gerne eine faire Partnerschaft "
        f"vorstellen.\n\n"
        f"Hast du diese Woche kurz Zeit für ein paar Details per Mail?\n\n"
        f"Beste Grüße\nNikola Cekic | Lazora\n\n"
        f"---\nHinweis: Falls kein Interesse besteht, einfach kurz antworten – wir streichen dich sofort aus der Liste."
    )
    low = (subj + " " + body).lower()
    return OutreachDraft(
        recipient_name=name,
        channel="email",
        subject=subj,
        body=body,
        spam_clean=not any(t in low for t in SPAM_TRIGGERS),
        has_opt_out="streichen" in low or "abmelden" in low,
    )


def plan_daily_throttle(total_leads: int, max_per_day: int = 35) -> List[Dict[str, int]]:
    """Distribute leads across days so sender reputation stays healthy."""
    if total_leads <= 0 or max_per_day <= 0:
        return []
    days: List[Dict[str, int]] = []
    remaining = total_leads
    day = 1
    while remaining > 0:
        batch = min(max_per_day, remaining)
        days.append({"day": day, "count": batch})
        remaining -= batch
        day += 1
    return days
