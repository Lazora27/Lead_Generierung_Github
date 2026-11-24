"""
Unit tests verifying Partnership Intent Score calculation and legal categorization.
Uses standard library unittest so it runs everywhere without extra dependencies.
"""
import unittest
from core.intent_scorer import PartnershipIntentScorer
from core.models import LegalCategory
from core.email_extractor import extract_clean_emails, is_valid_business_email


class TestIntentScorer(unittest.TestCase):

    def setUp(self):
        self.scorer = PartnershipIntentScorer()

    def test_example_a_high_intent(self):
        """
        Beispiel A: Ein Trading-YouTuber schreibt:
        'I'm looking for content and research partners. Please send your proposals to my business email.'
        Erwartung: Kategorie GRÜN (Score >= 65), klare Einladung zu Content & Research.
        """
        text = "I'm looking for content and research partners. Please send your proposals to my business email."
        res = self.scorer.evaluate(text=text, detected_email="partner@tradingyt.com", creator_niche="Trading")

        self.assertEqual(res.category, LegalCategory.GREEN)
        self.assertGreaterEqual(res.score, 65)
        self.assertGreaterEqual(res.breakdown.invitation_to_collaborate, 20)
        self.assertGreaterEqual(res.breakdown.invitation_via_email, 20)
        self.assertGreaterEqual(res.breakdown.content_partnership_interest, 10)
        self.assertGreaterEqual(res.breakdown.research_and_data_interest, 10)

    def test_example_b_unclear_intent(self):
        """
        Beispiel B: Ein Instagram-Influencer schreibt:
        'Open for business.'
        Erwartung: Kategorie GELB (Score < 65, >= 35), auslegungsbedürftig.
        """
        text = "Crypto & Lifestyle influencer. Open for business."
        res = self.scorer.evaluate(text=text, detected_email="business@crypto.com", creator_niche="Crypto")

        self.assertEqual(res.category, LegalCategory.YELLOW)
        self.assertGreaterEqual(res.score, 30)
        self.assertLess(res.score, 65)

    def test_open_for_work_blocked(self):
        """
        'Open for work' bezieht sich auf Arbeitssuche.
        Erwartung: Kategorie ROT (Blockiert für B2B Akquise).
        """
        text = "Python developer and trader. Open for work. Looking for new opportunities."
        res = self.scorer.evaluate(text=text, detected_email="dev@mail.com", creator_niche="Trading")

        self.assertEqual(res.category, LegalCategory.RED)
        self.assertIn("Open for work", res.matched_phrases)
        self.assertTrue(any("Arbeitssuche" in r for r in res.rejection_reasons))

    def test_no_unsolicited_offers_hard_block(self):
        """
        'NO UNSOLICITED OFFERS'
        Erwartung: Score = 0, Kategorie ROT, sofortiger Block.
        """
        text = "YouTube Trading Channel. Business inquiries: mail@trader.com. NO UNSOLICITED OFFERS. NO MARKETING."
        res = self.scorer.evaluate(text=text, detected_email="mail@trader.com", creator_niche="Trading")

        self.assertEqual(res.category, LegalCategory.RED)
        self.assertEqual(res.score, 0)
        self.assertIn("STRENG BLOCKIERT", res.legal_justification)

    def test_impressum_only_blocked(self):
        """
        Reines Impressum reicht für Werbeeinwilligung nicht aus.
        Erwartung: Kategorie ROT.
        """
        text = "Impressum: Max Mustermann, Trading GmbH, Musterstr. 1, 10115 Berlin. E-Mail: info@muster.de"
        res = self.scorer.evaluate(text=text, detected_email="info@muster.de", creator_niche="Trading")

        self.assertEqual(res.category, LegalCategory.RED)

    def test_email_cleaning_and_verification(self):
        """
        Verifiziert, dass npm Versionen und Dummy-Mails gefiltert werden.
        """
        raw_text = """
        Contact us at partnerships@trader.com or support@company.org.
        Ignore handlebars@4.7.8 and aos@2.3.1.
        Do not use john.doe@example.com or test@test.com.
        """
        emails = extract_clean_emails(raw_text)

        self.assertIn("partnerships@trader.com", emails)
        self.assertIn("support@company.org", emails)
        self.assertNotIn("handlebars@4.7.8", emails)
        self.assertNotIn("aos@2.3.1", emails)
        self.assertNotIn("john.doe@example.com", emails)
        self.assertNotIn("test@test.com", emails)


if __name__ == "__main__":
    unittest.main()
