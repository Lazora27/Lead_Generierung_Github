"""
Partnership Intent Scorer.
Evaluates bio texts, profile descriptions, and statements against § 7 UWG legal criteria
and computes the 100-point Partnership Intent Score.
"""
import re
from typing import List, Tuple, Dict, Any, Optional
from config.settings import default_settings
from config.keywords import PHRASE_SUITABILITY, NICHE_KEYWORDS
from .models import IntentScoreBreakdown, ScoringResult, LegalCategory, PartnershipType


class PartnershipIntentScorer:
    """
    Evaluates text descriptions and statements to calculate the Partnership Intent Score.
    """

    def __init__(self, settings=None):
        self.settings = settings or default_settings
        self.weights = self.settings.scoring_weights
        self.thresholds = self.settings.thresholds

    def evaluate(
        self,
        text: str,
        detected_email: Optional[str] = None,
        source_is_recent: bool = True,
        creator_niche: Optional[str] = None
    ) -> ScoringResult:
        """
        Calculates the score and categorizes the lead into Green, Yellow, or Red.
        """
        if not text:
            return ScoringResult(
                score=0,
                category=LegalCategory.RED,
                breakdown=IntentScoreBreakdown(),
                rejection_reasons=["Kein Profiltext oder Kooperations-Statement vorhanden."],
                legal_justification="Keinerlei Anhaltspunkte für eine Einwilligung oder Einladung nach § 7 Abs. 2 Nr. 2 UWG."
            )

        text_lower = text.lower().strip()
        matched_phrases = []
        rejection_reasons = []

        # 1. HARD BLOCK / NEGATIVE CHECKS
        # Check for explicit opt-outs or prohibitions
        if re.search(
            r'\b(no unsolicited|no promo|no marketing|keine werbung|keine angebote|'
            r'keine kooperationen|keine akquise|no collaborations?|no cold emails?|'
            r'not accepting pitches|no sponsors?|no sponsorship|no sales|do not email)\b',
            text_lower
        ):
            matched_phrases.append("Explicit refusal / No unsolicited offers")
            rejection_reasons.append("Ausdrücklicher Widerspruch gegen Werbe- oder Akquise-Mails im Profil vorhanden.")
            return ScoringResult(
                score=0,
                category=LegalCategory.RED,
                breakdown=IntentScoreBreakdown(invitation_to_collaborate=-100),
                matched_phrases=matched_phrases,
                rejection_reasons=rejection_reasons,
                legal_justification="STRENG BLOCKIERT: Der Creator verbietet unaufgeforderte Kontaktaufnahmen explizit (§ 7 Abs. 1 UWG)."
            )

        # Check for job search ("Open for work")
        is_job_seeker = bool(re.search(
            r'\b(open for work|looking for a job|seeking employment|hire me|open to work|'
            r'available for hire|job inquiries|seeking full[- ]time|looking for full[- ]time)\b',
            text_lower
        ))
        if is_job_seeker and not any(k in text_lower for k in ["partnership", "collaboration", "kooperation"]):
            matched_phrases.append("Open for work")
            rejection_reasons.append("Profil signalisiert Arbeitssuche (Open for work), keine geschäftliche Partnerschaftseinladung.")
            # Job-seeker profiles receive 0 across all partnership criteria so the audit breakdown stays accurate.
            return ScoringResult(
                score=0,
                category=LegalCategory.RED,
                breakdown=IntentScoreBreakdown(),
                matched_phrases=matched_phrases,
                rejection_reasons=rejection_reasons,
                legal_justification="ABGELEHNT: 'Open for work' bezieht sich auf Arbeitssuche. Eine B2B-Kooperationsanfrage wäre abmahnfähig."
            )

        # Check if text is ONLY an Impressum / Legal Imprint
        if "impressum" in text_lower and not any(k in text_lower for k in ["partner", "collab", "kooperat", "proposal", "inquir"]):
            matched_phrases.append("Impressum only")
            rejection_reasons.append("Nur Impressums-Pflichtangaben ohne Kooperationseinladung.")
            return ScoringResult(
                score=0,
                category=LegalCategory.RED,
                breakdown=IntentScoreBreakdown(),
                matched_phrases=matched_phrases,
                rejection_reasons=rejection_reasons,
                legal_justification="ABGELEHNT: Gesetzliche Impressumsangaben stellen nach ständiger BGH-Rechtsprechung keine Einwilligung dar."
            )

        # 2. SCORING CRITERIA EVALUATION

        # Criterion 1: Ausdrückliche Einladung zu Kooperationen (max 25)
        score_collab = 0
        if re.search(
            r'\b(brand partnerships?|partnership proposals?|research (and|&) data partnerships?|'
            r'content (and|&) research partners?|content partnerships?|accepting content submissions?|'
            r'partners? proposals?|content[- ]partnerschaften?|medienpartnerschaften?|gastbeiträge)\b',
            text_lower
        ):
            score_collab = 25
            matched_phrases.append("Spezifische Kooperations- / Content-Einladung")
        elif re.search(
            r'\b(open for collaborations?|looking for (content |research )?partners(hips)?|'
            r'open to partnerships?|seeking business partners?|collaboration inquiries?|'
            r'partnership inquiries?|offen für kooperationen|kooperationsanfragen|partneranfragen)\b',
            text_lower
        ):
            score_collab = 20
            matched_phrases.append("Allgemeine Partnerschafts-/Kollaborationseinladung")
        elif re.search(
            r'\b(business inquiries welcome|open for business|open for sponsorships?|'
            r'proposals welcome|geschäftliche anfragen)\b',
            text_lower
        ):
            score_collab = 10
            matched_phrases.append("Allgemeine geschäftliche Offenheit")
        elif re.search(r'\b(contact me|get in touch|reach out|kontakt)\b', text_lower):
            score_collab = 5
            matched_phrases.append("Allgemeiner Kontaktaufruf")

        # Criterion 2: Ausdrückliche Einladung per E-Mail (max 25)
        score_email = 0
        if re.search(
            r'\b(email me your|send (your )?proposals? to|email for partnerships?|'
            r'business inquiries to|inquiries please email|send .*?to my (business )?email|'
            r'partnerships?.*?(?:contact|reach out|email)|for all (?:brand )?partnerships|'
            r'kooperationsanfragen (?:bitte )?an|geschäftliche anfragen (?:bitte )?an|anfragen bitte an)\b',
            text_lower
        ):
            score_email = 25
            matched_phrases.append("Explizite Aufforderung zur E-Mail-Zusendung")
        elif re.search(
            r'\b(for inquiries|contact at|business email|collab@|partnerships?@|sponsor@|kooperation@|anfragen@)\b',
            text_lower
        ) or detected_email:
            score_email = 15
            matched_phrases.append("Geschäftliche E-Mail-Adresse im Profil angegeben")
        else:
            score_email = 0

        # Criterion 3: Interesse an Content-Partnerschaften (max 20)
        score_content = 0
        if re.search(
            r'\b(content (and|&) research|content partnerships?|content partners?|'
            r'content submissions?|useful trading resources|guest contributions?|'
            r'editorial submissions?|submit your content|content[- ]kooperation|gastbeitrag|gastartikel)\b',
            text_lower
        ):
            score_content = 20
            matched_phrases.append("Klares Interesse an Content- & Community-Partnerschaften")
        elif re.search(r'\b(content|media|youtube collab|guest post|podcast guest|podcast[- ]gast)\b', text_lower):
            score_content = 10
            matched_phrases.append("Allgemeine Content-/Media-Relevanz")

        # Criterion 4: Interesse an Research und Daten (max 15)
        score_data = 0
        if re.search(
            r'\b(content (and|&) research|research (and|&) data|research partners?|'
            r'data partnerships?|submit your research|market research|data analysis|'
            r'trading resources|marktanalyse|datenanalyse|trading[- ]ressourcen)\b',
            text_lower
        ):
            score_data = 15
            matched_phrases.append("Interesse an Research-, Analyse- & Datenpartnerschaften")
        elif re.search(r'\b(research|statistics|data|prop firm stats|market data|backtesting|quant)\b', text_lower):
            score_data = 8
            matched_phrases.append("Allgemeiner Daten-/Research-Bezug")

        # Criterion 5: Passende thematische Zielgruppe (max 10)
        score_niche = 0
        niche_matches = []
        for category, terms in NICHE_KEYWORDS.items():
            for t in terms:
                if t.lower() in text_lower:
                    niche_matches.append(t)
        if niche_matches or (creator_niche and creator_niche.lower() in ["trading", "prop trading", "finance", "crypto"]):
            score_niche = 10
            matched_phrases.append(f"Passende Nische: {', '.join(set(niche_matches[:3])) if niche_matches else creator_niche}")
        elif re.search(r'\b(stocks?|investing|finance|crypto|forex|trader|trading)\b', text_lower):
            score_niche = 8
            matched_phrases.append("Finanz-/Trading-Bezug im Kontext erkannt")

        # Criterion 6: Aktualität der Kooperationseinladung (max 5)
        score_recency = 5 if source_is_recent else 2

        # BUILD BREAKDOWN
        breakdown = IntentScoreBreakdown(
            invitation_to_collaborate=min(score_collab, self.weights.explicit_partnership_invitation),
            invitation_via_email=min(score_email, self.weights.explicit_email_invitation),
            content_partnership_interest=min(score_content, self.weights.content_partnership_interest),
            research_and_data_interest=min(score_data, self.weights.research_and_data_interest),
            niche_relevance=min(score_niche, self.weights.niche_relevance),
            recency_bonus=min(score_recency, self.weights.recency_bonus)
        )
        total_score = breakdown.total

        # Collect non-blocking quality/relevance warnings without altering total_score or OBJ-2 thresholds.
        quality_warnings: List[str] = []
        if score_niche == 0:
            quality_warnings.append("Kein eindeutiger Finanz-/Trading-Nischenbezug erkannt.")
        if score_email < 15:
            quality_warnings.append("Keine geschäftliche E-Mail-Adresse oder explizite E-Mail-Aufforderung erkannt.")
        if score_collab < 20:
            quality_warnings.append("Nur allgemeine oder schwache Kooperationseinladung erkannt.")

        # 3. CATEGORIZATION & LEGAL JUSTIFICATION (strictly threshold-based on total_score per OBJ-2)
        category = LegalCategory.RED
        outreach_angle = None

        if total_score >= self.thresholds.green_min_score:
            category = LegalCategory.GREEN
            niche_note = " (Hinweis: Kein eindeutiger Finanz-/Trading-Nischenbezug.)" if score_niche == 0 else ""
            legal_justification = (
                f"🟢 FREIGEGEBEN (Score: {total_score}/100): Der Creator lädt öffentlich und konkret zur Zusendung von "
                f"Kooperationsangeboten per E-Mail ein. Eine Kontaktaufnahme mit maßgeschneiderten Daten/Content "
                f"ist gem. § 7 Abs. 2 Nr. 2 UWG als mutmaßlich erwünscht begründbar.{niche_note}"
            )
            outreach_angle = "Direkte Beantwortung der Einladung mit konkreten, kostenfreien Content-/Research-Daten."
        elif total_score >= self.thresholds.yellow_min_score:
            category = LegalCategory.YELLOW
            if score_niche == 0:
                legal_justification = (
                    f"🟡 MANUELLE PRÜFUNG (Score: {total_score}/100): Kooperations-Intent erkannt, "
                    f"jedoch kein eindeutiger Finanz-/Trading-Nischenbezug. Vor Kontaktaufnahme thematischen Fit prüfen."
                )
            else:
                legal_justification = (
                    f"🟡 MANUELLE PRÜFUNG (Score: {total_score}/100): Allgemeine geschäftliche Einladung vorhanden, "
                    f"jedoch nicht spezifisch für Content/Daten formuliert. Vor E-Mail-Versand muss das Angebot "
                    f"genau auf die Profilausrichtung abgestimmt werden."
                )
            outreach_angle = "Sehr vorsichtige, individuelle Anfrage mit direktem Bezug auf sein Video/Format."
        else:
            category = LegalCategory.RED
            legal_justification = (
                f"🔴 BLOCKIERT (Score: {total_score}/100): Keine ausreichende Einladung oder nur bloße E-Mail-Angabe "
                f"ohne Kooperationskontext. Eine Werbe-E-Mail birgt ein hohes UWG-Abmahnrisiko."
            )
            rejection_reasons.append("Zu geringer Partnership Intent Score oder unzureichende Einladungsgrundlage.")

        return ScoringResult(
            score=total_score,
            category=category,
            breakdown=breakdown,
            matched_phrases=matched_phrases,
            rejection_reasons=rejection_reasons,
            quality_warnings=quality_warnings,
            recommended_outreach_angle=outreach_angle,
            legal_justification=legal_justification
        )

    def score_text(
        self,
        text: str,
        detected_email: Optional[str] = None,
        source_is_recent: bool = True,
        creator_niche: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Convenience dictionary wrapper around evaluate() for platform adapters.
        """
        res = self.evaluate(
            text=text,
            detected_email=detected_email,
            source_is_recent=source_is_recent,
            creator_niche=creator_niche
        )
        return {
            "intent_score": res.score,
            "legal_category": res.category.value,
            "offer_scope_match": "DIRECT_MATCH" if res.score >= 65 else ("POSSIBLE_MATCH" if res.score >= 35 else "UNLIKELY"),
            "breakdown": res.breakdown.model_dump() if hasattr(res.breakdown, "model_dump") else res.breakdown.dict(),
            "justification": res.legal_justification,
            "matched_phrases": res.matched_phrases,
            "quality_warnings": res.quality_warnings,
        }
