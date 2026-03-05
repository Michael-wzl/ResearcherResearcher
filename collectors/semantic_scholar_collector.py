"""
Semantic Scholar API collector.
Uses the official Semantic Scholar API (free, rate limit: ~100 requests/sec).
Primary source for paper data, citations, and author information.
"""

import logging
from typing import Optional

from collectors.base_collector import BaseCollector
from utils.helpers import truncate_text

logger = logging.getLogger(__name__)

# Semantic Scholar API base URL
S2_API_BASE = "https://api.semanticscholar.org/graph/v1"


class SemanticScholarCollector(BaseCollector):
    """
    Collects academic data from Semantic Scholar API.
    Provides paper data, citation counts, h-index, and co-author information.
    """

    SOURCE_NAME = "semantic_scholar"

    def search_author(self, name: str, affiliation: str = "") -> Optional[dict]:
        """
        Search for an author by name and optional affiliation.

        Args:
            name: The author's name.
            affiliation: Optional university/institution name for disambiguation.

        Returns:
            Author data dict, or None if not found.
        """
        query = f"{name} {affiliation}".strip()
        params = {
            "query": query,
            "fields": "name,affiliations,homepage,paperCount,citationCount,hIndex",
            "limit": 5,
        }

        data = self._fetch_json(
            f"{S2_API_BASE}/author/search",
            params=params,
        )

        if not data or not data.get("data"):
            logger.info(f"No Semantic Scholar results for: {query}")
            return None

        # Try to find the best match
        authors = data["data"]
        best_match = self._find_best_author_match(authors, name, affiliation)

        if best_match:
            logger.info(
                f"Found author on Semantic Scholar: {best_match.get('name')} "
                f"(ID: {best_match.get('authorId')})"
            )
        return best_match

    def get_author_details(self, author_id: str) -> Optional[dict]:
        """
        Get detailed information for a specific author by ID.

        Args:
            author_id: Semantic Scholar author ID.

        Returns:
            Detailed author data, or None if not found.
        """
        fields = (
            "name,affiliations,homepage,paperCount,citationCount,hIndex,"
            "papers.title,papers.year,papers.citationCount,papers.authors,"
            "papers.venue,papers.url,papers.externalIds"
        )
        params = {"fields": fields}

        data = self._fetch_json(
            f"{S2_API_BASE}/author/{author_id}",
            params=params,
        )

        return data

    def get_author_papers(
        self, author_id: str, limit: int = 20
    ) -> list[dict]:
        """
        Get recent papers by an author.

        Args:
            author_id: Semantic Scholar author ID.
            limit: Maximum number of papers to return.

        Returns:
            List of paper data dicts.
        """
        fields = (
            "title,year,citationCount,authors,venue,url,"
            "externalIds,abstract,publicationTypes"
        )
        params = {
            "fields": fields,
            "limit": limit,
            "sort": "year:desc",
        }

        # Use the dedicated papers endpoint for an author
        data = self._fetch_json(
            f"{S2_API_BASE}/author/{author_id}/papers",
            params=params,
        )

        if not data or not data.get("data"):
            return []

        return data["data"]

    def collect_professor_data(
        self, name: str, university: str = ""
    ) -> dict:
        """
        Collect comprehensive data about a professor from Semantic Scholar.

        Args:
            name: Professor's name.
            university: University/institution name.

        Returns:
            Dictionary with extracted professor data fields.
        """
        result = {}

        # Step 1: Search for the author
        author = self.search_author(name, university)
        if not author:
            logger.info(f"Professor not found on Semantic Scholar: {name}")
            return result

        author_id = author.get("authorId")
        if not author_id:
            return result

        # include the name in the result for convenience/search
        if author.get("name"):
            result["name"] = author["name"]

        # Basic info from search
        result["h_index"] = str(author.get("hIndex", "N/A"))
        result["total_citations"] = str(author.get("citationCount", "N/A"))
        result["semantic_scholar_url"] = (
            f"https://www.semanticscholar.org/author/{author_id}"
        )

        if author.get("homepage"):
            result["homepage"] = author["homepage"]

        # Semantic Scholar affiliations come from paper metadata and may list
        # a PhD institution rather than the professor's CURRENT employer.
        # We record it separately so the researcher pipeline can use it as a
        # low-confidence hint, but it will NOT overwrite a university value
        # that was provided externally or found from a more reliable source.
        affiliations = author.get("affiliations", [])
        if affiliations:
            result["_s2_affiliation"] = affiliations[0]   # hint only, not authoritative

        # Step 2: Get papers
        papers = self.get_author_papers(author_id, limit=20)
        if papers:
            result.update(self._analyze_papers(papers, name))

        return result

    def _analyze_papers(self, papers: list[dict], professor_name: str) -> dict:
        """
        Analyze a list of papers to extract useful metrics.

        Args:
            papers: List of paper data from Semantic Scholar.
            professor_name: The professor's name for first-author analysis.

        Returns:
            Dictionary with analysis results.
        """
        result = {}

        # Recent papers (last 3 years)
        recent_papers = []
        recent_citations = 0
        first_author_count = 0
        total_papers = len(papers)
        all_coauthor_names = []

        from datetime import datetime
        current_year = datetime.now().year

        for paper in papers:
            year = paper.get("year") or 0
            title = paper.get("title", "")
            venue = paper.get("venue", "")
            citations = paper.get("citationCount", 0)
            authors = paper.get("authors", [])

            # Recent papers summary
            if year >= current_year - 3:
                venue_str = f" ({venue})" if venue else ""
                recent_papers.append(f"{title}{venue_str}, {year}")
                recent_citations += citations or 0

            # Check if professor is first author
            if authors and len(authors) > 0:
                first_author_name = authors[0].get("name", "").lower()
                if professor_name.lower() in first_author_name or \
                   first_author_name in professor_name.lower():
                    first_author_count += 1

            # Collect co-authors
            for a in authors:
                a_name = a.get("name", "")
                if a_name.lower() != professor_name.lower():
                    all_coauthor_names.append(a_name)

        # Format results
        if recent_papers:
            result["recent_papers"] = "; ".join(recent_papers[:10])

        result["recent_5yr_citations"] = str(recent_citations)

        if total_papers > 0:
            ratio = first_author_count / total_papers
            result["first_author_ratio"] = f"{ratio:.0%} ({first_author_count}/{total_papers})"

        return result

    def _find_best_author_match(
        self, authors: list[dict], name: str, affiliation: str
    ) -> Optional[dict]:
        """
        Find the best matching author from search results.

        Args:
            authors: List of author search results.
            name: The expected author name.
            affiliation: The expected affiliation.

        Returns:
            The best matching author dict, or None.
        """
        if not authors:
            return None

        name_lower = name.lower()
        affiliation_lower = affiliation.lower() if affiliation else ""

        # Score each candidate
        best_score = -1
        best_match = None

        for author in authors:
            score = 0
            author_name = (author.get("name") or "").lower()
            author_affiliations = [
                a.lower() for a in (author.get("affiliations") or [])
            ]

            # Name matching
            if name_lower == author_name:
                score += 10
            elif name_lower in author_name or author_name in name_lower:
                score += 5

            # Affiliation matching
            if affiliation_lower:
                for aff in author_affiliations:
                    if affiliation_lower in aff or aff in affiliation_lower:
                        score += 8
                        break

            # Prefer authors with more papers (more likely to be the right one)
            paper_count = author.get("paperCount", 0)
            if paper_count > 50:
                score += 2
            elif paper_count > 10:
                score += 1

            if score > best_score:
                best_score = score
                best_match = author

        # Require a minimum score to avoid false positives
        if best_score >= 5:
            return best_match

        # If no good match, return the first result as a fallback
        logger.warning(
            f"No strong match found for '{name}' on Semantic Scholar. "
            f"Using first result as fallback."
        )
        return authors[0] if authors else None
