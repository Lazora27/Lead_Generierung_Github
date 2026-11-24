"""
Web & Social Bio Scraper.
Fetches bio / contact page content and extracts emails and statements.
"""
import requests
from bs4 import BeautifulSoup
from typing import Optional, Dict, Any
from core.email_extractor import extract_clean_emails
from config.settings import default_settings


class WebBioScraper:
    """
    Scrapes website about/contact pages, Linktrees, and creator landing pages.
    """

    def __init__(self, settings=None):
        self.settings = settings or default_settings
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": self.settings.user_agent})

    def scrape_url(self, url: str) -> Optional[Dict[str, Any]]:
        """
        Fetches the webpage, parses visible text, and extracts potential emails.
        """
        try:
            resp = self.session.get(url, timeout=self.settings.request_timeout_seconds)
            if resp.status_code != 200:
                return None
                
            soup = BeautifulSoup(resp.text, "html.parser")
            
            # Remove scripts and styles
            for elem in soup(["script", "style", "noscript", "svg"]):
                elem.extract()
                
            page_text = soup.get_text(separator=" ", strip=True)
            emails = extract_clean_emails(page_text)
            
            # Page title
            title = soup.title.string.strip() if soup.title and soup.title.string else url
            
            return {
                "title": title,
                "url": url,
                "text": page_text[:5000], # First 5000 chars
                "emails": emails,
                "primary_email": emails[0] if emails else ""
            }
        except Exception:
            return None
