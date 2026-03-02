"""
University website scraper.
Extracts professor information from university department pages.
"""

import re
import logging
from typing import Optional
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from collectors.base_collector import BaseCollector
from utils.helpers import clean_text, extract_email, extract_urls

logger = logging.getLogger(__name__)


class UniversityScraper(BaseCollector):
    """
    Scrapes university department websites to find professor listings
    and extract basic information.
    """

    SOURCE_NAME = "university_website"

    def scrape_department_page(self, url: str) -> list[dict]:
        """
        Scrape a department/faculty page and extract professor listings.

        Args:
            url: URL of the department or faculty page.

        Returns:
            List of dicts with basic professor information found on the page.
        """
        html = self._fetch_url(url)
        if not html:
            logger.error(f"Failed to fetch department page: {url}")
            return []

        soup = BeautifulSoup(html, "lxml")
        professors = []

        # Try multiple common patterns for faculty listing pages
        professor_elements = self._find_professor_elements(soup, url)

        for elem in professor_elements:
            prof_data = self._extract_from_element(elem, url)
            if prof_data and prof_data.get("name"):
                professors.append(prof_data)

        logger.info(f"Found {len(professors)} professors on: {url}")
        return professors

    def scrape_professor_page(self, url: str) -> dict:
        """
        Scrape an individual professor's page for detailed information.

        Args:
            url: URL of the professor's personal page on the university website.

        Returns:
            Dictionary with extracted professor data.
        """
        html = self._fetch_url(url)
        if not html:
            logger.error(f"Failed to fetch professor page: {url}")
            return {}

        soup = BeautifulSoup(html, "lxml")
        result = {}

        # Extract text content
        page_text = clean_text(soup.get_text())

        # Try to extract email
        email = self._extract_email_from_page(soup, page_text)
        if email:
            result["contact_email"] = email

        # Try to extract title/position
        title = self._extract_title(soup, page_text)
        if title:
            result["title"] = title

        # Try to find CV link
        cv_link = self._find_cv_link(soup, url)
        if cv_link:
            result["cv_link"] = cv_link

        # Try to find research areas
        research = self._extract_research_areas(soup, page_text)
        if research:
            result["research_areas"] = research

        # Try to find social links
        social = self._extract_social_links(soup, url)
        result.update(social)

        # Extract lab info
        lab = self._extract_lab_info(soup, page_text)
        if lab:
            result["lab"] = lab

        # Store raw page text for LLM analysis
        result["_raw_page_text"] = page_text[:5000]  # Limit size

        return result

    def _find_professor_elements(self, soup: BeautifulSoup, base_url: str) -> list:
        """
        Find HTML elements that represent individual professors on a listing page.
        Handles various common university website layouts.
        """
        elements = []

        # Pattern 1: Cards/divs with common class names
        card_patterns = [
            "faculty-member", "people-card", "person-card", "staff-card",
            "member-card", "profile-card", "faculty-card", "team-member",
            "views-row", "person", "faculty", "people-item",
        ]
        for pattern in card_patterns:
            found = soup.find_all(
                ["div", "li", "article", "section"],
                class_=lambda c: c and pattern in " ".join(c).lower() if isinstance(c, list)
                else c and pattern in c.lower() if c else False,
            )
            if found:
                elements.extend(found)
                break

        # Pattern 2: Table rows
        if not elements:
            tables = soup.find_all("table")
            for table in tables:
                rows = table.find_all("tr")
                if len(rows) > 2:  # Likely a listing table
                    elements.extend(rows[1:])  # Skip header
                    break

        # Pattern 3: Simple list of links with professor titles
        if not elements:
            title_keywords = [
                "professor", "assistant prof", "associate prof",
                "lecturer", "instructor",
            ]
            for link in soup.find_all("a"):
                text = clean_text(link.get_text())
                if any(kw in text.lower() for kw in title_keywords):
                    parent = link.find_parent(["div", "li", "p", "tr"])
                    if parent and parent not in elements:
                        elements.append(parent)

        return elements

    def _extract_from_element(self, elem, base_url: str) -> dict:
        """Extract professor info from a single HTML element."""
        result = {}

        # Extract name (usually in a heading or strong link)
        name_elem = elem.find(["h2", "h3", "h4", "strong", "b", "a"])
        if name_elem:
            name = clean_text(name_elem.get_text())
            # Filter out obviously non-name content
            if name and len(name) < 100 and not name.startswith("http"):
                result["name"] = name

        # Extract link to profile page
        link = elem.find("a", href=True)
        if link:
            href = link.get("href", "")
            if href and not href.startswith("#"):
                result["_profile_url"] = urljoin(base_url, href)

        # Extract email
        email = extract_email(elem.get_text())
        if email:
            result["contact_email"] = email

        # Extract title
        text = clean_text(elem.get_text())
        title_patterns = [
            r"((?:Assistant|Associate|Full|Emeritus|Adjunct|Visiting)?\s*Professor\b[^,\n]*)",
            r"(Lecturer|Instructor|Research\s+Scientist|Postdoc)",
        ]
        for pattern in title_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                result["title"] = clean_text(match.group(1))
                break

        return result

    def _extract_email_from_page(
        self, soup: BeautifulSoup, page_text: str
    ) -> Optional[str]:
        """Extract email from a professor page."""
        # Check mailto links first
        mailto = soup.find("a", href=lambda h: h and "mailto:" in h)
        if mailto:
            email = mailto["href"].replace("mailto:", "").split("?")[0].strip()
            return email

        # Fallback to regex in page text
        return extract_email(page_text)

    def _extract_title(
        self, soup: BeautifulSoup, page_text: str
    ) -> Optional[str]:
        """Extract academic title from a professor page."""
        title_patterns = [
            r"((?:Assistant|Associate|Full|Emeritus|Adjunct|Visiting|Distinguished)?\s*Professor\s*(?:of\s+\w+[\w\s,]*)?)",
            r"((?:Senior\s+)?(?:Lecturer|Research\s+Scientist|Research\s+Fellow))",
        ]
        for pattern in title_patterns:
            match = re.search(pattern, page_text, re.IGNORECASE)
            if match:
                return clean_text(match.group(1))
        return None

    def _find_cv_link(self, soup: BeautifulSoup, base_url: str) -> Optional[str]:
        """Find a link to the professor's CV."""
        cv_keywords = ["cv", "curriculum vitae", "resume", "vita"]
        for link in soup.find_all("a", href=True):
            text = clean_text(link.get_text()).lower()
            href = link["href"].lower()
            if any(kw in text for kw in cv_keywords) or any(
                kw in href for kw in cv_keywords
            ):
                return urljoin(base_url, link["href"])
        return None

    def _extract_research_areas(
        self, soup: BeautifulSoup, page_text: str
    ) -> Optional[str]:
        """Extract research areas/interests from a professor page."""
        # Look for sections with research-related headings
        research_headings = [
            "research interest", "research area", "research focus",
            "research topic", "area of interest", "expertise",
        ]
        for heading in soup.find_all(["h2", "h3", "h4", "h5", "strong", "b"]):
            heading_text = clean_text(heading.get_text()).lower()
            if any(kw in heading_text for kw in research_headings):
                # Get the next sibling content
                next_elem = heading.find_next_sibling(
                    ["p", "ul", "div", "span"]
                )
                if next_elem:
                    return clean_text(next_elem.get_text())[:500]

        return None

    def _extract_social_links(self, soup: BeautifulSoup, base_url: str) -> dict:
        """Extract social media and academic profile links."""
        result = {}
        for link in soup.find_all("a", href=True):
            href = link["href"]
            href_lower = href.lower()

            if "linkedin.com" in href_lower:
                result["linkedin_url"] = href
            elif "twitter.com" in href_lower or "x.com" in href_lower:
                result["twitter_url"] = href
            elif "researchgate.net" in href_lower:
                result["researchgate_url"] = href
            elif "scholar.google" in href_lower:
                result["google_scholar_url"] = href

        return result

    def _extract_lab_info(
        self, soup: BeautifulSoup, page_text: str
    ) -> Optional[str]:
        """Extract lab/research group name."""
        lab_keywords = [
            "lab", "laboratory", "research group", "research lab",
            "research center", "centre",
        ]
        for heading in soup.find_all(["h1", "h2", "h3", "h4"]):
            heading_text = clean_text(heading.get_text()).lower()
            if any(kw in heading_text for kw in lab_keywords):
                return clean_text(heading.get_text())

        # Also check page title
        title_tag = soup.find("title")
        if title_tag:
            title_text = clean_text(title_tag.get_text())
            for kw in lab_keywords:
                if kw in title_text.lower():
                    return title_text

        return None
