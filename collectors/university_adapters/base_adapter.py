"""
Base class for university-specific page adapters.

Each adapter declares which domains it can handle and implements methods
for scraping listing pages (department/lab faculty list) and individual
professor profile pages.

The adapter also exposes a *field reliability* dictionary so that the
LLM validation step knows which HTML-extracted fields to trust and which
to scrutinise more carefully.
"""

import logging
import re
from typing import Optional
from urllib.parse import urlparse

logger = logging.getLogger(__name__)


class BaseUniversityAdapter:
    """
    Abstract base class for university website adapters.

    Subclasses must set ``DOMAIN_PATTERNS`` and override the two
    ``scrape_*`` methods.
    """

    # Domains this adapter can handle.
    # Entries may be exact hostnames ("cs.hku.hk") or suffix patterns
    # (".hku.hk") that match any subdomain.
    DOMAIN_PATTERNS: list[str] = []

    # Human-readable university name this adapter covers.
    UNIVERSITY_NAME: str = ""

    def can_handle(self, url: str) -> bool:
        """Return True if this adapter should be used for *url*."""
        try:
            hostname = urlparse(url).hostname or ""
        except Exception:
            return False
        hostname = hostname.lower()
        for pat in self.DOMAIN_PATTERNS:
            pat = pat.lower()
            if hostname == pat or hostname.endswith(pat):
                return True
        return False

    # ------------------------------------------------------------------
    # Page scraping — subclasses MUST override these.
    # ------------------------------------------------------------------

    def scrape_listing_page(self, url: str) -> list[dict]:
        """
        Parse a department / lab listing page and return a list of
        professor records.

        Each dict should contain at least:
            - ``name``: professor's display name
            - ``_profile_url``: link to the individual staff page

        Optional fields that are already visible on the listing page
        (university, department, title, …) should also be populated.

        Returns:
            List of professor dicts.
        """
        raise NotImplementedError

    def scrape_professor_page(self, url: str) -> dict:
        """
        Parse a single professor's staff / profile page and return
        structured data.

        The returned dict may include any of the fields defined in
        ``config.PROFESSOR_FIELDS``, plus internal keys starting with
        ``_`` (e.g. ``_raw_page_text``, ``_student_names``).

        Returns:
            Professor data dict (may be empty on failure).
        """
        raise NotImplementedError

    # ------------------------------------------------------------------
    # Field reliability metadata
    # ------------------------------------------------------------------

    def get_field_reliability(self) -> dict[str, str]:
        """
        Declare the confidence level of each HTML-extracted field for
        this adapter.  The LLM validation step uses this information to
        decide how aggressively to review each value.

        Returns a dict mapping field names to one of:
            ``"high"``   — adapter is confident (e.g. known CSS selector)
            ``"medium"`` — heuristic extraction, usually correct
            ``"low"``    — best-effort / often wrong

        Fields not present in the dict default to ``"medium"``.
        """
        return {}

    def get_university_name(self) -> str:
        """Return the canonical university name for this adapter."""
        return self.UNIVERSITY_NAME

    # ------------------------------------------------------------------
    # Helpers available to subclasses
    # ------------------------------------------------------------------

    @staticmethod
    def _clean_text(text: str) -> str:
        """Collapse whitespace and strip a string."""
        return re.sub(r"\s+", " ", text).strip()
