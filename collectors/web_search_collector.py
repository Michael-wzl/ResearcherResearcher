"""
Web search collector using DuckDuckGo (default) or SerpAPI (optional).
Used as a supplementary data source to fill missing fields like social media links,
CV links, and personal websites.
"""

import logging
from typing import Optional

import config
from collectors.base_collector import BaseCollector
from utils.helpers import clean_text

logger = logging.getLogger(__name__)


class WebSearchCollector(BaseCollector):
    """
    Performs web searches to find supplementary information about professors.
    Uses DuckDuckGo by default, with SerpAPI as an optional alternative.
    Only triggered when specific fields are missing from other sources.
    """

    SOURCE_NAME = "web_search"

    def __init__(self):
        """Initialize web search collector."""
        super().__init__()
        self._use_serpapi = bool(config.SERP_API_KEY)
        if self._use_serpapi:
            logger.info("WebSearchCollector: Using SerpAPI (Google Search)")
        else:
            logger.info("WebSearchCollector: Using DuckDuckGo Search")

    def search(self, query: str, max_results: int = 5) -> list[dict]:
        """
        Perform a web search.

        Args:
            query: Search query string.
            max_results: Maximum number of results to return.

        Returns:
            List of search result dicts with 'title', 'url', 'snippet' keys.
        """
        # Check cache
        cache_key = f"websearch:{query}:{max_results}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached

        # Rate limit
        self.rate_limiter.wait()

        if self._use_serpapi:
            results = self._search_serpapi(query, max_results)
        else:
            results = self._search_duckduckgo(query, max_results)

        # Cache results
        if results:
            self.cache.set(cache_key, results)

        return results

    def find_linkedin(self, name: str, university: str = "") -> Optional[str]:
        """
        Search for a professor's LinkedIn profile.

        Args:
            name: Professor's name.
            university: University/institution name.

        Returns:
            LinkedIn URL, or None.
        """
        query = f"{name} {university} site:linkedin.com".strip()
        results = self.search(query, max_results=3)

        for r in results:
            url = r.get("url", "")
            if "linkedin.com/in/" in url.lower():
                return url
        return None

    def find_twitter(self, name: str, university: str = "") -> Optional[str]:
        """
        Search for a professor's Twitter/X profile.

        Args:
            name: Professor's name.
            university: University/institution name.

        Returns:
            Twitter/X URL, or None.
        """
        query = f'{name} {university} site:twitter.com OR site:x.com professor'.strip()
        results = self.search(query, max_results=3)

        for r in results:
            url = r.get("url", "")
            if "twitter.com/" in url.lower() or "x.com/" in url.lower():
                return url
        return None

    def find_researchgate(self, name: str, university: str = "") -> Optional[str]:
        """
        Search for a professor's ResearchGate profile.

        Args:
            name: Professor's name.
            university: University/institution name.

        Returns:
            ResearchGate URL, or None.
        """
        query = f"{name} {university} site:researchgate.net".strip()
        results = self.search(query, max_results=3)

        for r in results:
            url = r.get("url", "")
            if "researchgate.net/profile/" in url.lower():
                return url
        return None

    def find_homepage(self, name: str, university: str = "") -> Optional[str]:
        """
        Search for a professor's personal homepage.

        Args:
            name: Professor's name.
            university: University/institution name.

        Returns:
            Homepage URL, or None.
        """
        query = f'{name} {university} professor homepage'.strip()
        results = self.search(query, max_results=5)

        # Filter out social media and generic pages
        exclude_domains = [
            "linkedin.com", "twitter.com", "x.com", "facebook.com",
            "researchgate.net", "scholar.google", "youtube.com",
            "wikipedia.org", "ratemyprofessors.com",
        ]

        for r in results:
            url = r.get("url", "")
            if not any(domain in url.lower() for domain in exclude_domains):
                return url
        return None

    def find_cv(self, name: str, university: str = "") -> Optional[str]:
        """
        Search for a professor's CV (PDF).

        Args:
            name: Professor's name.
            university: University/institution name.

        Returns:
            CV URL, or None.
        """
        query = f'{name} {university} CV filetype:pdf'.strip()
        results = self.search(query, max_results=3)

        for r in results:
            url = r.get("url", "")
            if url.lower().endswith(".pdf") or "cv" in url.lower():
                return url
        return None

    def find_university_location(self, university: str) -> Optional[str]:
        """
        Search for the city/country location of a university.

        Args:
            university: University/institution name.

        Returns:
            Location string (e.g. "Cambridge, MA, USA"), or None.
        """
        if not university or university == "N/A":
            return None

        query = f"{university} location city country"
        results = self.search(query, max_results=3)

        # Try to extract location from snippets using common patterns
        import re
        location_patterns = [
            # "located in Cambridge, Massachusetts"
            r"located\s+in\s+([\w\s,]+(?:USA|US|UK|Canada|China|Germany|France|Australia|Japan|Korea|Singapore|Switzerland|Netherlands|Sweden|Denmark|Norway|Finland|Italy|Spain|India|Brazil|Israel|Austria|Belgium|Taiwan|Hong Kong)[\w\s,]*)",
            # "Cambridge, Massachusetts, United States"
            r"([A-Z][a-z]+(?:\s[A-Z][a-z]+)*,\s*[A-Z][a-z]+(?:\s[A-Z][a-z]+)*(?:,\s*(?:USA|US|United States|UK|United Kingdom|Canada|China|Germany|France|Australia|Japan|South Korea|Singapore|Switzerland|Netherlands|Sweden|Denmark|Norway|Finland|Italy|Spain|India|Brazil|Israel|Austria|Belgium|Taiwan|Hong Kong))?)",
        ]

        for r in results:
            snippet = r.get("snippet", "") + " " + r.get("title", "")
            for pattern in location_patterns:
                match = re.search(pattern, snippet, re.IGNORECASE)
                if match:
                    location = match.group(1).strip().rstrip(",")
                    if len(location) > 3:
                        return location
        return None

    def find_lab(self, name: str, university: str = "") -> Optional[str]:
        """
        Search for a professor's lab or research group name.

        Args:
            name: Professor's name.
            university: University/institution name.

        Returns:
            Lab name string, or None.
        """
        query = f'{name} {university} research lab group'.strip()
        results = self.search(query, max_results=5)

        import re
        lab_patterns = [
            r"([A-Z][\w\s]+(?:Lab(?:oratory)?|Group|Center|Centre|Institute|Team|Project))",
            r"(?:directs?|leads?|heads?|runs?)\s+(?:the\s+)?([A-Z][\w\s]+(?:Lab(?:oratory)?|Group|Center|Centre))",
        ]

        for r in results:
            snippet = r.get("snippet", "") + " " + r.get("title", "")
            for pattern in lab_patterns:
                match = re.search(pattern, snippet)
                if match:
                    lab = match.group(1).strip()
                    # Filter out overly generic matches
                    if len(lab) > 5 and len(lab) < 100:
                        return lab
        return None

    def find_join_date(self, name: str, university: str = "") -> Optional[str]:
        """
        Search for the year a professor joined their current institution.

        Args:
            name: Professor's name.
            university: University/institution name.

        Returns:
            Year string (e.g. "2015"), or None.
        """
        query = f'{name} {university} joined faculty year'.strip()
        results = self.search(query, max_results=3)

        import re
        join_patterns = [
            r"joined\s+(?:the\s+)?(?:faculty|department|university|institute|school)?\s*(?:in\s+)?(\d{4})",
            r"(?:faculty|professor|member)\s+since\s+(\d{4})",
            r"(?:joined|appointed)\s+[\w\s]+\s+in\s+(\d{4})",
            r"(?:arrived|started)\s+(?:at|in)\s+[\w\s]+\s+in\s+(\d{4})",
        ]

        current_year = 2026
        for r in results:
            snippet = r.get("snippet", "")
            for pattern in join_patterns:
                match = re.search(pattern, snippet, re.IGNORECASE)
                if match:
                    year = match.group(1)
                    try:
                        yr = int(year)
                        if 1970 <= yr <= current_year:
                            return year
                    except ValueError:
                        continue
        return None

    def fill_missing_fields(
        self, current_data: dict, name: str, university: str = ""
    ) -> dict:
        """
        Search for missing fields in the professor record.
        Only searches for fields that are 'N/A' or empty.

        Args:
            current_data: Current professor data dict.
            name: Professor's name.
            university: University name.

        Returns:
            Updated data dict with found information.
        """
        result = {}

        # Only search for fields that are missing
        if not current_data.get("linkedin_url") or current_data["linkedin_url"] == "N/A":
            url = self.find_linkedin(name, university)
            if url:
                result["linkedin_url"] = url

        if not current_data.get("twitter_url") or current_data["twitter_url"] == "N/A":
            url = self.find_twitter(name, university)
            if url:
                result["twitter_url"] = url

        if not current_data.get("researchgate_url") or current_data["researchgate_url"] == "N/A":
            url = self.find_researchgate(name, university)
            if url:
                result["researchgate_url"] = url

        if not current_data.get("homepage") or current_data["homepage"] == "N/A":
            if not current_data.get("personal_website") or current_data["personal_website"] == "N/A":
                url = self.find_homepage(name, university)
                if url:
                    result["homepage"] = url

        if not current_data.get("cv_link") or current_data["cv_link"] == "N/A":
            url = self.find_cv(name, university)
            if url:
                result["cv_link"] = url

        if not current_data.get("university_location") or current_data["university_location"] == "N/A":
            loc = self.find_university_location(university)
            if loc:
                result["university_location"] = loc

        if not current_data.get("lab") or current_data["lab"] == "N/A":
            lab = self.find_lab(name, university)
            if lab:
                result["lab"] = lab

        if not current_data.get("join_date") or current_data["join_date"] == "N/A":
            jd = self.find_join_date(name, university)
            if jd:
                result["join_date"] = jd

        return result

    def _search_duckduckgo(self, query: str, max_results: int) -> list[dict]:
        """Search using DuckDuckGo."""
        try:
            # ddgs is the maintained successor to duckduckgo_search
            from ddgs import DDGS

            results = []
            with DDGS() as ddgs:
                for r in ddgs.text(query, max_results=max_results):
                    results.append({
                        "title": r.get("title", ""),
                        "url": r.get("href", ""),
                        "snippet": r.get("body", ""),
                    })

            logger.info(f"DuckDuckGo (ddgs): {len(results)} results for: {query[:60]}")
            return results

        except ImportError:
            logger.error(
                "ddgs (duckduckgo) not installed. Run: pip install ddgs"
            )
            return []
        except Exception as e:
            logger.error(f"DuckDuckGo search failed: {e}")
            return []

    def _search_serpapi(self, query: str, max_results: int) -> list[dict]:
        """Search using SerpAPI (Google Search)."""
        try:
            from serpapi import GoogleSearch

            params = {
                "engine": "google",
                "q": query,
                "api_key": config.SERP_API_KEY,
                "num": max_results,
            }

            search = GoogleSearch(params)
            data = search.get_dict()

            results = []
            for r in data.get("organic_results", [])[:max_results]:
                results.append({
                    "title": r.get("title", ""),
                    "url": r.get("link", ""),
                    "snippet": r.get("snippet", ""),
                })

            logger.info(f"SerpAPI: {len(results)} results for: {query[:60]}")
            return results

        except ImportError:
            logger.error(
                "SerpAPI not installed. Run: pip install google-search-results"
            )
            return []
        except Exception as e:
            logger.error(f"SerpAPI search failed: {e}")
            return []
