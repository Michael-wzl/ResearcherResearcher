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

        # Try to extract university location from page footer / address
        location = self._extract_university_location(soup, page_text)
        if location:
            result["university_location"] = location

        # Try to find the professor's personal Homepage link on the university page.
        # e.g. a university profile page like https://www.cs.hku.hk/.../pun often
        # contains a "Homepage" link pointing to the professor's own personal site
        # (https://i.cs.hku.hk/~pun/).
        # - The *current page URL* is the Staff Website (personal_website).
        # - The *discovered link* is the Personal Homepage (homepage).
        result["personal_website"] = url  # this page IS the staff website
        homepage = self._extract_homepage_link(soup, url)
        if homepage:
            result["homepage"] = homepage
            logger.info(f"Found personal homepage on staff page: {homepage}")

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

        # Pattern 4: Flat heading sequence (e.g. cs.hku.hk style)
        # Some pages use consecutive h3/h4 tags where the first heading is the
        # professor name (contains a link) and the next heading is the title.
        # There is no enclosing card div; professors are just flat siblings.
        # We group them into synthetic wrapper dicts for _extract_from_element.
        if not elements:
            elements = self._find_heading_sequence_elements(soup, base_url)

        return elements

    def _find_heading_sequence_elements(
        self, soup: BeautifulSoup, base_url: str
    ) -> list:
        """
        Handle pages where professors are listed as sequences of consecutive
        heading tags (h3/h4) without a wrapper container, e.g.:
            <h4><a href="/profile/alice">Alice Smith</a></h4>
            <h4>Associate Professor</h4>
            <p>Room 101 ...</p>
            <h4><a href="/profile/bob">Bob Lee</a></h4>
            <h4>Professor</h4>

        We identify headings that contain a profile-like link and collect the
        heading plus its immediately following siblings until the next name-heading.
        Returns a list of BeautifulSoup Tag objects (the name-heading itself),
        carrying a custom attribute '_siblings_text' that _extract_from_element
        can use.  We also monkey-patch a synthetic .get_text() so the existing
        extractor gets the right combined text.
        """
        from bs4 import NavigableString, Tag

        title_patterns = re.compile(
            r"\b(?:professor|associate\s+prof|assistant\s+prof|"
            r"senior\s+lecturer|lecturer|instructor|research\s+scientist)\b",
            re.IGNORECASE,
        )

        # Collect all h3/h4 tags at the page level (direct children of body or
        # a main content div to avoid nav/footer noise)
        candidate_headings = []
        # Prefer a known main content container
        main_containers = soup.find_all(
            ["div", "section", "main", "article"],
            id=re.compile(r"content|main|body|staff|people|faculty", re.IGNORECASE),
        )
        if not main_containers:
            main_containers = [soup.body or soup]

        for container in main_containers:
            for tag in container.find_all(["h3", "h4"]):
                # Must contain a link (the name heading)
                link = tag.find("a", href=True)
                if not link:
                    continue
                href = str(link.get("href", ""))
                # Skip empty anchors (icon-only links like <a href="/same/url"></a>)
                link_text = clean_text(link.get_text())
                if not link_text or len(link_text) < 2:
                    continue
                # The next sibling heading should look like a title
                next_h = tag.find_next_sibling(["h3", "h4"])
                if next_h:
                    next_text = clean_text(next_h.get_text())
                    if title_patterns.search(next_text):
                        candidate_headings.append(tag)

        if not candidate_headings:
            return []

        # Build synthetic wrapper elements
        wrappers = []
        for name_h in candidate_headings:
            # Gather siblings until the next name-heading
            group_tags = [name_h]
            sib = name_h.next_sibling
            while sib:
                if isinstance(sib, Tag):
                    if sib in candidate_headings:
                        break
                    if sib.name in ("h3", "h4") and sib.find("a", href=True):
                        break
                    group_tags.append(sib)
                sib = sib.next_sibling

            # Build a synthetic soup element containing all group tags
            wrapper = soup.new_tag("div")
            for t in group_tags:
                wrapper.append(t.__copy__() if hasattr(t, "__copy__") else t)
            wrappers.append(wrapper)

        return wrappers

    def _extract_from_element(self, elem, base_url: str) -> dict:
        """Extract professor info from a single HTML element."""
        result = {}

        # Extract name (usually in a heading or strong link)
        name_elem = elem.find(["h2", "h3", "h4", "strong", "b", "a"])
        if name_elem:
            name = clean_text(name_elem.get_text())
            # Filter out obviously non-name content
            if name and len(name) < 100 and not name.startswith("http"):
                # Strip trailing CJK characters that some university sites append
                # as the Chinese name (e.g. "Chan, Hubert T.H.陳子康")
                name = re.sub(r"[\u4e00-\u9fff\u3400-\u4dbf]+$", "", name).strip()
                if name:
                    result["name"] = name

        # Extract link to profile page
        link = elem.find("a", href=True)
        if link:
            href = link.get("href", "")
            if href and not href.startswith("#"):
                result["_profile_url"] = urljoin(base_url, href)

        # Also try to find a dedicated Homepage / personal website link inside
        # the element (some listing pages embed it alongside the profile link).
        homepage_labels = [
            "homepage", "home page", "personal website", "personal page",
            "personal home", "lab website", "lab page", "my website",
        ]
        for a in elem.find_all("a", href=True):
            a_text = clean_text(a.get_text()).lower()
            if any(lbl in a_text for lbl in homepage_labels):
                full = urljoin(base_url, str(a.get("href", "")))
                if full.startswith("http"):
                    result["homepage"] = full
                    break

        # Extract email
        email = extract_email(elem.get_text())
        if email:
            result["contact_email"] = email

        # Extract title
        # Use a pattern that does NOT require a word boundary before the modifier
        # because some pages concatenate CJK characters directly before the title
        # (e.g. "Chan, Hubert T.H.陳子康Associate Professor").
        text = clean_text(elem.get_text())
        title_patterns = [
            r"((?:Assistant|Associate|Full|Emeritus|Adjunct|Visiting|Senior|Junior)\s+Professor|Professor)",
            r"(Senior\s+Lecturer|Assistant\s+Lecturer|Lecturer|Instructor|Research\s+Scientist|Postdoc)",
        ]
        for pattern in title_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                result["title"] = clean_text(match.group(1))
                break

        return result

    def _extract_homepage_link(
        self, soup: BeautifulSoup, page_url: str
    ) -> Optional[str]:
        """
        Look for a professor's *personal* homepage link on a university faculty
        profile page.

        Strategies (in priority order):
        1. Link text / title / aria-label matches known "homepage" labels.
        2. href contains a ~username path (e.g. /~hubert, ~htchan).
        3. href points to a personal-looking subdomain on the same university
           domain (e.g. i.cs.hku.hk, pages.cs.hku.hk, hubert.cs.hku.hk).

        We always skip the page's own URL to avoid returning the university
        profile as the "personal" homepage.
        """
        homepage_labels = [
            "homepage", "home page", "personal website", "personal page",
            "personal home", "lab website", "lab page", "research page",
            "faculty page", "my website", "my home", "visit website",
            "personal", "website",
        ]
        page_parsed = urlparse(page_url)
        page_host = page_parsed.netloc
        # Extract base university domain (last two parts, e.g. hku.hk)
        host_parts = page_host.split(".")
        base_domain = ".".join(host_parts[-2:]) if len(host_parts) >= 2 else page_host

        def _is_personal(full_url: str) -> bool:
            """Return True if the URL looks like a personal homepage."""
            p = urlparse(full_url)
            if p.scheme not in ("http", "https") or not p.netloc:
                return False
            # Skip if it's exactly the same URL as the profile page
            if full_url.rstrip("/") == page_url.rstrip("/"):
                return False
            path = p.path
            # ~username path is a strong signal
            if re.search(r"/~[\w\-]+", path):
                return True
            return False

        def _is_personal_subdomain(full_url: str) -> bool:
            """
            Detect URLs on a personal/lab subdomain of the same university.
            e.g. i.cs.hku.hk, pages.cs.hku.hk, cs2.hku.hk, hubert.cs.hku.hk
            """
            p = urlparse(full_url)
            if p.scheme not in ("http", "https") or not p.netloc:
                return False
            netloc = p.netloc
            # Must share the base university domain
            if not netloc.endswith(base_domain):
                return False
            # Must be a *different* host from the profile page
            if netloc == page_host:
                return False
            # Skip obvious non-personal subdomains (www, mail, library, lms…)
            skip_prefixes = (
                "www", "mail", "lib", "library", "lms", "moodle",
                "learn", "elearn", "sis", "portal", "ftp", "vpn",
                "news", "hr", "finance", "registry", "support",
            )
            subdomain_prefix = netloc[: len(netloc) - len(base_domain) - 1]
            if any(subdomain_prefix == s or subdomain_prefix.startswith(s + ".")
                   for s in skip_prefixes):
                return False
            return True

        candidates: list[str] = []  # ordered by priority

        for link in soup.find_all("a", href=True):
            href = str(link.get("href", ""))
            link_text = clean_text(link.get_text()).lower()
            full = urljoin(page_url, href)

            # Priority 1 – labelled as homepage
            matched_label = any(label in link_text for label in homepage_labels)
            if not matched_label:
                for attr in ("title", "aria-label"):
                    if any(label in (link.get(attr) or "").lower()
                           for label in homepage_labels):
                        matched_label = True
                        break
            if matched_label:
                p = urlparse(full)
                if p.scheme in ("http", "https") and p.netloc:
                    # Prefer a different host; same host with ~username is also ok
                    if p.netloc != page_host or _is_personal(full):
                        return full  # highest confidence – return immediately

            # Priority 2 – ~username path
            if _is_personal(full):
                candidates.insert(0, full)  # prepend (higher priority)

            # Priority 3 – personal-looking subdomain
            elif _is_personal_subdomain(full):
                candidates.append(full)

        # Return the highest-priority candidate found
        if candidates:
            return candidates[0]

        return None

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
        # common indicators that a PDF is a paper or unrelated publication
        paper_indicators = [
            "openaccess.thecvf", "cvpr", "iccv", "eccv", "wacv",
            "/paper", "/papers/", "/publication", "/publications/", "doi.org",
            "arxiv", "proceedings", "journal",
        ]

        def looks_like_paper(href_text: str, visible_text: str) -> bool:
            for p in paper_indicators:
                if p in href_text or p in visible_text:
                    return True
            return False

        # Prefer links whose visible text explicitly mentions CV/Resume
        for link in soup.find_all("a", href=True):
            text = clean_text(link.get_text()).lower()
            href_raw = link.get("href", "")
            href = str(href_raw).lower()
            if any(kw in text for kw in cv_keywords):
                # avoid selecting conference/paper PDFs that happen to include 'cv' in URL
                if not looks_like_paper(href, text):
                    return urljoin(base_url, str(href_raw))

        # Next, accept links where the URL/path contains cv keywords but filter obvious papers
        for link in soup.find_all("a", href=True):
            text = clean_text(link.get_text()).lower()
            href_raw = link.get("href", "")
            href = str(href_raw).lower()
            if any(kw in href for kw in cv_keywords):
                if not looks_like_paper(href, text):
                    return urljoin(base_url, str(href_raw))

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

    def _extract_university_location(
        self, soup: BeautifulSoup, page_text: str
    ) -> Optional[str]:
        """
        Extract the city/state/country of the university from footer or address blocks.
        """
        import re

        # Priority 1: <address> tag
        for addr in soup.find_all("address"):
            addr_text = clean_text(addr.get_text())
            for line in addr_text.split("\n"):
                line = line.strip()
                if re.search(
                    r"\b[A-Z]{2}\b|\d{5}|USA|UK|Canada|Germany|France|China|"
                    r"Australia|Japan|Singapore|Switzerland|Netherlands|Sweden|"
                    r"Denmark|Norway|Finland|Italy|Spain|India|Brazil|Israel|"
                    r"Austria|Taiwan|Hong Kong",
                    line,
                ):
                    return line[:120]

        # Priority 2: footer
        footer = soup.find("footer")
        if footer:
            footer_text = clean_text(footer.get_text())
            loc_pattern = re.search(
                r"([A-Z][a-zA-Z\s]+,\s*[A-Z]{2}(?:\s+\d{5})?|"
                r"[A-Z][a-zA-Z\s]+,\s*[A-Z][a-zA-Z\s]+(?:,\s*(?:"
                r"USA|US|UK|Canada|Germany|France|China|Australia|Japan|"
                r"Singapore|Switzerland|Netherlands|Sweden|Denmark|Norway|"
                r"Finland|Italy|Spain|India|Brazil|Israel|Austria|Taiwan|Hong Kong))?)",
                footer_text,
            )
            if loc_pattern:
                return loc_pattern.group(1).strip()

        # Priority 3: scan full page text
        country_list = (
            r"USA|United States|UK|United Kingdom|Canada|China|Germany|France|"
            r"Australia|Japan|South Korea|Korea|Singapore|Switzerland|"
            r"Netherlands|Sweden|Denmark|Norway|Finland|Italy|Spain|India|"
            r"Brazil|Israel|Austria|Belgium|Taiwan|Hong Kong"
        )
        match = re.search(
            rf"([A-Z][a-zA-Z\s]{{2,30}},\s*[A-Z][a-zA-Z\s]{{2,25}}"
            rf"(?:,\s*(?:{country_list}))?)",
            page_text,
        )
        if match:
            candidate = match.group(1).strip()
            if len(candidate) < 80:
                return candidate

        return None
