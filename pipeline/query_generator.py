"""
Search Query Generator.
Combines specified partnership keywords with niches and platforms for targeted discovery.
"""
from typing import List, Dict
from config.keywords import SEARCH_KEYWORDS, NICHE_KEYWORDS


class QueryGenerator:
    """
    Generates advanced search queries (Google dorks, YouTube search phrases)
    to discover high-intent partnership creators.
    """

    @classmethod
    def generate_google_queries(
        cls,
        niche: str = "Trading",
        platform_domain: str = "youtube.com"
    ) -> List[str]:
        """
        Generates Google queries targeted at specific platform profiles.
        e.g. site:youtube.com "Trading" "Looking for partnerships"
        """
        queries = []
        for kw in SEARCH_KEYWORDS:
            q = f'site:{platform_domain} "{niche}" "{kw}"'
            queries.append(q)
        return queries

    @classmethod
    def generate_all_niche_queries(cls, platform_domain: str = "youtube.com") -> Dict[str, List[str]]:
        """
        Generates query sets across all registered niches.
        """
        results = {}
        for cat, niches in NICHE_KEYWORDS.items():
            cat_queries = []
            for n in niches:
                for kw in SEARCH_KEYWORDS[:6]: # Top 6 search keywords
                    cat_queries.append(f'site:{platform_domain} "{n}" "{kw}"')
            results[cat] = cat_queries
        return results
