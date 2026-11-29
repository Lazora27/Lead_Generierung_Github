import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from discovery.dach_directory_adapter import parse_gelbe_seiten_html, parse_herold_html
from intelligence.reply_bounce_tracker import classify_message
from scripts.enrich_master_db import enrich_contacts


def test_parse_gelbe_seiten_and_herold():
    gs_html = """
    <article class="mod-Treffer">
      <h2 class="mod-Treffer__name">Gartenbau Sonnenschein</h2>
      <a href="tel:+4989123456">+49 89 123456</a>
    </article>
    """
    leads = parse_gelbe_seiten_html(gs_html, "Gaertner", "Muenchen")
    assert len(leads) == 1
    assert leads[0].name == "Gartenbau Sonnenschein"
    assert not leads[0].has_website

    herold_html = """
    <div data-testid="result-item">
      <h3>Musikschule Donau</h3>
      <a href="tel:+431987654">+43 1 987654</a>
    </div>
    """
    at_leads = parse_herold_html(herold_html, "Musiker", "Wien")
    assert len(at_leads) == 1
    assert at_leads[0].source == "herold.at"
    assert not at_leads[0].has_website


def test_reply_bounce_classifier():
    b = classify_message("MAILER-DAEMON@mx.example", "Undeliverable: Test", "550 5.1.1 User unknown: bob@bad.de")
    assert b.category == "bounce"
    assert "bob@bad.de" in b.affected_emails

    o = classify_message("info@firma.de", "Re: Anfrage", "Bitte abmelden, wir möchten keine weiteren Mails.")
    assert o.category == "opt_out"

    r = classify_message("max@firma.de", "Re: Website", "Klingt spannend, schicken Sie gerne ein Beispiel!")
    assert r.category == "reply"


def test_enrich_contacts_dry_run_on_temp_db(tmp_path):
    db = tmp_path / "test.db"
    conn = sqlite3.connect(str(db))
    conn.execute(
        """
        CREATE TABLE creator_business_contacts (
            contact_id INTEGER PRIMARY KEY,
            contact_type TEXT,
            contact_value TEXT,
            email_syntax_valid INTEGER,
            email_domain_has_mx INTEGER,
            verification_status TEXT,
            confidence_score REAL,
            verified_at TEXT
        )
        """
    )
    conn.execute("INSERT INTO creator_business_contacts VALUES (1, 'email', 'bad-email', 0, 0, 'unverified', 0.0, NULL)")
    conn.commit()
    conn.close()

    res = enrich_contacts(db_path=db, limit=10, probe_smtp=False, dry_run=False)
    assert res["checked"] == 1
    assert res["invalid"] == 1
