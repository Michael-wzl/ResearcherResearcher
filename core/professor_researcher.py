"""
Professor Researcher - Main orchestrator module.
Coordinates all collectors, LLM, and data management to research professors
and generate cold email strategies.
"""

import json
import logging
import re
from typing import Optional
from urllib.parse import urlparse

from llm.llm_client import LLMClient
from llm.prompts import (
    SYSTEM_PROMPT_RESEARCHER,
    SYSTEM_PROMPT_PARSER,
    EXTRACT_PROFESSOR_INFO,
    EXTRACT_AND_VALIDATE_PROFESSOR_INFO,
    EXTRACT_STUDENT_NATIONALITIES,
    ANALYZE_RESEARCH_AREAS,
    ANALYZE_RESEARCH_OVERLAP,
    GENERATE_COLD_EMAIL,
    GENERATE_EMAIL_KEY_POINTS,
    ASSESS_DATA_CONFIDENCE,
)
from collectors.semantic_scholar_collector import SemanticScholarCollector
from collectors.google_scholar_collector import GoogleScholarCollector
from collectors.university_scraper import UniversityScraper
from collectors.homepage_parser import HomepageParser
from collectors.web_search_collector import WebSearchCollector
from core.data_manager import DataManager
from core.resume_parser import ResumeParser
from utils.helpers import get_current_timestamp

logger = logging.getLogger(__name__)


class ProfessorResearcher:
    """
    Main orchestrator that coordinates data collection from multiple sources,
    LLM analysis, and data management for researching professors.
    """

    def __init__(self, data_manager: DataManager, llm_client: Optional[LLMClient] = None):
        """
        Initialize the professor researcher.

        Args:
            data_manager: Data manager for the current user.
            llm_client: Optional LLM client for AI-powered analysis.
        """
        self.data_manager = data_manager
        self.llm_client = llm_client or LLMClient()

        # Initialize collectors
        self.semantic_scholar = SemanticScholarCollector()
        self.google_scholar = GoogleScholarCollector()
        self.university_scraper = UniversityScraper()
        self.homepage_parser = HomepageParser()
        self.web_search = WebSearchCollector()

        # Resume parser
        self.resume_parser = ResumeParser(self.llm_client)

    def research_professor(
        self,
        name: str,
        university: str = "",
        department: str = "",
        homepage_url: str = "",
        additional_info: str = "",
        resume_data: Optional[dict] = None,
        output_language: str = "English",
        progress_callback=None,
        record_id: Optional[int] = None,
    ) -> dict:
        """
        Research a professor by collecting data from multiple sources and
        generating analysis.

        Args:
            name: Professor's name.
            university: University/institution name.
            department: Department name.
            homepage_url: Professor's homepage URL (if known).
            additional_info: Any additional context.
            resume_data: Parsed student resume data (for matching).
            output_language: Language for generated content.
            progress_callback: Optional callback for progress updates.

        Returns:
            Complete professor data dictionary.
        """
        logger.info(f"Researching professor: {name} at {university}")
        # Pre-normalize the name so searches use the clean version
        from utils.helpers import normalize_professor_name as _norm_name
        name = _norm_name(name) or name
        # Sanitize: if university looks like a URL (e.g. was accidentally set to
        # a staff page URL or hostname), clear it so we don't pollute searches.
        if university and (university.startswith("http") or "/" in university or university.startswith("www.")):
            logger.warning(
                f"Ignoring invalid university value that looks like a URL: {university!r}"
            )
            university = ""
        record = {"name": name, "university": university, "department": department}
        data_sources = []

        # If a homepage URL was provided explicitly, store it right away
        if homepage_url and homepage_url != "N/A":
            record["homepage"] = homepage_url

        # Progress numbering helper: each call increments a step counter and
        # prefixes the message with the current step number. We intentionally
        # omit any hardcoded total because the exact number of messages varies
        # depending on which branches of the workflow are executed (staff page
        # present, personal homepage, scholar successes, etc.). Displaying a
        # misleading total such as "1/10" when only five steps occur would
        # confuse the user.  Simply showing "1" (or "Step 1") gives a clear
        # indication of forward motion without promising an arbitrary endpoint.
        step_counter = {"count": 0}

        def update_progress(msg: str):
            step_counter["count"] += 1
            numbered = f"{step_counter['count']} {msg}"
            if progress_callback:
                progress_callback(numbered)
            logger.info(numbered)

        # Step 1: Semantic Scholar (fast, reliable API)
        update_progress(f"Searching Semantic Scholar for {name}...")
        # Fields that were explicitly supplied by the caller are authoritative;
        # never let Semantic Scholar overwrite them.
        # In particular, "university" from S2 affiliations may reflect a PhD
        # institution rather than the professor's current employer.
        _protected_fields = {k for k in ("university", "department") if record.get(k)}
        try:
            s2_data = self.semantic_scholar.collect_professor_data(name, university)
            if s2_data:
                for _k, _v in s2_data.items():
                    if _k in _protected_fields:
                        continue   # never overwrite caller-supplied fields
                    if _k.startswith("_") or not record.get(_k) or record[_k] == "N/A":
                        record[_k] = _v
                # If S2 returned an affiliation hint and we still have no
                # university, use it as a low-confidence fallback.
                if not record.get("university") or record["university"] == "N/A":
                    s2_aff = s2_data.get("_s2_affiliation", "")
                    if s2_aff:
                        record["university"] = s2_aff
                        logger.info(
                            f"Using S2 affiliation as university fallback: {s2_aff}"
                        )
                data_sources.append("Semantic Scholar API")
                logger.info(f"Got Semantic Scholar data for {name}")
        except Exception as e:
            logger.error(f"Semantic Scholar failed for {name}: {e}")

        # Step 2: Google Scholar (may be slower, can be blocked)
        update_progress(f"Searching Google Scholar for {name}...")
        try:
            gs_data = self.google_scholar.collect_professor_data(name, university)
            if gs_data:
                # Merge without overwriting existing data
                for key, value in gs_data.items():
                    if key.startswith("_"):
                        record[key] = value
                    elif not record.get(key) or record[key] == "N/A":
                        record[key] = value
                data_sources.append("Google Scholar")
                logger.info(f"Got Google Scholar data for {name}")
        except Exception as e:
            logger.error(f"Google Scholar failed for {name}: {e}")

        # Step 3: Homepage parsing
        # We distinguish two URL types:
        #   - homepage      : professor's own personal academic homepage
        #   - personal_website: university-managed staff page (Staff Website)
        # Both are valuable sources.  We parse both, but prefer homepage for
        # rich personal data.  homepage takes priority when both are present.

        # Resolve the personal homepage URL to use for HomepageParser.
        homepage_url = homepage_url or record.get("homepage", "")

        # Sub-step 3a: If we have a university staff page (_profile_url), scrape it
        # to discover the professor's personal homepage link (and other metadata).
        # We always run this when a profile URL is available so we can populate
        # *both* fields properly.
        profile_url = record.get("_profile_url", "")
        staff_url = record.get("personal_website", "")  # may already be set

        # Decide whether to scrape the staff/profile page:
        # - no personal homepage found yet, OR
        # - the current personal_website looks like a university profile (meaning
        #   we haven't replaced it with the real personal homepage yet)
        need_profile_scrape = (
            not homepage_url or homepage_url == "N/A"
            or self._is_university_profile_url(staff_url)
        )

        if need_profile_scrape and profile_url and profile_url != "N/A":
            update_progress("Checking university staff page for personal homepage link...")
            try:
                profile_data = self.university_scraper.scrape_professor_page(profile_url)
                if profile_data:
                    # The scraper now sets:
                    #   profile_data["personal_website"] = profile_url  (staff page)
                    #   profile_data["homepage"]          = <personal homepage, if found>
                    for key, value in profile_data.items():
                        if key.startswith("_"):
                            record[key] = value
                        elif not record.get(key) or record[key] == "N/A":
                            record[key] = value

                    # Promote discovered personal homepage
                    discovered_homepage = profile_data.get("homepage", "")
                    if discovered_homepage and discovered_homepage != "N/A":
                        record["homepage"] = discovered_homepage
                        homepage_url = discovered_homepage
                        logger.info(f"Discovered personal homepage via staff page: {discovered_homepage}")

                    # Ensure staff page URL is recorded
                    if not record.get("personal_website") or record["personal_website"] == "N/A":
                        record["personal_website"] = profile_url

                    if not homepage_url or homepage_url == "N/A":
                        # No personal homepage found; use profile URL as fallback for parsing
                        homepage_url = profile_url
            except Exception as e:
                logger.error(f"University staff page scraping failed for {name}: {e}")

        # Sub-step 3b: Parse the personal homepage (homepage field)
        if homepage_url and homepage_url != "N/A":
            update_progress(f"Parsing personal homepage: {homepage_url}...")
            try:
                hp_data = self.homepage_parser.parse_homepage(homepage_url)
                if hp_data:
                    for key, value in hp_data.items():
                        if key.startswith("_"):
                            record[key] = value
                        elif not record.get(key) or record[key] == "N/A":
                            record[key] = value
                    data_sources.append("Personal Homepage")
                    logger.info(f"Got personal homepage data for {name}")
            except Exception as e:
                logger.error(f"Personal homepage parsing failed for {name}: {e}")

        # Sub-step 3c: Also parse the staff website if it's different from homepage
        # and we haven't already parsed it (i.e. scrape_professor_page wasn't called,
        # or the staff page contains data not available on the personal homepage).
        current_staff = record.get("personal_website", "")
        if (
            current_staff
            and current_staff != "N/A"
            and current_staff != homepage_url
            and not need_profile_scrape  # already scraped above if True
        ):
            update_progress(f"Parsing staff website: {current_staff}...")
            try:
                staff_data = self.university_scraper.scrape_professor_page(current_staff)
                if staff_data:
                    for key, value in staff_data.items():
                        if key.startswith("_"):
                            record[key] = value
                        elif not record.get(key) or record[key] == "N/A":
                            record[key] = value
                    data_sources.append("Staff Website")
                    logger.info(f"Got staff website data for {name}")
            except Exception as e:
                logger.error(f"Staff website parsing failed for {name}: {e}")

        # Step 4: Web search for missing fields
        update_progress(f"Searching web for missing information about {name}...")
        try:
            ws_data = self.web_search.fill_missing_fields(record, name, university)
            if ws_data:
                record.update(ws_data)
                data_sources.append("Web Search")
                logger.info(f"Got web search data for {name}")
        except Exception as e:
            logger.error(f"Web search failed for {name}: {e}")

        # Step 5: LLM-powered analysis
        if self.llm_client and self.llm_client.is_available():
            # Analyze raw page text if available
            raw_text = record.pop("_raw_page_text", "")
            if raw_text:
                update_progress(f"Analyzing web page content with AI...")
                try:
                    llm_extracted = self._llm_extract_info(raw_text)
                    for key, value in llm_extracted.items():
                        if not record.get(key) or record[key] == "N/A":
                            record[key] = value
                    data_sources.append("LLM Analysis")
                except Exception as e:
                    logger.error(f"LLM extraction failed: {e}")

            # Analyze student nationalities
            student_names = record.pop("_student_names", [])
            if student_names:
                update_progress("Analyzing student nationalities...")
                try:
                    nationality_data = self._analyze_student_nationalities(student_names)
                    if nationality_data:
                        record["student_nationalities_top3"] = nationality_data
                except Exception as e:
                    logger.error(f"Nationality analysis failed: {e}")

            # Analyze research areas
            if record.get("recent_papers") and record["recent_papers"] != "N/A":
                update_progress("Analyzing research focus...")
                try:
                    research_analysis = self._analyze_research(
                        name, record.get("recent_papers", "")
                    )
                    if research_analysis:
                        if not record.get("research_areas") or record["research_areas"] == "N/A":
                            record["research_areas"] = research_analysis.get(
                                "top_topics", ""
                            )
                        # academic_interest: detailed interest statement (separate from research_areas)
                        if not record.get("academic_interest") or record["academic_interest"] == "N/A":
                            summary = research_analysis.get("summary", "")
                            trending = research_analysis.get("trending_direction", "")
                            if summary:
                                record["academic_interest"] = (
                                    summary + (f" Trending: {trending}" if trending else "")
                                ).strip()
                except Exception as e:
                    logger.error(f"Research analysis failed: {e}")

            # Generate cold email strategy
            update_progress("Generating cold email strategy...")
            try:
                email_data = self._generate_email_strategy(
                    record, resume_data, output_language
                )
                record.update(email_data)
            except Exception as e:
                logger.error(f"Email strategy generation failed: {e}")

            # Calculate research overlap score (if resume provided)
            if resume_data:
                update_progress("Calculating research overlap score...")
                try:
                    overlap_data = self._calculate_overlap(record, resume_data)
                    record.update(overlap_data)
                except Exception as e:
                    logger.error(f"Overlap calculation failed: {e}")

        # Step 6: Assess data confidence
        update_progress("Assessing data confidence...")
        try:
            confidence = self._assess_confidence(record, data_sources)
            record["data_confidence"] = confidence
        except Exception as e:
            record["data_confidence"] = "Unverified"
            logger.error(f"Confidence assessment failed: {e}")

        # Clean up internal fields
        record = {k: v for k, v in record.items() if not k.startswith("_")}

        # Set defaults for missing fields
        for field in [
            "status", "notes", "created_at", "updated_at",
            "research_overlap_score", "accepting_students",
            "university_location", "lab", "join_date", "academic_interest",
        ]:
            if field not in record or not record.get(field):
                if field == "status":
                    record[field] = "Pending"
                elif field == "research_overlap_score":
                    record[field] = "N/A (Upload resume for score)" if not resume_data else record.get(field, "N/A")
                elif field == "accepting_students":
                    record[field] = "Unknown"
                else:
                    record[field] = "N/A"

        # Pass the explicit record_id hint so DataManager can locate the existing row
        if record_id is not None:
            record["_record_id"] = record_id

        # Save to database
        update_progress("Saving results...")
        action, db_record_id = self.data_manager.add_or_update_professor(record)
        record["id"] = db_record_id

        update_progress(f"Done! Professor {name} {action} successfully.")
        return record

    # ================================================================
    # New Research-from-URL pipeline
    # ================================================================

    def _research_single_professor(
        self,
        staff_website: str = "",
        personal_homepage: str = "",
        professor_name: str = "",
        university_hint: str = "",
        department_hint: str = "",
        resume_data: Optional[dict] = None,
        output_language: str = "English",
        progress_callback=None,
        record_id: Optional[int] = None,
    ) -> dict:
        """
        Research a single professor using the new priority order:

            1. Staff Website   (HTML + LLM validate/extract)
            2. Personal Homepage (HTML + LLM validate/extract)
            3. Semantic Scholar (fill missing)
            4. Google Scholar   (fill missing)
            5. Web Search       (fill missing)
            6. LLM advanced analysis (nationalities, research, email, overlap)

        This method is used by the redesigned ``research_from_url()`` and
        differs from ``research_professor()`` in that the primary data
        sources are web pages (staff site / homepage) rather than
        academic APIs (S2 / GS).

        Args:
            staff_website:     URL of the university staff/profile page.
            personal_homepage: URL of the professor's own personal site.
            professor_name:    Optional — used as seed / filter. If empty,
                               the name will be extracted from the pages.
            university_hint:   Optional university name hint (may come from
                               an adapter or the listing page).
            department_hint:   Optional department hint.
            resume_data:       Parsed student resume (for matching).
            output_language:   Language for generated content.
            progress_callback: Callback for UI progress updates.
            record_id:         Existing DB record id for update.

        Returns:
            Complete professor data dictionary (saved to DB).
        """
        from collectors.university_adapters import get_adapter
        from utils.helpers import normalize_professor_name as _norm_name

        record: dict = {}
        data_sources: list[str] = []

        # Fields explicitly provided by the user — never overwritten.
        user_provided: set[str] = set()
        if professor_name:
            professor_name = _norm_name(professor_name) or professor_name
            record["name"] = professor_name
            user_provided.add("name")
        if university_hint:
            record["university"] = university_hint
            user_provided.add("university")
        if department_hint:
            record["department"] = department_hint
            user_provided.add("department")
        if staff_website:
            record["personal_website"] = staff_website
        if personal_homepage:
            record["homepage"] = personal_homepage

        # Progress numbering for research_from_url path. Similar to
        # ``research_professor`` this simply prefixes messages with a step
        # counter; no total is shown because the number of messages varies.
        step_counter = {"count": 0}

        def update_progress(msg: str):
            step_counter["count"] += 1
            numbered = f"{step_counter['count']} {msg}"
            if progress_callback:
                progress_callback(numbered)
            logger.info(numbered)

        # Helper: merge source data into record, only filling empty fields.
        # Fields in *protected* are never overwritten.
        def _merge(source: dict, protected: set[str] | None = None):
            protected = protected or set()
            for k, v in source.items():
                if k in protected:
                    continue
                if k.startswith("_"):
                    record[k] = v
                elif not record.get(k) or record[k] == "N/A":
                    record[k] = v

        # =============================================================
        # Step 1: Staff Website — HTML parse + LLM validate/extract
        # =============================================================
        if staff_website:
            update_progress(f"Scraping staff website: {staff_website}...")
            adapter = get_adapter(staff_website)
            try:
                staff_data = adapter.scrape_professor_page(staff_website)
                if staff_data:
                    raw_text = staff_data.pop("_raw_page_text", "")
                    student_names_staff = staff_data.pop("_student_names", [])

                    # Merge HTML results first
                    _merge(staff_data, protected=user_provided)

                    # Use adapter's university name if we have no hint yet
                    adapter_uni = adapter.get_university_name()
                    if adapter_uni and "university" not in user_provided:
                        if not record.get("university") or record["university"] == "N/A":
                            record["university"] = adapter_uni

                    # LLM validate + extract (Step 1b)
                    if raw_text:
                        update_progress("AI validating staff website data...")
                        reliability = adapter.get_field_reliability()
                        llm_data = self._llm_extract_and_validate(
                            record, raw_text, reliability,
                        )
                        if llm_data:
                            # LLM may correct HTML fields, but never
                            # overwrite user-provided values.
                            for k, v in llm_data.items():
                                if k in user_provided:
                                    continue
                                record[k] = v
                            data_sources.append("Staff Website + LLM")
                        else:
                            data_sources.append("Staff Website")
                    else:
                        data_sources.append("Staff Website")

                    # Carry student names forward for later analysis
                    if student_names_staff:
                        record["_student_names"] = student_names_staff

                    # Staff page may have discovered a personal homepage link
                    if not personal_homepage:
                        discovered_hp = record.get("homepage", "")
                        if (
                            discovered_hp
                            and discovered_hp != "N/A"
                            and discovered_hp != staff_website
                        ):
                            personal_homepage = discovered_hp
                            logger.info(
                                f"Discovered personal homepage via staff page: "
                                f"{personal_homepage}"
                            )

            except Exception as e:
                logger.error(
                    f"Staff website scraping failed for {staff_website}: {e}"
                )

        # =============================================================
        # Step 2: Personal Homepage — HTML parse + LLM validate/extract
        # =============================================================
        if personal_homepage and personal_homepage != staff_website:
            update_progress(f"Parsing personal homepage: {personal_homepage}...")
            try:
                hp_data = self.homepage_parser.parse_homepage(personal_homepage)
                if hp_data:
                    raw_text_hp = hp_data.pop("_raw_page_text", "")
                    student_names_hp = hp_data.pop("_student_names", [])

                    # Only fill fields not already set by Step 1
                    step1_confirmed = user_provided | {
                        k for k, v in record.items()
                        if v and v != "N/A" and not k.startswith("_")
                    }
                    _merge(hp_data, protected=step1_confirmed)

                    # LLM validate + extract (Step 2b) — only for hp_data's
                    # own fields, not re-validating Step 1 results.
                    if raw_text_hp:
                        update_progress("AI validating personal homepage data...")
                        # Homepage uses generic reliability since HomepageParser
                        # is not adapter-based.
                        hp_reliability = {
                            "name": "medium",
                            "contact_email": "medium",
                            "research_areas": "medium",
                            "university": "low",
                            "department": "low",
                            "lab": "low",
                            "homepage": "high",
                        }
                        llm_hp = self._llm_extract_and_validate(
                            hp_data, raw_text_hp, hp_reliability,
                        )
                        if llm_hp:
                            for k, v in llm_hp.items():
                                if k in step1_confirmed:
                                    continue  # do not overwrite Step 1 results
                                record[k] = v
                            data_sources.append("Personal Homepage + LLM")
                        else:
                            data_sources.append("Personal Homepage")
                    else:
                        data_sources.append("Personal Homepage")

                    # Merge student names
                    existing_students = record.get("_student_names", [])
                    if student_names_hp:
                        if isinstance(existing_students, list):
                            combined = list(
                                dict.fromkeys(existing_students + student_names_hp)
                            )
                            record["_student_names"] = combined
                        else:
                            record["_student_names"] = student_names_hp

            except Exception as e:
                logger.error(
                    f"Personal homepage parsing failed for "
                    f"{personal_homepage}: {e}"
                )

        # At this point we need a name for the API-based steps.
        name = record.get("name", "")
        if not name:
            update_progress("Could not determine professor name from pages.")
            return {}
        name = _norm_name(name) or name
        record["name"] = name

        # Build a search-friendly name: convert "Surname, Given" → "Given Surname"
        # so that Semantic Scholar / Google Scholar can find the author.
        search_name = name
        if "," in search_name:
            parts = [p.strip() for p in search_name.split(",", 1) if p.strip()]
            if len(parts) == 2:
                search_name = f"{parts[1]} {parts[0]}"

        university = record.get("university", "")
        # Sanitize URL-like university values
        if university and (
            university.startswith("http")
            or "/" in university
            or university.startswith("www.")
        ):
            logger.warning(
                f"Ignoring invalid university value: {university!r}"
            )
            university = ""
            record["university"] = ""

        # =============================================================
        # Step 3: Semantic Scholar (fill missing fields only)
        # =============================================================
        update_progress(f"Searching Semantic Scholar for {search_name}...")
        _protected = {
            k for k, v in record.items()
            if v and v != "N/A" and not k.startswith("_")
        }
        try:
            s2_data = self.semantic_scholar.collect_professor_data(search_name, university)
            if s2_data:
                for k, v in s2_data.items():
                    if k in _protected:
                        continue
                    if k.startswith("_") or not record.get(k) or record[k] == "N/A":
                        record[k] = v
                if not record.get("university") or record["university"] == "N/A":
                    s2_aff = s2_data.get("_s2_affiliation", "")
                    if s2_aff:
                        record["university"] = s2_aff
                data_sources.append("Semantic Scholar API")
        except Exception as e:
            logger.error(f"Semantic Scholar failed for {search_name}: {e}")

        # =============================================================
        # Step 4: Google Scholar (fill missing fields only)
        # =============================================================
        update_progress(f"Searching Google Scholar for {search_name}...")
        try:
            gs_data = self.google_scholar.collect_professor_data(
                search_name, record.get("university", ""),
            )
            if gs_data:
                for k, v in gs_data.items():
                    if k.startswith("_"):
                        record[k] = v
                    elif not record.get(k) or record[k] == "N/A":
                        record[k] = v
                data_sources.append("Google Scholar")
        except Exception as e:
            logger.error(f"Google Scholar failed for {search_name}: {e}")

        # =============================================================
        # Step 5: Web Search (fill missing fields only)
        # =============================================================
        update_progress(f"Searching web for missing info about {search_name}...")
        try:
            ws_data = self.web_search.fill_missing_fields(
                record, search_name, record.get("university", ""),
            )
            if ws_data:
                record.update(ws_data)
                data_sources.append("Web Search")
        except Exception as e:
            logger.error(f"Web search failed for {name}: {e}")

        # =============================================================
        # Step 6: LLM advanced analysis
        # =============================================================
        if self.llm_client and self.llm_client.is_available():
            # Student nationalities
            student_names = record.pop("_student_names", [])
            if student_names and isinstance(student_names, list):
                update_progress("Analyzing student nationalities...")
                try:
                    nat = self._analyze_student_nationalities(student_names)
                    if nat:
                        record["student_nationalities_top3"] = nat
                except Exception as e:
                    logger.error(f"Nationality analysis failed: {e}")

            # Research areas (needs papers from S2/GS)
            if record.get("recent_papers") and record["recent_papers"] != "N/A":
                update_progress("Analyzing research focus...")
                try:
                    research_analysis = self._analyze_research(
                        name, record.get("recent_papers", ""),
                    )
                    if research_analysis:
                        if (
                            not record.get("research_areas")
                            or record["research_areas"] == "N/A"
                        ):
                            record["research_areas"] = research_analysis.get(
                                "top_topics", "",
                            )
                        if (
                            not record.get("academic_interest")
                            or record["academic_interest"] == "N/A"
                        ):
                            summary = research_analysis.get("summary", "")
                            trending = research_analysis.get(
                                "trending_direction", "",
                            )
                            if summary:
                                record["academic_interest"] = (
                                    summary
                                    + (f" Trending: {trending}" if trending else "")
                                ).strip()
                except Exception as e:
                    logger.error(f"Research analysis failed: {e}")

            # Cold email strategy
            update_progress("Generating cold email strategy...")
            try:
                email_data = self._generate_email_strategy(
                    record, resume_data, output_language,
                )
                record.update(email_data)
            except Exception as e:
                logger.error(f"Email strategy generation failed: {e}")

            # Research overlap (if resume provided)
            if resume_data:
                update_progress("Calculating research overlap score...")
                try:
                    overlap = self._calculate_overlap(record, resume_data)
                    record.update(overlap)
                except Exception as e:
                    logger.error(f"Overlap calculation failed: {e}")

        # =============================================================
        # Step 7: Confidence assessment, defaults, save
        # =============================================================
        update_progress("Assessing data confidence...")
        try:
            record["data_confidence"] = self._assess_confidence(
                record, data_sources,
            )
        except Exception:
            record["data_confidence"] = "Unverified"

        # Clean up internal fields
        record = {k: v for k, v in record.items() if not k.startswith("_")}

        # Defaults for missing fields
        for field in [
            "status", "notes", "created_at", "updated_at",
            "research_overlap_score", "accepting_students",
            "university_location", "lab", "join_date", "academic_interest",
        ]:
            if field not in record or not record.get(field):
                if field == "status":
                    record[field] = "Pending"
                elif field == "research_overlap_score":
                    record[field] = (
                        "N/A (Upload resume for score)"
                        if not resume_data
                        else record.get(field, "N/A")
                    )
                elif field == "accepting_students":
                    record[field] = "Unknown"
                else:
                    record[field] = "N/A"

        if record_id is not None:
            record["_record_id"] = record_id

        # Save to database
        update_progress("Saving results...")
        action, db_record_id = self.data_manager.add_or_update_professor(record)
        record["id"] = db_record_id

        update_progress(f"Done! Professor {name} {action} successfully.")
        return record

    def research_from_url(
        self,
        url: str = "",
        university_url: str = "",
        staff_website: str = "",
        personal_homepage: str = "",
        professor_name: str = "",
        resume_data: Optional[dict] = None,
        output_language: str = "English",
        progress_callback=None,
    ) -> list[dict]:
        """
        Research professors from URLs.

        Supports three modes depending on which parameters are provided:

        1. **Batch mode** — ``university_url`` is set: scan the listing
           page for professors, optionally filtered by ``professor_name``.
        2. **Single-professor mode** — ``staff_website`` and / or
           ``personal_homepage`` are set.
        3. **Legacy mode** — only ``url`` is set: auto-detect whether it
           is a listing page or a single professor page (backward
           compatible with the old API).

        Args:
            url:               Legacy single-URL parameter (auto-detect).
            university_url:    Department / lab listing page URL.
            staff_website:     University staff profile page URL.
            personal_homepage: Professor's personal website URL.
            professor_name:    Optional name filter (batch) or seed (single).
            resume_data:       Parsed student resume data.
            output_language:   Language for generated content.
            progress_callback: Optional callback for progress updates.

        Returns:
            List of professor data dictionaries.
        """
        from collectors.university_adapters import get_adapter

        def update_progress(msg: str):
            if progress_callback:
                progress_callback(msg)

        # ---------------------------------------------------------
        # Normalise legacy `url` parameter
        # ---------------------------------------------------------
        if url and not university_url and not staff_website and not personal_homepage:
            # Legacy call — auto-detect page type.
            update_progress(f"Scanning page: {url}...")
            professors = self.university_scraper.scrape_department_page(url)
            if professors:
                university_url = url  # treat as listing page
            else:
                # Try as single professor page
                staff_website = url

        # ---------------------------------------------------------
        # Single-professor mode
        # ---------------------------------------------------------
        if staff_website or personal_homepage:
            # Derive a university hint from the URL if possible.
            hint_url = staff_website or personal_homepage
            adapter = get_adapter(hint_url)
            uni_hint = adapter.get_university_name()

            result = self._research_single_professor(
                staff_website=staff_website,
                personal_homepage=personal_homepage,
                professor_name=professor_name,
                university_hint=uni_hint,
                resume_data=resume_data,
                output_language=output_language,
                progress_callback=progress_callback,
            )
            return [result] if result else []

        # ---------------------------------------------------------
        # Batch listing mode
        # ---------------------------------------------------------
        if university_url:
            update_progress(f"Scanning listing page: {university_url}...")
            adapter = get_adapter(university_url)
            professors = adapter.scrape_listing_page(university_url)

            if not professors:
                update_progress(
                    "No professors found on the listing page."
                )
                return []

            # Optional name filter
            if professor_name:
                pn_lower = professor_name.strip().lower()
                professors = [
                    p for p in professors
                    if pn_lower in p.get("name", "").lower()
                ]
                if not professors:
                    update_progress(
                        f"No professor matching '{professor_name}' found."
                    )
                    return []

            uni_hint = adapter.get_university_name()
            results: list[dict] = []
            total = len(professors)

            for i, prof in enumerate(professors):
                name = prof.get("name", "")
                if not name:
                    continue
                update_progress(
                    f"Researching professor {i + 1}/{total}: {name}..."
                )
                try:
                    result = self._research_single_professor(
                        staff_website=prof.get("_profile_url", ""),
                        personal_homepage=prof.get("homepage", ""),
                        professor_name=name,
                        university_hint=uni_hint or prof.get("university", ""),
                        department_hint=prof.get("department", ""),
                        resume_data=resume_data,
                        output_language=output_language,
                        progress_callback=progress_callback,
                    )
                    if result:
                        results.append(result)
                except Exception as e:
                    logger.error(f"Failed to research professor {name}: {e}")
                    continue

            return results

        update_progress("No valid URL provided.")
        return []

    # ================================================================
    # Helper: detect university-managed profile pages
    # ================================================================

    @staticmethod
    def _is_university_profile_url(url: str) -> bool:
        """
        Return True if *url* looks like a university-managed staff/people
        profile page rather than the professor's own personal homepage.

        Heuristics:
        - Path contains segments like /people/, /staff/, /faculty/, /person/,
          /academic-staff/, /index.php/people/, /about/academic-staff/ etc.
        - Path contains /profile/ or /profiles/.
        - Path ends with a slug under /about/ or /index.php/.

        This is intentionally broad – false positives only mean we spend an
        extra HTTP request; false negatives (missing a personal page) are worse.
        """
        if not url or url == "N/A":
            return False
        try:
            path = urlparse(url).path.lower()
        except Exception:
            return False
        profile_patterns = [
            r"/people/",
            r"/staff/",
            r"/faculty/",
            r"/academic[-_]staff",
            r"/person/",
            r"/profiles?/",
            r"/about/",
            r"/index\.php/people",
            r"/members?/",
            r"/directory/",
            r"/researchers?/",
        ]
        return any(re.search(p, path) for p in profile_patterns)

    # ================================================================
    # LLM-Powered Analysis Methods
    # ================================================================

    def _llm_extract_and_validate(
        self,
        extracted_data: dict,
        raw_page_text: str,
        reliability: dict[str, str],
    ) -> dict:
        """
        Use LLM to validate HTML-extracted fields AND fill missing ones.

        This is the "validate + extract" step used by the new
        Research-from-URL pipeline (Steps 1b / 2b).  The LLM receives
        the HTML-extracted data together with field reliability hints so
        it can scrutinise low-confidence fields more aggressively.

        Args:
            extracted_data: Fields already extracted by the HTML adapter.
            raw_page_text:  Raw text of the page (up to ~5 000 chars).
            reliability:    Per-field confidence from the adapter
                            (``get_field_reliability()``).

        Returns:
            A dict of validated / corrected / newly-extracted fields.
            Empty dict when LLM is unavailable or the call fails.
        """
        if not self.llm_client or not self.llm_client.is_available():
            return {}
        if not raw_page_text:
            return {}

        # Build a cleaned version of extracted_data for the prompt
        # (exclude internal keys starting with "_").
        display_data = {
            k: v for k, v in extracted_data.items()
            if not k.startswith("_") and v and v != "N/A"
        }

        # Build reliability display — include "N/A" for fields not in
        # the reliability dict so the LLM knows they are unassessed.
        reliability_display = {}
        for field in display_data:
            reliability_display[field] = reliability.get(field, "medium")

        prompt = EXTRACT_AND_VALIDATE_PROFESSOR_INFO.format(
            reliability=json.dumps(reliability_display, indent=2),
            extracted_data=json.dumps(display_data, indent=2, ensure_ascii=False),
            page_content=raw_page_text[:4000],
        )

        try:
            response = self.llm_client.chat(
                prompt=prompt,
                system_prompt=SYSTEM_PROMPT_PARSER,
                temperature=0.1,
            )
            result = self._parse_json_response(response)
            if isinstance(result, dict):
                # Strip out any N/A values the LLM returned — we only want
                # fields where it found or confirmed actual information.
                return {
                    k: v for k, v in result.items()
                    if v and str(v).strip() and str(v).strip() != "N/A"
                }
            return {}
        except Exception as e:
            logger.error(f"LLM extract-and-validate failed: {e}")
            return {}

    def _llm_extract_info(self, page_text: str) -> dict:
        """Use LLM to extract structured info from raw page text."""
        if not self.llm_client or not self.llm_client.is_available():
            return {}

        prompt = EXTRACT_PROFESSOR_INFO.format(page_content=page_text[:4000])

        try:
            response = self.llm_client.chat(
                prompt=prompt,
                system_prompt=SYSTEM_PROMPT_PARSER,
                temperature=0.1,
            )
            return self._parse_json_response(response)
        except Exception as e:
            logger.error(f"LLM info extraction failed: {e}")
            return {}

    def _analyze_student_nationalities(self, student_names: list[str]) -> str:
        """Analyze student nationalities from their names using LLM."""
        if not self.llm_client or not self.llm_client.is_available():
            return ""
        if not student_names:
            return ""

        names_str = "\n".join(student_names)
        prompt = EXTRACT_STUDENT_NATIONALITIES.format(student_names=names_str)

        try:
            response = self.llm_client.chat(
                prompt=prompt,
                system_prompt=SYSTEM_PROMPT_PARSER,
                temperature=0.1,
            )
            data = self._parse_json_response(response)
            top3 = data.get("nationalities_top3", [])
            return ", ".join(top3) if top3 else ""
        except Exception as e:
            logger.error(f"Nationality analysis failed: {e}")
            return ""

    def _analyze_research(self, professor_name: str, papers: str) -> dict:
        """Analyze research areas from recent papers."""
        if not self.llm_client or not self.llm_client.is_available():
            return {}

        prompt = ANALYZE_RESEARCH_AREAS.format(
            professor_name=professor_name,
            papers=papers[:3000],
        )

        try:
            response = self.llm_client.chat(
                prompt=prompt,
                system_prompt=SYSTEM_PROMPT_RESEARCHER,
                temperature=0.3,
            )
            data = self._parse_json_response(response)
            if data.get("top_topics"):
                data["top_topics"] = ", ".join(data["top_topics"])
            return data
        except Exception as e:
            logger.error(f"Research analysis failed: {e}")
            return {}

    def _generate_email_strategy(
        self, professor_data: dict, resume_data: Optional[dict], language: str
    ) -> dict:
        """Generate cold email key points and draft."""
        if not self.llm_client or not self.llm_client.is_available():
            return {}

        result = {}
        student_info = "Not provided (no resume uploaded)"
        if resume_data:
            parser = ResumeParser(self.llm_client)
            student_info = parser.get_resume_summary(resume_data)

        # Generate key points
        try:
            kp_prompt = GENERATE_EMAIL_KEY_POINTS.format(
                professor_name=professor_data.get("name", ""),
                research_areas=professor_data.get("research_areas", "N/A"),
                recent_papers=professor_data.get("recent_papers", "N/A"),
                department=professor_data.get("department", "N/A"),
                student_info=student_info,
            )
            kp_response = self.llm_client.chat(
                prompt=kp_prompt,
                system_prompt=SYSTEM_PROMPT_RESEARCHER,
                temperature=0.5,
            )
            key_points = self._parse_json_response(kp_response)
            if isinstance(key_points, list):
                result["email_key_points"] = "; ".join(key_points)
            elif isinstance(key_points, dict):
                result["email_key_points"] = str(key_points)
        except Exception as e:
            logger.error(f"Email key points generation failed: {e}")

        # Generate draft email
        try:
            email_prompt = GENERATE_COLD_EMAIL.format(
                professor_name=professor_data.get("name", ""),
                university=professor_data.get("university", ""),
                department=professor_data.get("department", "N/A"),
                research_areas=professor_data.get("research_areas", "N/A"),
                recent_papers=professor_data.get("recent_papers", "N/A"),
                student_info=student_info,
                talking_points=result.get("email_key_points", "N/A"),
                language=language,
            )
            draft = self.llm_client.chat(
                prompt=email_prompt,
                system_prompt=SYSTEM_PROMPT_RESEARCHER,
                temperature=0.7,
            )
            result["draft_email"] = draft
        except Exception as e:
            logger.error(f"Email draft generation failed: {e}")

        return result

    def _calculate_overlap(self, professor_data: dict, resume_data: dict) -> dict:
        """Calculate research overlap between student and professor."""
        if not self.llm_client or not self.llm_client.is_available():
            return {}

        parser = ResumeParser(self.llm_client)
        student_info = parser.get_resume_summary(resume_data)

        prompt = ANALYZE_RESEARCH_OVERLAP.format(
            resume_text=student_info,
            professor_name=professor_data.get("name", ""),
            university=professor_data.get("university", ""),
            research_areas=professor_data.get("research_areas", "N/A"),
            recent_papers=professor_data.get("recent_papers", "N/A"),
        )

        try:
            response = self.llm_client.chat(
                prompt=prompt,
                system_prompt=SYSTEM_PROMPT_RESEARCHER,
                temperature=0.3,
            )
            data = self._parse_json_response(response)
            result = {}
            if data.get("overlap_score") is not None:
                result["research_overlap_score"] = str(data["overlap_score"])
            if data.get("talking_points"):
                result["talking_points"] = "; ".join(data["talking_points"])
            return result
        except Exception as e:
            logger.error(f"Overlap calculation failed: {e}")
            return {}

    def recalc_all_overlaps(self, resume_data: dict) -> int:
        """
        Recalculate research overlap score for every professor in the database
        using the supplied resume data.  Updates the records in place.

        Returns:
            Number of records that were updated.
        """
        if not resume_data:
            return 0

        professors = self.data_manager.get_all_professors()
        count = 0
        for prof in professors:
            overlap = self._calculate_overlap(prof, resume_data)
            if overlap:
                # update only the returned fields
                # DataManager.merge logic will preserve existing values
                # so it's safe to call add_or_update_professor here as well
                self.data_manager.update_professor_fields(prof["id"], overlap)
                count += 1
        return count

    def _assess_confidence(self, record: dict, data_sources: list[str]) -> str:
        """Assess overall data confidence based on sources used."""
        if not data_sources:
            return "Unverified"

        # Simple rule-based confidence
        official_sources = {"Semantic Scholar API", "Google Scholar", "Professor Homepage"}
        used_official = set(data_sources) & official_sources

        if len(used_official) >= 2:
            return "Verified"
        elif len(used_official) == 1:
            return "Verified"
        elif "LLM Analysis" in data_sources or "Web Search" in data_sources:
            return "Inferred"
        else:
            return "Unverified"

    def _parse_json_response(self, response: str):
        """Parse a JSON response from LLM, handling markdown code blocks."""
        response = response.strip()

        # Remove markdown code blocks
        if response.startswith("```"):
            lines = response.split("\n")
            # Remove first and last lines (``` markers)
            if lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            response = "\n".join(lines)

        try:
            return json.loads(response)
        except json.JSONDecodeError:
            # Try to find JSON in the response
            import re
            json_match = re.search(r"[\[{].*[\]}]", response, re.DOTALL)
            if json_match:
                try:
                    return json.loads(json_match.group())
                except json.JSONDecodeError:
                    pass

            logger.warning(f"Failed to parse JSON from LLM response: {response[:200]}")
            return {}
