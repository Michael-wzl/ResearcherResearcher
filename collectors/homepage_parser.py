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
from utils.helpers import normalize_professor_name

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
            url: The professor's homepage URL — may be either a personal
                 homepage or a university staff-profile page.

        Returns:
            Dictionary with extracted data fields.
        """
        html = self._fetch_url(url)
        if not html:
            logger.error(f"Failed to fetch homepage: {url}")
            return {}

        soup = BeautifulSoup(html, "lxml")

        # Detect whether the given URL is a university staff/people profile
        # page.  If so, try to extract the professor's *personal* homepage link
        # that is typically embedded as "Homepage: <link>" on the staff page.
        personal_hp = self._extract_personal_homepage_link(soup, url)

        if personal_hp:
            # Input URL is a staff/profile page; personal homepage was found.
            result = {
                "homepage": personal_hp,        # Personal Homepage
                "personal_website": url,         # Staff Website
            }
            logger.info(
                f"Found personal homepage {personal_hp!r} on staff page {url!r}"
            )
            # Also try to extract the university name from the staff page itself.
            # This is more reliable than letting research_professor fall back to
            # Semantic Scholar affiliations (which may show a PhD institution).
            uni_from_page = self._extract_university_from_staff_page(soup, url)
            if uni_from_page:
                result["university"] = uni_from_page
                logger.info(f"Extracted university from staff page: {uni_from_page!r}")
        else:
            # Treat the given URL as the personal homepage itself.
            result = {"homepage": url}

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

        # Lab / research group name
        lab = self._extract_lab_info(soup, page_text)
        if lab:
            result["lab"] = lab

        # Academic interest (detailed description)
        academic_interest = self._extract_academic_interest(soup, page_text)
        if academic_interest:
            result["academic_interest"] = academic_interest

        # University location (extracted from page footer / address block)
        location = self._extract_university_location(soup, page_text)
        if location:
            result["university_location"] = location

        # Store raw text for LLM analysis
        result["_raw_page_text"] = page_text[:5000]

        # Try to extract a name from the homepage itself (title / h1 / h2)
        try:
            name_candidate = self._extract_name_from_homepage(soup, page_text)
            if name_candidate:
                # normalize before storing
                result["name"] = normalize_professor_name(name_candidate)
        except Exception:
            logger.debug("Name extraction from homepage failed", exc_info=True)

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
            href_raw = mailto.get("href", "")
            return str(href_raw).replace("mailto:", "").split("?")[0].strip()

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
            href_raw = link.get("href", "")
            href = str(href_raw)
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

        # Prefer explicit CV text
        for link in soup.find_all("a", href=True):
            text = clean_text(link.get_text()).lower()
            href_raw = link.get("href", "")
            href = str(href_raw).lower()
            if any(kw in text for kw in cv_keywords):
                if not looks_like_paper(href, text):
                    return urljoin(base_url, str(href_raw))

        # Fallback: accept URL that contains cv keywords but filter papers
        for link in soup.find_all("a", href=True):
            text = clean_text(link.get_text()).lower()
            href_raw = link.get("href", "")
            href = str(href_raw).lower()
            if any(kw in href for kw in cv_keywords):
                if not looks_like_paper(href, text):
                    return urljoin(base_url, str(href_raw))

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
            href_raw = link.get("href", "")
            href = str(href_raw).lower()

            for page_type, keywords in subpage_keywords.items():
                if page_type not in result:
                    if any(kw in text for kw in keywords) or \
                       any(kw in href for kw in keywords):
                        full_url = urljoin(base_url, str(link.get("href", "")))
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

    def _extract_academic_interest(
        self, soup: BeautifulSoup, page_text: str
    ) -> Optional[str]:
        """
        Extract a detailed academic interest / research statement from the page.
        This is distinct from research_areas (keywords); it is a prose description.
        """
        interest_keywords = [
            "research statement", "research interest", "research overview",
            "about my research", "my research", "current research",
        ]

        # Look for dedicated section first
        text = self._get_section_text(soup, interest_keywords)
        if text and len(text) > 30:
            return text[:600]

        # Fallback: first substantial paragraph that is not navigation/footer
        for para in soup.find_all("p"):
            para_text = clean_text(para.get_text())
            # Must look like a real description (at least 40 words)
            if len(para_text.split()) >= 40:
                return para_text[:600]

        return None

    def _extract_university_location(
        self, soup: BeautifulSoup, page_text: str
    ) -> Optional[str]:
        """
        Try to extract the city/state/country of the university from the page,
        typically found in footer address blocks or contact sections.
        """
        import re

        # Priority 1: <address> tags
        for addr in soup.find_all("address"):
            addr_text = clean_text(addr.get_text())
            if addr_text:
                # Return first line that looks like a location
                for line in addr_text.split("\n"):
                    line = line.strip()
                    if re.search(r"\b[A-Z]{2}\b|\d{5}|USA|UK|Canada|Germany|France|China|Australia|Japan|Singapore", line):
                        return line[:120]

        # Priority 2: footer content
        footer = soup.find("footer")
        if footer:
            footer_text = clean_text(footer.get_text())
            # Look for patterns like "Cambridge, MA 02139" or "Palo Alto, California"
            loc_pattern = re.search(
                r"([A-Z][a-zA-Z\s]+,\s*[A-Z]{2}(?:\s+\d{5})?|[A-Z][a-zA-Z\s]+,\s*[A-Z][a-zA-Z\s]+(?:,\s*(?:USA|US|UK|Canada|Germany|France|China|Australia|Japan|Singapore|Switzerland|Netherlands|Sweden|Denmark|Norway|Finland|Italy|Spain|India|Brazil|Israel|Austria|Taiwan|Hong Kong))?)",
                footer_text,
            )
            if loc_pattern:
                return loc_pattern.group(1).strip()

        # Priority 3: regex over full page text
        country_list = (
            "USA|United States|UK|United Kingdom|Canada|China|Germany|France|"
            "Australia|Japan|South Korea|Korea|Singapore|Switzerland|Netherlands|"
            "Sweden|Denmark|Norway|Finland|Italy|Spain|India|Brazil|Israel|"
            "Austria|Belgium|Taiwan|Hong Kong"
        )
        pattern = re.compile(
            rf"([A-Z][a-zA-Z\s]{{2,30}},\s*[A-Z][a-zA-Z\s]{{2,25}}(?:,\s*(?:{country_list}))?)"
        )
        match = pattern.search(page_text)
        if match:
            candidate = match.group(1).strip()
            # Sanity check: shouldn't look like a name or title
            if len(candidate) < 80:
                return candidate

        return None

    def _extract_name_from_homepage(self, soup: BeautifulSoup, page_text: str) -> Optional[str]:
        """Try to extract the professor's name from homepage <h1>/<h2> or <title>.

        Heuristics:
        - Prefer <h1> then <h2>, then <title>.
        - Split on separators like '-', '|', '—' and pick the fragment that looks like a person name.
        - Reject fragments that contain site-wide keywords like 'lab', 'research', 'department', 'university', 'group', 'homepage', 'cv'.
        - Require a fragment to have 2-5 words and at least one alphabetic character.
        """
        def looks_like_person_name(s: str) -> bool:
            if not s or len(s.strip()) == 0:
                return False
            s = s.strip()
            low = s.lower()
            reject_kw = [
                "lab", "research", "group", "department", "university",
                "faculty", "school", "cv", "curriculum", "publications",
                "students", "homepage", "home page", "profile", "people",
            ]
            if any(kw in low for kw in reject_kw):
                return False
            words = [w for w in re.split(r"\s+", s) if w]
            if not (2 <= len(words) <= 6):
                return False
            # must contain at least one alphabetic character and not be an all-capital site label
            if not re.search(r"[A-Za-z]", s):
                return False
            return True

        # Priority: h1, h2
        for tag in ("h1", "h2"):
            el = soup.find(tag)
            if el:
                text = clean_text(el.get_text())
                # split by separators
                for frag in re.split(r"[-|—|–|\|·]", text):
                    frag = frag.strip()
                    if looks_like_person_name(frag):
                        return frag

        # Next: <title>
        title_tag = soup.find("title")
        if title_tag:
            title_text = clean_text(title_tag.get_text())
            # Often title is "Name - Dept ..." or "Name | University"
            for frag in re.split(r"[-|—|–|\|·]", title_text):
                frag = frag.strip()
                if looks_like_person_name(frag):
                    return frag

        # As a last resort, search for patterns like 'Last, First' anywhere in the page (short)
        m = re.search(r"([A-Z][A-Za-z\-']{1,40},\s*[A-Z][A-Za-z\-'.\s]{1,40})", page_text)
        if m:
            candidate = clean_text(m.group(1))
            if looks_like_person_name(candidate):
                return candidate

        return None

    def _extract_university_from_staff_page(
        self, soup: BeautifulSoup, page_url: str
    ) -> Optional[str]:
        """
        Try to extract the university/institution name from a staff profile page.

        Strategies (in order of preference):
        1. Look for a <title> tag containing a known university pattern.
        2. Look for a prominent heading (h1/h2) that contains "University", "Institute", etc.
        3. Match the hostname against a known mapping of domain → university name.
        """
        # Strategy 1 & 2: scrape the page for university name in title / headings
        uni_re = re.compile(
            r'\b((?:University|Institute|College|School)\s+of\s+[\w\s]+|'
            r'[\w\s]+(?:University|Institute|College|Universit[ée]|Université))\b',
            re.IGNORECASE,
        )

        for tag in [soup.find("title")] + soup.find_all(["h1", "h2"]):
            if not tag:
                continue
            text = clean_text(tag.get_text())
            m = uni_re.search(text)
            if m:
                candidate = m.group(0).strip()
                # Reject very generic fragments that aren't specific university names
                if len(candidate) > 8 and candidate.lower() not in (
                    "university", "institute", "college", "school of computing"
                ):
                    return candidate

        # Strategy 3: hostname → known university name lookup
        hostname = urlparse(page_url).hostname or ""
        _domain_map = {
            "hku.hk": "The University of Hong Kong",
            "cuhk.edu.hk": "The Chinese University of Hong Kong",
            "ust.hk": "The Hong Kong University of Science and Technology",
            "polyu.edu.hk": "The Hong Kong Polytechnic University",
            "cityu.edu.hk": "City University of Hong Kong",
            "stanford.edu": "Stanford University",
            "mit.edu": "Massachusetts Institute of Technology",
            "harvard.edu": "Harvard University",
            "berkeley.edu": "University of California, Berkeley",
            "ox.ac.uk": "University of Oxford",
            "cam.ac.uk": "University of Cambridge",
            "columbia.edu": "Columbia University",
            "princeton.edu": "Princeton University",
            "yale.edu": "Yale University",
            "cornell.edu": "Cornell University",
            "cmu.edu": "Carnegie Mellon University",
            "nyu.edu": "New York University",
            "ucsd.edu": "University of California, San Diego",
            "ucla.edu": "University of California, Los Angeles",
            "gatech.edu": "Georgia Institute of Technology",
            "ethz.ch": "ETH Zurich",
            "epfl.ch": "EPFL",
            "tsinghua.edu.cn": "Tsinghua University",
            "pku.edu.cn": "Peking University",
            "nus.edu.sg": "National University of Singapore",
            "ntu.edu.sg": "Nanyang Technological University",
        }
        # Try progressively shorter domain suffixes (e.g. cs.hku.hk -> hku.hk)
        parts = hostname.split(".")
        for i in range(len(parts)):
            suffix = ".".join(parts[i:])
            if suffix in _domain_map:
                return _domain_map[suffix]

        return None

    def _extract_personal_homepage_link(
        self, soup: BeautifulSoup, page_url: str
    ) -> Optional[str]:
        """
        Given a BeautifulSoup of a potentially university-managed staff/people
        profile page, look for a link labelled "Homepage" (or similar) that
        points to the professor's *own* personal website on a different domain.

        Returns the personal homepage URL if found, otherwise None.
        """
        page_host = urlparse(page_url).hostname or ""

        # Strategy 1: look for <a> whose link text or a nearby label says
        # "Homepage" / "Personal Website" / "Personal Page" etc.
        homepage_label_re = re.compile(
            r'\bhomepage\b|\bpersonal\s+(web\s*)?site\b|\bpersonal\s+page\b|\bmy\s+page\b',
            re.IGNORECASE,
        )

        # Check every <a> tag whose surrounding text contains a homepage label
        for a in soup.find_all("a", href=True):
            href_raw = a.get("href", "")
            href = str(href_raw).strip()
            if not href.startswith("http"):
                continue
            link_host = urlparse(href).hostname or ""
            # Must point to a *different* domain (not the university's own site)
            if link_host == page_host:
                continue

            link_text = a.get_text(strip=True)
            # Check the link text itself
            if homepage_label_re.search(link_text):
                logger.debug(f"Personal homepage from link text: {href!r}")
                return href

            # Check the text immediately before the <a> tag (a sibling text node
            # or the text of the parent element up to this <a>)
            parent = a.parent
            if parent:
                parent_text = parent.get_text()
                # Find what comes just before the href text in the parent
                idx = parent_text.find(link_text)
                prefix = parent_text[:idx] if idx > 0 else ""
                # Look at the last 40 chars of the prefix for a label
                if homepage_label_re.search(prefix[-40:]):
                    logger.debug(f"Personal homepage from label prefix: {href!r}")
                    return href

        # Strategy 2: look for text pattern "Homepage: <url>" or "Homepage: <a>"
        # in the raw HTML (handles cases where the URL itself is the link text)
        for p in soup.find_all(["p", "div", "li", "td", "span"]):
            text = p.get_text()
            if not homepage_label_re.search(text):
                continue
            # Extract URL from the element
            for a in p.find_all("a", href=True):
                href_raw = a.get("href", "")
                href = str(href_raw).strip()
                if href.startswith("http"):
                    link_host = urlparse(href).hostname or ""
                    if link_host != page_host:
                        logger.debug(f"Personal homepage from block scan: {href!r}")
                        return href
            # Also try regex on raw text (for plain-text URLs)
            url_match = re.search(r'https?://[^\s,;>"\']+', text)
            if url_match:
                found = url_match.group(0).rstrip(')')
                if urlparse(found).hostname != page_host:
                    return found

        return None

    def _extract_lab_info(
        self, soup: BeautifulSoup, page_text: str
    ) -> Optional[str]:
        """Extract lab/research group name from the page."""
        import re

        lab_keywords = [
            "lab", "laboratory", "research group", "research lab",
            "research center", "centre",
        ]

        # Check headings first
        for heading in soup.find_all(["h1", "h2", "h3", "h4"]):
            heading_text = clean_text(heading.get_text()).lower()
            if any(kw in heading_text for kw in lab_keywords):
                return clean_text(heading.get_text())

        # Check page title tag
        title_tag = soup.find("title")
        if title_tag:
            title_text = clean_text(title_tag.get_text())
            if any(kw in title_text.lower() for kw in lab_keywords):
                return title_text

        # Regex over page text for named lab patterns
        lab_pattern = re.search(
            r"([A-Z][\w\s]{2,40}(?:Lab(?:oratory)?|Research Group|Research Lab|Research Center|Centre|Institute|Team))",
            page_text,
        )
        if lab_pattern:
            lab = lab_pattern.group(1).strip()
            # Reject results that look like nav-menu artifacts:
            # - two words glued together without a space (e.g. "ResearchResearch Group")
            # - starts with a repeated word (nav items often concatenate like "Research" + "Research Groups")
            # - contains no lowercase letters (all-caps or title-only nav labels)
            _has_lower = any(c.islower() for c in lab)
            _glued = bool(re.search(r'[a-z][A-Z]', lab))  # camelCase boundary = two nav items merged
            _repeated_word = bool(re.match(r'(\w+)\1', lab))  # e.g. ResearchResearch
            if len(lab) < 100 and _has_lower and not _glued and not _repeated_word:
                return lab

        return None
