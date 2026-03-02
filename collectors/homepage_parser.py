"""
Professor homepage parser.
Extracts detailed information from a professor's personal/lab website.
Uses both HTML parsing and LLM-assisted extraction.
"""

import re
import logging
from typing import Optional, Any
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from collectors.base_collector import BaseCollector
from utils.helpers import clean_text, extract_email

logger = logging.getLogger(__name__)


class HomepageParser(BaseCollector):
    """
    Parses professor homepages to extract detailed information
    including student lists, education background, and research details.
    """

    SOURCE_NAME = "homepage"

    def parse_homepage(self, url: str) -> dict:
        """
        Parse a professor's homepage and extract all available information.

        Args:
            url: The professor's homepage URL.

        Returns:
            Dictionary with extracted data fields.
        """
        html = self._fetch_url(url)
        if not html:
            logger.error(f"Failed to fetch homepage: {url}")
            return {}

        soup = BeautifulSoup(html, "lxml")
        result = {"personal_website": url}

        # Extract various types of information
        page_text = clean_text(soup.get_text())

        # Basic contact info
        email = self._extract_email(soup, page_text)
        if email:
            result["contact_email"] = email

        # Education background
        education = self._extract_education(soup, page_text)
        result.update(education)

        # Student/lab members
        students = self._extract_students(soup, page_text)
        result.update(students)

        # Social links
        social = self._extract_social_links(soup)
        result.update(social)

        # CV link
        cv_link = self._find_cv_link(soup, url)
        if cv_link:
            result["cv_link"] = cv_link

        # Research areas
        research = self._extract_research(soup, page_text)
        if research:
            result["research_areas"] = research

        # Joining date
        join_date = self._extract_join_date(page_text)
        if join_date:
            result["join_date"] = join_date

        # Store raw text for LLM analysis
        result["_raw_page_text"] = page_text[:5000]

        # Try to find and parse subpages (publications, people, etc.)
        subpages = self._find_relevant_subpages(soup, url)
        for subpage_type, subpage_url in subpages.items():
            sub_data = self._parse_subpage(subpage_url, subpage_type)
            result.update(sub_data)

        return result

    def _extract_email(
        self, soup: BeautifulSoup, page_text: str
    ) -> Optional[str]:
        """Extract email address from homepage."""
        # Check mailto links
        mailto = soup.find("a", href=lambda h: h and "mailto:" in h)
        if mailto:
            return mailto["href"].replace("mailto:", "").split("?")[0].strip()

        # Check common patterns
        return extract_email(page_text)

    def _extract_education(self, soup: BeautifulSoup, page_text: str) -> dict:
        """Extract education background (undergrad, grad, postdoc schools)."""
        result = {}

        # Common section headers for education
        edu_keywords = [
            "education", "academic background", "degrees",
            "qualifications", "training",
        ]

        edu_section_text = self._get_section_text(soup, edu_keywords)
        if not edu_section_text:
            # Fallback: search in full page text
            edu_section_text = page_text

        # Extract degree patterns
        phd_patterns = [
            r"(?:Ph\.?D\.?|Doctor(?:ate)?)\s*(?:in\s+[\w\s]+)?\s*(?:from|,|at|@)\s*([\w\s]+(?:University|Institute|College|School|MIT|Caltech|ETH)[\w\s]*)",
            r"([\w\s]+(?:University|Institute|College|School|MIT|Caltech|ETH)[\w\s]*)\s*(?:,\s*)?(?:Ph\.?D\.?|Doctor(?:ate)?)",
        ]
        bs_patterns = [
            r"(?:B\.?S\.?|B\.?A\.?|Bachelor['s]*)\s*(?:in\s+[\w\s]+)?\s*(?:from|,|at|@)\s*([\w\s]+(?:University|Institute|College|School|MIT|Caltech|ETH)[\w\s]*)",
            r"([\w\s]+(?:University|Institute|College|School|MIT|Caltech|ETH)[\w\s]*)\s*(?:,\s*)?(?:B\.?S\.?|B\.?A\.?|Bachelor['s]*)",
        ]

        # Try to find PhD school
        for pattern in phd_patterns:
            match = re.search(pattern, edu_section_text, re.IGNORECASE)
            if match:
                result["grad_school"] = clean_text(match.group(1))
                break

        # Try to find undergrad school
        for pattern in bs_patterns:
            match = re.search(pattern, edu_section_text, re.IGNORECASE)
            if match:
                result["undergrad_school"] = clean_text(match.group(1))
                break

        return result

    def _extract_students(self, soup: BeautifulSoup, page_text: str) -> dict:
        """Extract student/lab member information."""
        result = {}

        # Look for people/team/student sections
        people_keywords = [
            "people", "team", "members", "students", "group",
            "lab members", "advisees", "mentees",
        ]

        people_section = self._get_section_element(soup, people_keywords)
        if not people_section:
            return result

        # Count students/members
        names = []
        section_text = clean_text(people_section.get_text())

        # Look for list items or paragraphs that look like names
        list_items = people_section.find_all(["li", "p", "div", "td"])
        for item in list_items:
            text = clean_text(item.get_text())
            # Heuristic: if it's short and doesn't look like a sentence, it might be a name
            if 2 <= len(text.split()) <= 6 and not text.endswith("."):
                names.append(text)

        if names:
            result["student_count"] = str(len(names))
            result["_student_names"] = names  # For nationality analysis by LLM

        return result

    def _extract_social_links(self, soup: BeautifulSoup) -> dict:
        """Extract social media links."""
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

    def _find_cv_link(self, soup: BeautifulSoup, base_url: str) -> Optional[str]:
        """Find CV/resume link on the page."""
        cv_keywords = ["cv", "curriculum vitae", "resume", "vita"]
        for link in soup.find_all("a", href=True):
            text = clean_text(link.get_text()).lower()
            href = link["href"].lower()
            if any(kw in text for kw in cv_keywords) or \
               any(kw in href for kw in cv_keywords):
                return urljoin(base_url, link["href"])
        return None

    def _extract_research(
        self, soup: BeautifulSoup, page_text: str
    ) -> Optional[str]:
        """Extract research areas/interests."""
        research_keywords = [
            "research", "interest", "focus", "topic", "expertise",
        ]
        text = self._get_section_text(soup, research_keywords)
        if text:
            return text[:500]
        return None

    def _extract_join_date(self, page_text: str) -> Optional[str]:
        """Extract when the professor joined the current institution."""
        patterns = [
            r"joined\s+(?:in\s+)?(\d{4})",
            r"(?:since|from)\s+(\d{4})",
            r"(?:faculty|member)\s+since\s+(\d{4})",
            r"joined\s+[\w\s]+(?:in|,)\s+(\d{4})",
        ]
        for pattern in patterns:
            match = re.search(pattern, page_text, re.IGNORECASE)
            if match:
                return match.group(1)
        return None

    def _get_section_text(
        self, soup: BeautifulSoup, keywords: list[str]
    ) -> Optional[str]:
        """Find a section by heading keywords and return its text content."""
        elem = self._get_section_element(soup, keywords)
        if elem:
            return clean_text(elem.get_text())[:2000]
        return None

    def _get_section_element(
        self, soup: BeautifulSoup, keywords: list[str]
    ) -> Any:
        """Find an HTML section by heading keywords."""
        for heading in soup.find_all(["h1", "h2", "h3", "h4", "h5", "strong"]):
            heading_text = clean_text(heading.get_text()).lower()
            if any(kw in heading_text for kw in keywords):
                # Return the parent container or next sibling content
                parent = heading.find_parent(["div", "section", "article"])
                if parent:
                    return parent
                # Fallback: collect next siblings until next heading
                content = []
                for sibling in heading.find_next_siblings():
                    if sibling.name in ["h1", "h2", "h3", "h4"]:
                        break
                    content.append(sibling)
                if content:
                    # Wrap in a new tag to return
                    from bs4 import Tag
                    wrapper = soup.new_tag("div")
                    for c in content:
                        wrapper.append(c.__copy__() if hasattr(c, "__copy__") else c)
                    return wrapper
        return None

    def _find_relevant_subpages(
        self, soup: BeautifulSoup, base_url: str
    ) -> dict[str, str]:
        """
        Find links to relevant subpages (people, publications, etc.).

        Returns:
            Dict mapping subpage type to URL.
        """
        subpage_keywords = {
            "people": ["people", "team", "members", "group", "lab"],
            "publications": ["publications", "papers", "research"],
        }

        result = {}
        for link in soup.find_all("a", href=True):
            text = clean_text(link.get_text()).lower()
            href = link["href"].lower()

            for page_type, keywords in subpage_keywords.items():
                if page_type not in result:
                    if any(kw in text for kw in keywords) or \
                       any(kw in href for kw in keywords):
                        full_url = urljoin(base_url, link["href"])
                        # Only include if it's on the same domain
                        if urlparse(full_url).netloc == urlparse(base_url).netloc:
                            result[page_type] = full_url

        return result

    def _parse_subpage(self, url: str, page_type: str) -> dict:
        """Parse a subpage for additional information."""
        html = self._fetch_url(url)
        if not html:
            return {}

        soup = BeautifulSoup(html, "lxml")
        result = {}

        if page_type == "people":
            # Extract student names from people page
            students = self._extract_students(soup, clean_text(soup.get_text()))
            result.update(students)

        return result
