"""
YouTube Channel & Video Description Scraper / Analyzer.
Extracts creator info, bio/about text, and declared business emails.
"""
import re
import requests
from typing import Optional, Dict, Any, List
from bs4 import BeautifulSoup
from core.email_extractor import extract_clean_emails
from config.settings import default_settings


class YouTubeBioScraper:
    """
    Scrapes YouTube channel /about pages and video descriptions for partnership intent.
    """

    def __init__(self, settings=None):
        self.settings = settings or default_settings
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": self.settings.user_agent,
            "Accept-Language": "en-US,en;q=0.9,de;q=0.8"
        })

    def scrape_channel_about(self, channel_url: str) -> Optional[Dict[str, Any]]:
        """
        Scrapes a YouTube channel's about or videos description page.
        """
        try:
            # Normalize URL to /about
            url = channel_url.rstrip("/")
            if not url.endswith("/about"):
                url = f"{url}/about"

            resp = self.session.get(url, timeout=self.settings.request_timeout_seconds)
            if resp.status_code != 200:
                return None

            html = resp.text
            # Extract channel name
            m_title = re.search(r'<meta property="og:title" content="([^"]+)"', html)
            channel_name = m_title.group(1) if m_title else "YouTube Creator"

            # Extract description from meta or body
            m_desc = re.search(r'<meta property="og:description" content="([^"]+)"', html)
            desc = m_desc.group(1) if m_desc else ""

            # In Next/Polymer YouTube, description is also inside ytInitialData
            if len(desc) < 40:
                m_yt_data = re.search(r'"description":\s*\{\s*"simpleText":\s*"([^"]+)"', html)
                if m_yt_data:
                    desc = m_yt_data.group(1).encode().decode('unicode_escape')

            emails = extract_clean_emails(html)

            return {
                "channel_name": channel_name,
                "channel_url": channel_url,
                "about_text": desc,
                "emails": emails,
                "primary_email": emails[0] if emails else ""
            }
        except Exception:
            return None
