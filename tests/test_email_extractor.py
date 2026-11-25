"""
Tests for core/email_extractor.py (T7: bugfixes, dummy blocklist, TLD plausibility, cooperation priority).
"""
import unittest
from core.email_extractor import (
    clean_email,
    extract_clean_emails,
    extract_emails,
    is_valid_business_email,
)


class TestEmailExtractor(unittest.TestCase):
    def test_valid_business_emails_and_aliases(self):
        self.assertTrue(is_valid_business_email("partnerships@trader.com"))
        self.assertTrue(is_valid_business_email("support@company.org"))
        self.assertTrue(is_valid_business_email("host@anchor.fm"))
        self.assertTrue(is_valid_business_email("info@50pips.com"))
        self.assertTrue(is_valid_business_email("collab@4xcube.com"))
        self.assertTrue(is_valid_business_email("partnerships@3m.com"))
        self.assertTrue(is_valid_business_email("collab@2024.creator.com"))
        self.assertTrue(is_valid_business_email("info@123.com"))
        self.assertEqual(clean_email("  Partnerships@Trader.COM. "), "partnerships@trader.com")
        self.assertIs(extract_emails, extract_clean_emails)

    def test_rejects_version_patterns(self):
        for fake in [
            "handlebars@4.7.8",
            "aos@2.3.1",
            "pkg@2.rc",
            "pkg@1.beta",
            "pkg@^1.2.3",
            "pkg@^1.0.0.dev",
            "pkg@~1.2.3.io",
            "react@18.2.0.dev",
            "pkg@2.0.dev",
        ]:
            with self.subTest(fake=fake):
                self.assertFalse(is_valid_business_email(fake))

        text = (
            "Deps: handlebars@4.7.8 aos@2.3.1 pkg@2.rc pkg@^1.0.0.dev "
            "foo@^1.2.3, (bar@2.3.1) pkg@~1.2.3.io react@18.2.0.dev. Reach us at collab@creator.io."
        )
        self.assertEqual(extract_clean_emails(text), ["collab@creator.io"])

    def test_rejects_package_scopes(self):
        for scoped in [
            "@scope/pkg",
            "@babel/core@7.20.0",
            "@org/ui@latest.io",
        ]:
            with self.subTest(scoped=scoped):
                self.assertFalse(is_valid_business_email(scoped))

        text = (
            "Install @scope/pkg@1.2.3.dev and @org/design@latest.io or @babel/core@next.dev. "
            "Contact partnerships@creator.com."
        )
        self.assertEqual(extract_clean_emails(text), ["partnerships@creator.com"])

    def test_rejects_image_and_asset_extensions(self):
        for asset in [
            "logo@2x.png",
            "hero@retina.jpg",
            "photo@mobile.jpeg",
            "anim@loop.gif",
            "icon@dark.svg",
            "banner@hd.webp",
        ]:
            with self.subTest(asset=asset):
                self.assertFalse(is_valid_business_email(asset))

        text = "Assets: logo@2x.png banner@hd.webp icon@dark.svg. Email: sponsor@creator.com"
        self.assertEqual(extract_clean_emails(text), ["sponsor@creator.com"])

    def test_dummy_blocklist(self):
        for dummy in [
            "john.doe@example.com",
            "jane.doe@example.org",
            "foo@example.net",
            "test@test.com",
            "admin@localhost",
            "user@domain.com",
            "info@yourname.com",
            "contact@sample.com",
            "noreply@creator.com",
            "no-reply@creator.com",
        ]:
            with self.subTest(dummy=dummy):
                self.assertFalse(is_valid_business_email(dummy))

    def test_tld_plausibility(self):
        for invalid in [
            "foo@bar.123",
            "foo@bar.2x",
            "foo@bar.v1",
            "foo@bar.c",
            "foo@bar.local",
            "foo@bar.localhost",
            "foo@bar.internal",
            "foo@bar.invalid",
            "foo@bar.txt",
            "foo@bar.html",
            "foo@bar.zip",
            "foo@bar.rc",
            "foo@bar.beta",
            "foo@bar..com",
            "foo@-bar.com",
        ]:
            with self.subTest(invalid=invalid):
                self.assertFalse(is_valid_business_email(invalid))

        self.assertTrue(is_valid_business_email("partner@my-studio.co.uk"))
        self.assertTrue(is_valid_business_email("collab@xn--bcher-kva.de"))

    def test_cooperation_priority_over_generic_business_contact_info(self):
        cases = [
            (
                "Info: info@creator.com | Business: business@creator.com | Partnerships: partnerships@creator.com",
                "partnerships@creator.com",
            ),
            (
                "Contact: contact@creator.com | Partnership: partnership@creator.com",
                "partnership@creator.com",
            ),
            (
                "General: info@creator.com | Collabs: collab@creator.com | Business: business@creator.com",
                "collab@creator.com",
            ),
            (
                "Contact: contact@creator.com | Collaboration: collaboration@creator.com",
                "collaboration@creator.com",
            ),
            (
                "Info: info@creator.com | Sponsor: sponsor@creator.com",
                "sponsor@creator.com",
            ),
        ]
        for text, expected_primary in cases:
            with self.subTest(expected_primary=expected_primary):
                emails = extract_clean_emails(text)
                self.assertGreaterEqual(len(emails), 2)
                self.assertEqual(emails[0], expected_primary)

    def test_priority_order_tiers(self):
        text = (
            "Personal: alex@gmail.com, "
            "Support: support@creator.com, "
            "Info: info@creator.com, "
            "Partnerships: partnerships@creator.com"
        )
        emails = extract_clean_emails(text)
        self.assertEqual(emails[0], "partnerships@creator.com")
        self.assertLess(emails.index("info@creator.com"), emails.index("alex@gmail.com"))
        self.assertLess(emails.index("support@creator.com"), emails.index("alex@gmail.com"))

    def test_multiple_coop_prefixes_and_word_boundaries(self):
        text = (
            "Info: information@creator.com | Sponsor: sponsor@creator.com | "
            "Collab: collab@creator.com | Partnerships: partnerships@creator.com"
        )
        emails = extract_clean_emails(text)
        self.assertEqual(
            emails,
            [
                "partnerships@creator.com",
                "collab@creator.com",
                "sponsor@creator.com",
                "information@creator.com",
            ],
        )

    def test_coop_mixed_tokens_and_tie_break(self):
        text = "Info: info@creator.com | Sales: partnership+sales@creator.com"
        self.assertEqual(
            extract_clean_emails(text),
            ["partnership+sales@creator.com", "info@creator.com"],
        )

        tie_text = "A: collab@zeta.io | B: collab@alpha.io | C: collab@ab.io"
        self.assertEqual(
            extract_clean_emails(tie_text),
            ["collab@ab.io", "collab@zeta.io", "collab@alpha.io"],
        )


if __name__ == "__main__":
    unittest.main()
