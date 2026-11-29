import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from intelligence.email_verifier import verify_email, generate_dach_candidates
from intelligence.llm_extractor import regex_fallback_extract
from discovery.dach_kmu_maps_adapter import _parse_rating_reviews


def test_email_verifier_syntax_and_disposable():
    bad = verify_email("not-an-email")
    assert not bad.syntax_valid
    assert bad.deliverability_score == 0

    disp = verify_email("test@mailinator.com")
    assert disp.syntax_valid
    assert disp.disposable
    assert disp.deliverability_score <= 10


def test_generate_dach_candidates():
    cands = generate_dach_candidates("mueller-gartenbau.de", "Max", "Mueller")
    assert "max.mueller@mueller-gartenbau.de" in cands
    assert "info@mueller-gartenbau.de" in cands
    assert "kontakt@mueller-gartenbau.de" in cands


def test_regex_fallback_extract():
    sample = "Impressum: Max Mustermann GmbH, Tel: +49 30 1234567, E-Mail: kontakt@beispiel.de"
    res = regex_fallback_extract(sample)
    assert "kontakt@beispiel.de" in res["emails"]
    assert any("1234567" in p for p in res["phones"])


def test_parse_rating_reviews():
    r, c = _parse_rating_reviews("Gartenbau Meier 4,8 (127) · Gärtner")
    assert r == 4.8
    assert c == 127
