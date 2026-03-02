"""
Professor Researcher - Main orchestrator module.
Coordinates all collectors, LLM, and data management to research professors
and generate cold email strategies.
"""

import json
import logging
from typing import Optional

from llm.llm_client import LLMClient
from llm.prompts import (
    SYSTEM_PROMPT_RESEARCHER,
    SYSTEM_PROMPT_PARSER,
    EXTRACT_PROFESSOR_INFO,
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
        record = {"name": name, "university": university, "department": department}
        data_sources = []

        def update_progress(msg: str):
            if progress_callback:
                progress_callback(msg)
            logger.info(msg)

        # Step 1: Semantic Scholar (fast, reliable API)
        update_progress(f"Searching Semantic Scholar for {name}...")
        try:
            s2_data = self.semantic_scholar.collect_professor_data(name, university)
            if s2_data:
                record.update(s2_data)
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

        # Step 3: Homepage parsing (if URL provided or found)
        homepage_url = homepage_url or record.get("personal_website", "")
        if homepage_url and homepage_url != "N/A":
            update_progress(f"Parsing homepage: {homepage_url}...")
            try:
                hp_data = self.homepage_parser.parse_homepage(homepage_url)
                if hp_data:
                    for key, value in hp_data.items():
                        if key.startswith("_"):
                            record[key] = value
                        elif not record.get(key) or record[key] == "N/A":
                            record[key] = value
                    data_sources.append("Professor Homepage")
                    logger.info(f"Got homepage data for {name}")
            except Exception as e:
                logger.error(f"Homepage parsing failed for {name}: {e}")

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

        # Save to database
        update_progress("Saving results...")
        action, record_id = self.data_manager.add_or_update_professor(record)
        record["id"] = record_id

        update_progress(f"Done! Professor {name} {action} successfully.")
        return record

    def research_from_url(
        self,
        url: str,
        resume_data: Optional[dict] = None,
        output_language: str = "English",
        progress_callback=None,
    ) -> list[dict]:
        """
        Research professors from a department or lab URL.

        Args:
            url: Department or lab page URL.
            resume_data: Parsed student resume data.
            output_language: Language for generated content.
            progress_callback: Optional callback for progress updates.

        Returns:
            List of professor data dictionaries.
        """
        def update_progress(msg: str):
            if progress_callback:
                progress_callback(msg)

        update_progress(f"Scanning page: {url}...")

        # Try to get professor listings from the URL
        professors = self.university_scraper.scrape_department_page(url)

        if not professors:
            # Maybe it's a single professor's page
            update_progress("No faculty listing found. Trying as individual professor page...")
            hp_data = self.homepage_parser.parse_homepage(url)
            if hp_data and hp_data.get("_raw_page_text"):
                # Try to extract professor name from the page
                name = hp_data.get("name", "")
                if name:
                    return [self.research_professor(
                        name=name,
                        homepage_url=url,
                        resume_data=resume_data,
                        output_language=output_language,
                        progress_callback=progress_callback,
                    )]

            update_progress("Could not extract professor information from the URL.")
            return []

        results = []
        total = len(professors)
        for i, prof in enumerate(professors):
            name = prof.get("name", "")
            if not name:
                continue

            update_progress(f"Researching professor {i+1}/{total}: {name}...")

            try:
                result = self.research_professor(
                    name=name,
                    university=prof.get("university", ""),
                    department=prof.get("department", ""),
                    homepage_url=prof.get("_profile_url", ""),
                    resume_data=resume_data,
                    output_language=output_language,
                    progress_callback=progress_callback,
                )
                results.append(result)
            except Exception as e:
                logger.error(f"Failed to research professor {name}: {e}")
                continue

        return results

    # ================================================================
    # LLM-Powered Analysis Methods
    # ================================================================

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
