"""
Unit tests for LegalClassifier and Opt-Out enforcement.
"""
import unittest
import tempfile
from pathlib import Path
from core.models import Lead, Platform, LegalCategory, LegalReviewStatus
from core.legal_classifier import LegalClassifier
from database.storage import LeadRepository


class TestClassifier(unittest.TestCase):

    def test_legal_classifier_can_contact(self):
        # Green and approved
        lead_green = Lead(
            creator_name="Valid Creator",
            platform=Platform.YOUTUBE,
            business_email="collab@creator.com",
            partnership_statement="Send partnership proposals",
            source_url="https://youtube.com",
            legal_category=LegalCategory.GREEN,
            legal_review_status=LegalReviewStatus.APPROVED,
            opt_out_status=False
        )
        can_c, reason = LegalClassifier.can_contact(lead_green)
        self.assertTrue(can_c)

        # Red
        lead_red = Lead(
            creator_name="Blocked Creator",
            platform=Platform.YOUTUBE,
            business_email="contact@blocked.com",
            partnership_statement="Open for work",
            source_url="https://youtube.com",
            legal_category=LegalCategory.RED,
            legal_review_status=LegalReviewStatus.REJECTED,
            opt_out_status=False
        )
        can_c, reason = LegalClassifier.can_contact(lead_red)
        self.assertFalse(can_c)
        self.assertIn("ROT", reason)

        # Opt-Out active
        lead_opt = Lead(
            creator_name="Opted Out Creator",
            platform=Platform.YOUTUBE,
            business_email="optout@creator.com",
            partnership_statement="Send partnership proposals",
            source_url="https://youtube.com",
            legal_category=LegalCategory.GREEN,
            legal_review_status=LegalReviewStatus.APPROVED,
            opt_out_status=True
        )
        can_c, reason = LegalClassifier.can_contact(lead_opt)
        self.assertFalse(can_c)
        self.assertIn("Opt-Out", reason)

    def test_repository_opt_out_enforcement(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test.db"
            repo = LeadRepository(db_path=db_path)

            lead = Lead(
                creator_name="Test Creator",
                platform=Platform.YOUTUBE,
                business_email="test@lead.com",
                partnership_statement="Looking for partnerships",
                source_url="https://youtube.com",
                legal_category=LegalCategory.GREEN,
                legal_review_status=LegalReviewStatus.APPROVED
            )
            lead_id = repo.save_lead(lead)
            self.assertIsNotNone(lead_id)

            # Register Opt-Out
            repo.register_opt_out("test@lead.com", reason="User requested no emails")

            # Reload lead
            loaded = repo.get_lead_by_id(lead_id)
            self.assertTrue(loaded.opt_out_status)
            self.assertEqual(loaded.legal_category, LegalCategory.RED)
            self.assertEqual(loaded.legal_review_status, LegalReviewStatus.REJECTED)


if __name__ == "__main__":
    unittest.main()
