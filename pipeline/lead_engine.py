"""
Lead Generation & Partnership Intent Engine.
Master orchestrator connecting discovery, scoring, legal gatekeeping, and persistence.
"""
from typing import List, Dict, Any, Optional
from core.models import Lead, Platform, LegalCategory, LegalReviewStatus
from core.intent_scorer import PartnershipIntentScorer
from core.legal_classifier import LegalClassifier
from core.email_extractor import extract_clean_emails
from scrapers.text_analyzer import TextAnalyzer
from database.storage import LeadRepository
from config.settings import default_settings


class LeadGenerationEngine:
    """
    Main engine to ingest profiles, calculate legal partnership intent scores,
    enforce UWG compliance gates, and store verified leads.
    """

    def __init__(self, repository: Optional[LeadRepository] = None, settings=None):
        self.settings = settings or default_settings
        self.repo = repository or LeadRepository()
        self.scorer = PartnershipIntentScorer(settings=self.settings)

    def process_raw_profile(
        self,
        creator_name: str,
        platform: Platform,
        raw_bio_text: str,
        source_url: str,
        channel_or_profile_url: str = "",
        explicit_email: Optional[str] = None,
        creator_niche: Optional[str] = "Trading",
        screenshot_path: Optional[str] = None
    ) -> Lead:
        """
        Processes a single raw profile through the complete legal evaluation pipeline.
        """
        # 1. Email Resolution
        detected_emails = extract_clean_emails(raw_bio_text)
        email = explicit_email if explicit_email else (detected_emails[0] if detected_emails else "")

        # 2. Extract Exact Statement & Proof Context
        stmt, proof = TextAnalyzer.extract_statement_and_proof(raw_bio_text)
        part_type = TextAnalyzer.determine_partnership_type(raw_bio_text)

        # 3. Calculate Partnership Intent Score
        scoring_res = self.scorer.evaluate(
            text=raw_bio_text,
            detected_email=email,
            source_is_recent=True,
            creator_niche=creator_niche
        )

        # 4. Construct Lead Object
        lead = Lead(
            creator_name=creator_name,
            platform=platform,
            channel_or_profile_url=channel_or_profile_url or source_url,
            business_email=email,
            partnership_statement=stmt,
            source_url=source_url,
            proof_snippet=proof,
            screenshot_path=screenshot_path,
            partnership_type=part_type,
            notes=scoring_res.legal_justification
        )

        # 5. Apply Legal Classification
        LegalClassifier.classify_and_apply(lead, scoring_res)

        # 6. Save to Database
        self.repo.save_lead(lead)
        return lead

    def batch_process(self, profiles: List[Dict[str, Any]]) -> List[Lead]:
        """
        Batch processes a list of raw creator profiles.
        """
        results = []
        for p in profiles:
            lead = self.process_raw_profile(
                creator_name=p["creator_name"],
                platform=p.get("platform", Platform.YOUTUBE),
                raw_bio_text=p["raw_bio_text"],
                source_url=p["source_url"],
                channel_or_profile_url=p.get("channel_or_profile_url", p["source_url"]),
                explicit_email=p.get("explicit_email"),
                creator_niche=p.get("niche", "Trading"),
                screenshot_path=p.get("screenshot_path")
            )
            results.append(lead)
        return results
