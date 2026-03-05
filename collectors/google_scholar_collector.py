"""
Google Scholar data collector using the scholarly library.
Provides citation data, h-index, and publication information.
Note: Google Scholar may rate-limit or block requests; use with caution.
"""

import logging
from typing import Optional

from collectors.base_collector import BaseCollector

logger = logging.getLogger(__name__)


class GoogleScholarCollector(BaseCollector):
    """
    Collects academic data from Google Scholar using the scholarly library.
    Falls back gracefully if blocked or rate-limited.
    """

    SOURCE_NAME = "google_scholar"

    def __init__(self):
        """Initialize Google Scholar collector."""
        super().__init__()
        self._scholarly = None

    def _get_scholarly(self):
        """Lazy-load the scholarly library."""
        if self._scholarly is None:
            try:
                # scholarly provides network calls that can be slow or blocked.
                # Import lazily and allow retry logic in callers.
                from scholarly import scholarly as scholarly_obj
                self._scholarly = scholarly_obj
                logger.info("scholarly library loaded successfully")
            except ImportError:
                logger.error(
                    "scholarly library not installed. "
                    "Run: pip install scholarly"
                )
                raise
        return self._scholarly

    def search_author(
        self, name: str, affiliation: str = ""
    ) -> Optional[dict]:
        """
        Search for an author on Google Scholar.

        Args:
            name: The author's name.
            affiliation: Optional affiliation for disambiguation.

        Returns:
            Author data dict from scholarly, or None if not found.
        """
        scholarly = self._get_scholarly()

        # Rate limit before search
        self.rate_limiter.wait()

        # Check cache
        cache_key = f"gs_author:{name}:{affiliation}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached

        import time
        import random

        query = f"{name} {affiliation}".strip() if affiliation else name

        # Retry loop: scholarly can be flaky or blocked by Google. Use a small
        # number of retries with exponential backoff and jitter.
        max_attempts = 3
        backoff_base = 1.5

        for attempt in range(1, max_attempts + 1):
            try:
                search_query = scholarly.search_author(query)
                author = next(search_query, None)

                if author is None:
                    logger.info(f"No Google Scholar results for: {query}")
                    return None

                # Respect rate limiter before fill
                self.rate_limiter.wait()
                # Fill in the author details (may perform additional network calls)
                author = scholarly.fill(author)

                # Convert to a serializable dict
                author_data = self._author_to_dict(author)

                # Cache the result
                self.cache.set(cache_key, author_data)

                logger.info(
                    f"Found author on Google Scholar: {author_data.get('name')}"
                )
                return author_data

            except StopIteration:
                logger.info(f"No Google Scholar results for: {name}")
                return None
            except Exception as e:
                logger.warning(
                    "Google Scholar attempt %d/%d failed for '%s': %s",
                    attempt,
                    max_attempts,
                    name,
                    e,
                )
                if attempt == max_attempts:
                    logger.error(f"Google Scholar search failed for '{name}': {e}")
                    return None
                # Exponential backoff with jitter
                sleep_time = backoff_base ** attempt + random.uniform(0, 1.0)
                logger.info(f"Retrying Google Scholar in {sleep_time:.1f}s...")
                time.sleep(sleep_time)

    def collect_professor_data(
        self, name: str, university: str = ""
    ) -> dict:
        """
        Collect professor data from Google Scholar.

        Args:
            name: Professor's name.
            university: University/institution name.

        Returns:
            Dictionary with extracted professor data fields.
        """
        result = {}

        author = self.search_author(name, university)
        if not author:
            return result

        # Extract fields
        if author.get("scholar_id"):
            result["google_scholar_url"] = (
                f"https://scholar.google.com/citations?user={author['scholar_id']}"
            )

        if author.get("hindex"):
            result["h_index"] = str(author["hindex"])

        if author.get("citedby"):
            result["total_citations"] = str(author["citedby"])

        if author.get("citedby5y"):
            result["recent_5yr_citations"] = str(author["citedby5y"])

        if author.get("interests"):
            result["research_areas"] = ", ".join(author["interests"])

        if author.get("email_domain"):
            result["_email_domain"] = author["email_domain"]

        if author.get("affiliation"):
            result["_affiliation"] = author["affiliation"]

        if author.get("homepage"):
            result["homepage"] = author["homepage"]

        # Process publications
        publications = author.get("publications", [])
        if publications:
            result.update(self._process_publications(publications, name))

        return result

    def _process_publications(
        self, publications: list[dict], professor_name: str
    ) -> dict:
        """
        Process publication data to extract metrics.

        Args:
            publications: List of publication dicts from scholarly.
            professor_name: The professor's name.

        Returns:
            Dictionary with publication analysis.
        """
        result = {}
        recent_papers = []
        first_author_count = 0
        total = min(len(publications), 20)  # Analyze top 20

        from datetime import datetime
        current_year = datetime.now().year

        for pub in publications[:total]:
            bib = pub.get("bib", {})
            title = bib.get("title", "")
            year = bib.get("pub_year", "")
            venue = bib.get("venue", "") or bib.get("journal", "")
            author_str = bib.get("author", "")

            try:
                year_int = int(year) if year else 0
            except (ValueError, TypeError):
                year_int = 0

            # Recent papers
            if year_int >= current_year - 3:
                venue_str = f" ({venue})" if venue else ""
                recent_papers.append(f"{title}{venue_str}, {year}")

            # Check first author
            if author_str:
                # scholarly returns author as a string, first author is listed first
                first_author = author_str.split(" and ")[0].strip().lower()
                if professor_name.lower() in first_author or \
                   first_author in professor_name.lower():
                    first_author_count += 1

        if recent_papers:
            result["recent_papers"] = "; ".join(recent_papers[:10])

        if total > 0:
            ratio = first_author_count / total
            result["first_author_ratio"] = (
                f"{ratio:.0%} ({first_author_count}/{total})"
            )

        return result

    def _author_to_dict(self, author) -> dict:
        """
        Convert a scholarly author object to a serializable dictionary.

        Args:
            author: Author object from scholarly.

        Returns:
            Serializable dictionary.
        """
        try:
            return {
                "scholar_id": getattr(author, "scholar_id", None)
                or (author.get("scholar_id") if isinstance(author, dict) else None),
                "name": getattr(author, "name", None)
                or (author.get("name") if isinstance(author, dict) else None),
                "affiliation": getattr(author, "affiliation", None)
                or (author.get("affiliation") if isinstance(author, dict) else None),
                "email_domain": getattr(author, "email_domain", None)
                or (author.get("email_domain") if isinstance(author, dict) else None),
                "homepage": getattr(author, "homepage", None)
                or (author.get("homepage") if isinstance(author, dict) else None),
                "citedby": getattr(author, "citedby", None)
                or (author.get("citedby") if isinstance(author, dict) else None),
                "citedby5y": getattr(author, "citedby5y", None)
                or (author.get("citedby5y") if isinstance(author, dict) else None),
                "hindex": getattr(author, "hindex", None)
                or (author.get("hindex") if isinstance(author, dict) else None),
                "interests": getattr(author, "interests", [])
                or (author.get("interests", []) if isinstance(author, dict) else []),
                "publications": self._pubs_to_list(
                    getattr(author, "publications", [])
                    or (author.get("publications", []) if isinstance(author, dict) else [])
                ),
            }
        except Exception as e:
            logger.error(f"Error converting author to dict: {e}")
            return {}

    def _pubs_to_list(self, publications) -> list[dict]:
        """Convert scholarly publication objects to serializable dicts."""
        result = []
        for pub in publications[:20]:  # Limit to 20
            try:
                if isinstance(pub, dict):
                    result.append(pub)
                else:
                    bib = getattr(pub, "bib", {})
                    result.append({
                        "bib": dict(bib) if bib else {},
                        "num_citations": getattr(pub, "num_citations", 0),
                    })
            except Exception:
                continue
        return result
