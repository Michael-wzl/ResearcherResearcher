"""
HKU (The University of Hong Kong) adapter.

Handles the specific HTML structure of cs.hku.hk staff listing pages
and individual professor profile pages.  HKU Computer Science uses a
heading-sequence layout (h3/h4 with links) for listings and a
structured profile page with clear sections for biography, research
interests, and contact information.
"""

import re
import logging
from typing import Optional
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from collectors.university_adapters import register
from collectors.university_adapters.base_adapter import BaseUniversityAdapter
from collectors.base_collector import BaseCollector
from utils.helpers import clean_text, extract_email

logger = logging.getLogger(__name__)


# Shared HTTP fetcher — reuses BaseCollector's session, rate limiting,
# caching, and retry logic without inheriting the full collector interface.
class _Fetcher(BaseCollector):
    SOURCE_NAME = "university_website"


@register
class HkuAdapter(BaseUniversityAdapter):
    """
    Adapter for The University of Hong Kong (HKU) website.

    Covers domains: cs.hku.hk, www.cs.hku.hk, i.cs.hku.hk, etc.
    """

    DOMAIN_PATTERNS = [".hku.hk"]
    UNIVERSITY_NAME = "The University of Hong Kong"

    def __init__(self):
        super().__init__()
        self._fetcher = _Fetcher()

    # ------------------------------------------------------------------
    # Listing page
    # ------------------------------------------------------------------

    def scrape_listing_page(self, url: str) -> list[dict]:
        """
        Parse an HKU CS-style faculty listing page.

        HKU CS uses consecutive heading tags (h3/h4) where the first
        heading contains a profile link and the professor's name, and the
        next heading is the title (e.g. "Associate Professor").
        """
        html = self._fetcher._fetch_url(url)
        if not html:
            logger.error(f"Failed to fetch HKU listing page: {url}")
            return []

        soup = BeautifulSoup(html, "lxml")
        professors: list[dict] = []

        title_re = re.compile(
            r"\b(?:professor|associate\s+prof|assistant\s+prof|"
            r"senior\s+lecturer|lecturer|instructor|research\s+scientist)\b",
            re.IGNORECASE,
        )

        # Locate the main content area
        main = (
            soup.find("div", id=re.compile(r"content|main|body", re.I))
            or soup.find("main")
            or soup.body
            or soup
        )

        # Collect "name headings" — h3/h4 tags with a link whose next
        # sibling heading looks like a title.
        name_headings = []
        for tag in main.find_all(["h3", "h4"]):
            link = tag.find("a", href=True)
            if not link:
                continue
            link_text = self._clean_text(link.get_text())
            if not link_text or len(link_text) < 2:
                continue
            next_h = tag.find_next_sibling(["h3", "h4"])
            if next_h and title_re.search(self._clean_text(next_h.get_text())):
                name_headings.append(tag)

        for name_h in name_headings:
            link = name_h.find("a", href=True)
            name = self._clean_text(link.get_text())
            # Strip trailing CJK characters (Chinese name appended)
            name = re.sub(r"[\u4e00-\u9fff\u3400-\u4dbf]+$", "", name).strip()
            if not name:
                continue

            profile_url = urljoin(url, link["href"])

            # Next sibling heading = title
            title_h = name_h.find_next_sibling(["h3", "h4"])
            title = self._clean_text(title_h.get_text()) if title_h else ""

            professors.append({
                "name": name,
                "title": title,
                "university": self.UNIVERSITY_NAME,
                "department": self._infer_department(url),
                "_profile_url": profile_url,
            })

        # Fallback: also try standard card-based patterns in case the page
        # uses a different layout for some sections.
        if not professors:
            card_patterns = [
                "faculty-member", "people-card", "person-card", "staff-card",
                "profile-card", "views-row",
            ]
            for pattern in card_patterns:
                cards = main.find_all(
                    ["div", "li", "article"],
                    class_=lambda c: c and pattern in " ".join(c).lower()
                    if isinstance(c, list)
                    else c and pattern in c.lower()
                    if c
                    else False,
                )
                if cards:
                    for card in cards:
                        data = self._extract_card(card, url)
                        if data and data.get("name"):
                            data.setdefault("university", self.UNIVERSITY_NAME)
                            professors.append(data)
                    break

        logger.info(f"HkuAdapter found {len(professors)} professors on {url}")
        return professors

    # ------------------------------------------------------------------
    # Individual professor page
    # ------------------------------------------------------------------

    def scrape_professor_page(self, url: str) -> dict:
        """Parse an individual HKU staff profile page.

        HKU CS profile pages follow a consistent pattern:
        - ``<h1>`` with professor name (may have prefix "Professor")
        - First ``<p>`` sibling: degree + institution + title, e.g.
          "PhD Georgia Institute of Technology Assistant Professor"
        - Second ``<p>`` sibling: "Email: ... Homepage: ..."
        - Subsequent text: biography, research interests, recruitment info
        """
        html = self._fetcher._fetch_url(url)
        if not html:
            logger.error(f"Failed to fetch HKU professor page: {url}")
            return {}

        soup = BeautifulSoup(html, "lxml")
        page_text = clean_text(soup.get_text())
        result: dict = {
            "personal_website": url,
            "university": self.UNIVERSITY_NAME,
        }

        # ------------------------------------------------------------------
        # Name — first h1 heading
        # ------------------------------------------------------------------
        h1 = soup.find("h1")
        if h1:
            name = self._clean_text(h1.get_text())
            # Strip "Professor " prefix that HKU adds to the heading
            name = re.sub(r"^Professor\s+", "", name, flags=re.IGNORECASE).strip()
            # Strip trailing CJK characters (Chinese name appended)
            name = re.sub(r"[\u4e00-\u9fff\u3400-\u4dbf]+$", "", name).strip()
            if name and len(name) < 80:
                result["name"] = name

        # ------------------------------------------------------------------
        # Parse structured <p> siblings after the h1
        # ------------------------------------------------------------------
        info_paragraphs: list[str] = []
        if h1:
            for sib in h1.find_next_siblings("p"):
                text = self._clean_text(sib.get_text())
                if text:
                    info_paragraphs.append(text)
                    # Also check for links (homepage, etc.)
                    for link in sib.find_all("a", href=True):
                        href = link["href"]
                        link_text = self._clean_text(link.get_text())
                        # If the paragraph mentions "Homepage:" and has
                        # a link, capture it.
                        p_host = urlparse(url).netloc
                        link_host = urlparse(href).netloc or ""
                        if (
                            link_host
                            and link_host != p_host
                            and urlparse(href).scheme in ("http", "https")
                        ):
                            # External link in the info paragraph = likely homepage
                            if not result.get("homepage"):
                                result["homepage"] = href

        # --- First info paragraph: degree + institution + title ---
        # Example: "PhD Georgia Institute of Technology Assistant Professor"
        if info_paragraphs:
            first_p = info_paragraphs[0]

            # Extract title (prefer the most specific match)
            title_re = re.compile(
                r"((?:Assistant|Associate|Full|Emeritus|Adjunct|Visiting|"
                r"Distinguished|Senior|Junior)\s+Professor"
                r"|Senior\s+Lecturer|Lecturer|Research\s+Scientist"
                r"|Professor)",
                re.IGNORECASE,
            )
            title_match = title_re.search(first_p)
            if title_match:
                result["title"] = self._clean_text(title_match.group(1))

            # Extract graduate school — text before the title match
            # e.g. "PhD Georgia Institute of Technology" from
            #      "PhD Georgia Institute of Technology Assistant Professor"
            if title_match:
                prefix = first_p[: title_match.start()].strip()
            else:
                prefix = first_p.strip()
            # Remove degree prefix (PhD, Ph.D., MSc, etc.)
            grad_school = re.sub(
                r"^(?:Ph\.?D\.?|D\.?Phil\.?|M\.?S\.?c?\.?|M\.?A\.?|"
                r"B\.?S\.?c?\.?|B\.?A\.?|M\.?D\.?)\s+",
                "", prefix, flags=re.IGNORECASE,
            ).strip()
            if grad_school and len(grad_school) > 3:
                result["graduate_school"] = grad_school

        # --- Second info paragraph: Email + Homepage ---
        # Example: "Email: kachow@cs.hku.hk Homepage: https://khchow.com"
        if len(info_paragraphs) > 1:
            second_p = info_paragraphs[1]
            # Email extraction from "Email: xxx@yyy" pattern
            email_match = re.search(
                r"Email:\s*([\w.+-]+@[\w.-]+\.\w+)", second_p, re.IGNORECASE
            )
            if email_match:
                result["contact_email"] = email_match.group(1)

            # Homepage extraction from "Homepage: <url>" pattern
            hp_match = re.search(
                r"Homepage:\s*(https?://\S+)", second_p, re.IGNORECASE
            )
            if hp_match and not result.get("homepage"):
                result["homepage"] = hp_match.group(1).rstrip(".")

        # Fallback email — only if not yet found, use mailto link.
        # Note: on HKU pages the only mailto link is often the department
        # email (csenq@hku.hk), NOT the professor's email.
        if not result.get("contact_email"):
            mailto = soup.find("a", href=lambda h: h and "mailto:" in h)
            if mailto:
                email = mailto["href"].replace("mailto:", "").split("?")[0].strip()
                # Only use if it looks professor-specific (not generic dept email)
                if email and not email.startswith(("csenq", "info@", "admin@", "enquiry")):
                    result["contact_email"] = email
            else:
                email = extract_email(page_text)
                if email:
                    result["contact_email"] = email

        # ------------------------------------------------------------------
        # Department — infer from URL subdomain
        # ------------------------------------------------------------------
        dept = self._infer_department(url)
        if dept:
            result["department"] = dept

        # ------------------------------------------------------------------
        # Research areas — try labelled sections first, then bio paragraphs
        # ------------------------------------------------------------------
        research_data = self._extract_research_section(soup)
        if research_data:
            result.update(research_data)
        else:
            # Fallback: extract research interest sentences from full text.
            # Look for "research interest" mentions in the page text.
            interest_match = re.search(
                r"(?:research\s+interest[s]?\s+(?:are|include|focus|lie|span)"
                r"|interest[s]?\s+are\s+at\s+the\s+intersection)"
                r"(.*?)(?:\.|$)",
                page_text, re.IGNORECASE | re.DOTALL,
            )
            if interest_match:
                # Grab the full paragraph containing research interests
                # Find the sentence start (capital letter after period)
                start_pos = max(0, page_text.rfind(".", 0, interest_match.start()) + 1)
                # Find the paragraph end (double newline or section break)
                end_pos = page_text.find("\n\n", interest_match.end())
                if end_pos == -1 or end_pos - start_pos > 2000:
                    end_pos = interest_match.end() + 500
                research_text = page_text[start_pos:end_pos].strip()
                if research_text and len(research_text) > 20:
                    result["research_areas"] = research_text[:1000]

        # ------------------------------------------------------------------
        # Accepting students — look for recruitment patterns
        # ------------------------------------------------------------------
        recruit_patterns = [
            r"opening[s]?\s+for\s+(?:Ph\.?D\.?|graduate|research)\s+student",
            r"looking\s+for\s+(?:Ph\.?D\.?|graduate|motivated)\s+student",
            r"recruit(?:ing|ment)\s+(?:Ph\.?D\.?|graduate)\s+student",
            r"(?:Ph\.?D\.?|graduate)\s+(?:position|opening|opportunit)",
            r"interested\s+(?:student|candidate).*(?:please|welcome|contact)",
        ]
        for pat in recruit_patterns:
            if re.search(pat, page_text, re.IGNORECASE):
                result["accepting_students"] = "Yes"
                break

        # ------------------------------------------------------------------
        # Homepage — fallback to _find_personal_homepage if not found above
        # ------------------------------------------------------------------
        if not result.get("homepage"):
            homepage = self._find_personal_homepage(soup, url)
            if homepage:
                result["homepage"] = homepage

        # Social / academic links
        result.update(self._extract_links(soup))

        # CV link
        cv = self._find_cv_link(soup, url)
        if cv:
            result["cv_link"] = cv

        # University location — always Hong Kong for HKU
        result["university_location"] = "Hong Kong"

        # Store raw text for LLM analysis
        result["_raw_page_text"] = page_text[:5000]

        return result

    # ------------------------------------------------------------------
    # Field reliability
    # ------------------------------------------------------------------

    def get_field_reliability(self) -> dict[str, str]:
        return {
            "name": "high",
            "university": "high",
            "university_location": "high",
            "personal_website": "high",
            "contact_email": "high",
            "title": "medium",
            "department": "medium",
            "homepage": "medium",
            "lab": "low",
            "research_areas": "medium",
            "cv_link": "medium",
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _infer_department(url: str) -> str:
        """Guess department from the URL path / subdomain."""
        host = urlparse(url).hostname or ""
        path = urlparse(url).path.lower()

        # Subdomain based: cs.hku.hk → Computer Science
        dept_map = {
            "cs": "Computer Science",
            "ee": "Electrical and Electronic Engineering",
            "math": "Mathematics",
            "stat": "Statistics and Actuarial Science",
            "me": "Mechanical Engineering",
            "phys": "Physics",
            "chem": "Chemistry",
            "biol": "Biological Sciences",
        }
        for prefix, dept_name in dept_map.items():
            if host.startswith(f"{prefix}.") or host.startswith(f"www.{prefix}."):
                return dept_name

        # Path based
        for prefix, dept_name in dept_map.items():
            if f"/{prefix}/" in path:
                return dept_name

        return ""

    def _extract_card(self, card, base_url: str) -> dict:
        """Extract professor data from a card-style listing element."""
        result: dict = {}
        name_elem = card.find(["h2", "h3", "h4", "strong", "b", "a"])
        if name_elem:
            name = self._clean_text(name_elem.get_text())
            name = re.sub(r"[\u4e00-\u9fff\u3400-\u4dbf]+$", "", name).strip()
            if name and len(name) < 100:
                result["name"] = name

        link = card.find("a", href=True)
        if link:
            href = link.get("href", "")
            if href and not href.startswith("#"):
                result["_profile_url"] = urljoin(base_url, href)

        email = extract_email(card.get_text())
        if email:
            result["contact_email"] = email

        return result

    def _extract_research_section(self, soup: BeautifulSoup) -> dict:
        """Extract research interests from labelled sections."""
        result = {}
        keywords = [
            "research interest", "research area", "research focus",
            "area of interest", "expertise",
        ]
        for heading in soup.find_all(["h2", "h3", "h4", "h5", "strong", "b"]):
            text = self._clean_text(heading.get_text()).lower()
            if any(kw in text for kw in keywords):
                sibling = heading.find_next_sibling(["p", "ul", "div", "span"])
                if sibling:
                    areas = self._clean_text(sibling.get_text())[:500]
                    if areas:
                        result["research_areas"] = areas
                break
        return result

    def _find_personal_homepage(
        self, soup: BeautifulSoup, page_url: str
    ) -> Optional[str]:
        """Find the professor's personal homepage link on the staff page."""
        labels = [
            "homepage", "home page", "personal website", "personal page",
            "personal", "website", "visit website",
        ]
        page_host = urlparse(page_url).netloc

        for link in soup.find_all("a", href=True):
            link_text = self._clean_text(link.get_text()).lower()
            # Check both the link text AND the surrounding/parent text
            parent_text = ""
            if link.parent:
                parent_text = self._clean_text(link.parent.get_text()).lower()

            if any(lbl in link_text for lbl in labels) or any(
                lbl in parent_text for lbl in labels
            ):
                href = urljoin(page_url, link["href"])
                p = urlparse(href)
                if p.scheme in ("http", "https") and p.netloc:
                    if p.netloc != page_host or re.search(r"/~[\w\-]+", p.path):
                        return href

        # Fallback: look for ~username links
        for link in soup.find_all("a", href=True):
            href = urljoin(page_url, link["href"])
            if re.search(r"/~[\w\-]+", urlparse(href).path):
                return href

        return None

    def _extract_links(self, soup: BeautifulSoup) -> dict:
        """Extract social media and academic profile links."""
        result = {}
        for link in soup.find_all("a", href=True):
            href = link["href"].lower()
            if "linkedin.com" in href:
                result["linkedin_url"] = link["href"]
            elif "twitter.com" in href or "x.com" in href:
                result["twitter_url"] = link["href"]
            elif "researchgate.net" in href:
                result["researchgate_url"] = link["href"]
            elif "scholar.google" in href:
                result["google_scholar_url"] = link["href"]
        return result

    @staticmethod
    def _find_cv_link(soup: BeautifulSoup, base_url: str) -> Optional[str]:
        """Find a CV / curriculum vitae link."""
        cv_keywords = ["cv", "curriculum vitae", "resume", "vita"]
        for link in soup.find_all("a", href=True):
            text = clean_text(link.get_text()).lower()
            href = link["href"].lower()
            if any(kw in text for kw in cv_keywords) or any(
                kw in href for kw in cv_keywords
            ):
                return urljoin(base_url, link["href"])
        return None
