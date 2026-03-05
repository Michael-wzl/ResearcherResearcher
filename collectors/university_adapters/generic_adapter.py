"""
Generic university adapter — wraps the existing UniversityScraper.

This is the fallback adapter used when no university-specific adapter
matches the URL.  It delegates all parsing to the generic heuristic-based
:class:`~collectors.university_scraper.UniversityScraper`.
"""

import logging

from collectors.university_adapters import register
from collectors.university_adapters.base_adapter import BaseUniversityAdapter
from collectors.university_scraper import UniversityScraper

logger = logging.getLogger(__name__)


# NOTE: GenericAdapter is NOT decorated with @register because it acts as
# the catch-all fallback and is returned explicitly by get_adapter() when
# no specialized adapter matches.  Registering it would make it match
# every URL and shadow all specialized adapters.


class GenericAdapter(BaseUniversityAdapter):
    """
    Fallback adapter that delegates to the generic
    :class:`UniversityScraper`.  Works for any university site but relies
    on heuristic HTML patterns, so field reliability is generally lower
    than a specialized adapter.
    """

    DOMAIN_PATTERNS = []  # matches nothing — used only as fallback
    UNIVERSITY_NAME = ""  # unknown until page is parsed

    def __init__(self):
        super().__init__()
        self._scraper = UniversityScraper()

    def scrape_listing_page(self, url: str) -> list[dict]:
        """Delegate to UniversityScraper.scrape_department_page."""
        return self._scraper.scrape_department_page(url)

    def scrape_professor_page(self, url: str) -> dict:
        """Delegate to UniversityScraper.scrape_professor_page."""
        return self._scraper.scrape_professor_page(url)

    def get_field_reliability(self) -> dict[str, str]:
        """
        Generic heuristic scraping — most fields are medium/low
        confidence because the page structure is unknown.
        """
        return {
            "name": "medium",
            "title": "medium",
            "contact_email": "medium",
            "department": "low",
            "university": "low",
            "university_location": "low",
            "lab": "low",
            "research_areas": "low",
            "homepage": "medium",
            "personal_website": "high",  # we set it to the URL itself
            "cv_link": "medium",
        }
