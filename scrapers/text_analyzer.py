"""
Text Analyzer.
Extracts the exact invitation statement, proof context, and determines partnership type.
"""
import re
from typing import Tuple, Optional
from bs4 import BeautifulSoup
from core.models import PartnershipType
from core.email_extractor import extract_emails, clean_email, extract_clean_emails


class TextAnalyzer:
    """
    Parses unstructured bio/page text to extract explicit partnership statements
    and document proof snippets for legal compliance (§ 7 UWG).
    """

    STATEMENT_PATTERNS = [
        r'([^\n.]*?(?:brand partnerships?|partnership proposals?|research (?:and|&) data partnerships?|content (?:and|&) research partners(?:hips)?|content partnerships?|accepting content submissions?)[^\n.]*(?:\.|\n|$))',
        r'([^\n.]*?(?:open for collaborations?|looking for (?:content |research )?partners(?:hips)?|open to partnerships?|seeking business partners?|offen für kooperationen|kooperationsanfragen|content[- ]partnerschaften?)[^\n.]*(?:\.|\n|$))',
        r'([^\n.]*?(?:collaboration inquiries?|partnership inquiries?|business proposals welcome|open for business)[^\n.]*(?:\.|\n|$))',
        r'([^\n.]*?(?:for collaboration inquiries, please email me|send me useful trading resources)[^\n.]*(?:\.|\n|$))',
        r'([^\n.]*?(?:business inquiries welcome|open for sponsorships?|open for work)[^\n.]*(?:\.|\n|$))',
        r'([^\n.]*?(?:business email|contact me|impressum)[^\n.]*(?:\.|\n|$))',
    ]

    @classmethod
    def extract_statement_and_proof(cls, text: str) -> Tuple[str, str]:
        """
        Extracts the exact sentence/clause containing the partnership invitation
        and a surrounding proof snippet (up to 300 characters).
        """
        if not text:
            return "Kein Statement gefunden", ""

        for pattern in cls.STATEMENT_PATTERNS:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                raw_statement = match.group(1).strip()
                # Clean whitespace
                statement = re.sub(r'\s+', ' ', raw_statement)
                
                # Context snippet around match
                start = max(0, match.start() - 60)
                end = min(len(text), match.end() + 60)
                proof_snippet = re.sub(r'\s+', ' ', text[start:end]).strip()
                if start > 0:
                    proof_snippet = "..." + proof_snippet
                if end < len(text):
                    proof_snippet = proof_snippet + "..."
                    
                return statement, proof_snippet

        # Fallback: First sentence or up to 100 chars
        clean_text = re.sub(r'\s+', ' ', text.strip())
        fallback_stmt = clean_text.split(".")[0].strip()[:120]
        return fallback_stmt or "Allgemeiner Profiltext", clean_text[:250]

    @classmethod
    def extract_normalized_statement_and_proof(
        cls,
        text: Optional[str],
        *,
        strip_html: bool = False,
        max_statement_len: int = 250,
        max_proof_len: int = 300,
    ) -> Tuple[str, str]:
        """
        Shared normalized parser for partnership_statement and proof_snippet across discovery adapters.
        Optionally strips HTML, normalizes whitespace, and enforces consistent length bounds.
        """
        if not text or not isinstance(text, str):
            return "Kein Statement gefunden", ""

        cleaned = text
        if strip_html:
            cleaned = BeautifulSoup(cleaned, "html.parser").get_text(separator=" ", strip=True)
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()
        if not cleaned:
            return "Kein Statement gefunden", ""

        statement, proof_snippet = cls.extract_statement_and_proof(cleaned)
        norm_statement = re.sub(r'\s+', ' ', statement).strip()[:max_statement_len]
        norm_proof = re.sub(r'\s+', ' ', proof_snippet).strip()[:max_proof_len]
        return norm_statement or "Kein Statement gefunden", norm_proof

    @classmethod
    def determine_partnership_type(cls, text: str) -> PartnershipType:
        """
        Infers the requested partnership type based on keywords.
        """
        t = text.lower()
        if any(k in t for k in ["research", "data partnership", "market data", "trading resources"]):
            return PartnershipType.RESEARCH_DATA
        elif any(k in t for k in ["content partnership", "content submission", "guest post", "article", "media partnership"]):
            return PartnershipType.CONTENT
        elif any(k in t for k in ["sponsor", "sponsorship", "paid promo", "commercial"]):
            return PartnershipType.SPONSORSHIP
        elif any(k in t for k in ["community", "resource submission"]):
            return PartnershipType.COMMUNITY_RESOURCE
        elif any(k in t for k in ["collab", "partner", "business"]):
            return PartnershipType.GENERAL_COLLAB
        else:
            return PartnershipType.UNKNOWN
