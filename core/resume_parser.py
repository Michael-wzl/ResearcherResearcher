"""
Resume parser module.
Extracts structured information from student resumes in PDF, DOCX, and PPTX formats.
Uses text extraction libraries + LLM for structured parsing.
"""

import logging
from pathlib import Path
from typing import Optional

from llm.llm_client import LLMClient
from llm.prompts import PARSE_RESUME

logger = logging.getLogger(__name__)


class ResumeParser:
    """
    Parses student resumes in multiple formats and extracts structured information.
    Supports PDF, DOCX, and PPTX file formats.
    """

    SUPPORTED_FORMATS = {".pdf", ".docx", ".doc", ".pptx", ".ppt"}

    def __init__(self, llm_client: Optional[LLMClient] = None):
        """
        Initialize the resume parser.

        Args:
            llm_client: Optional LLM client for structured extraction.
        """
        self.llm_client = llm_client

    def parse(self, file_path: str) -> dict:
        """
        Parse a resume file and extract structured information.

        Args:
            file_path: Path to the resume file.

        Returns:
            Dictionary with extracted resume data.

        Raises:
            ValueError: If the file format is not supported.
            FileNotFoundError: If the file does not exist.
        """
        path = Path(file_path)

        if not path.exists():
            raise FileNotFoundError(f"Resume file not found: {file_path}")

        suffix = path.suffix.lower()
        if suffix not in self.SUPPORTED_FORMATS:
            raise ValueError(
                f"Unsupported file format: {suffix}. "
                f"Supported: {', '.join(self.SUPPORTED_FORMATS)}"
            )

        # Extract raw text
        raw_text = self._extract_text(path, suffix)
        if not raw_text or not raw_text.strip():
            logger.warning(f"No text extracted from resume: {file_path}")
            return {"_raw_text": "", "_error": "No text could be extracted"}

        result = {"_raw_text": raw_text}

        # Use LLM for structured extraction if available
        if self.llm_client and self.llm_client.is_available():
            try:
                structured = self._llm_parse(raw_text)
                result.update(structured)
            except Exception as e:
                logger.error(f"LLM resume parsing failed: {e}")
                result["_llm_error"] = str(e)

        return result

    def parse_bytes(self, file_bytes: bytes, filename: str) -> dict:
        """
        Parse resume from bytes (e.g., uploaded via Streamlit).

        Args:
            file_bytes: Raw file content as bytes.
            filename: Original filename (used to determine format).

        Returns:
            Dictionary with extracted resume data.
        """
        import tempfile
        import os

        suffix = Path(filename).suffix.lower()
        if suffix not in self.SUPPORTED_FORMATS:
            raise ValueError(
                f"Unsupported file format: {suffix}. "
                f"Supported: {', '.join(self.SUPPORTED_FORMATS)}"
            )

        # Write to temp file and parse
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(file_bytes)
            tmp_path = tmp.name

        try:
            return self.parse(tmp_path)
        finally:
            os.unlink(tmp_path)

    def _extract_text(self, path: Path, suffix: str) -> str:
        """Extract text from a file based on its format."""
        if suffix == ".pdf":
            return self._extract_pdf(path)
        elif suffix in (".docx", ".doc"):
            return self._extract_docx(path)
        elif suffix in (".pptx", ".ppt"):
            return self._extract_pptx(path)
        return ""

    def _extract_pdf(self, path: Path) -> str:
        """Extract text from a PDF file."""
        try:
            import pdfplumber

            text_parts = []
            with pdfplumber.open(str(path)) as pdf:
                for page in pdf.pages:
                    page_text = page.extract_text()
                    if page_text:
                        text_parts.append(page_text)

            return "\n".join(text_parts)

        except ImportError:
            logger.error("pdfplumber not installed. Run: pip install pdfplumber")
            return ""
        except Exception as e:
            logger.error(f"PDF extraction failed: {e}")
            return ""

    def _extract_docx(self, path: Path) -> str:
        """Extract text from a DOCX file."""
        try:
            from docx import Document

            doc = Document(str(path))
            text_parts = []
            for para in doc.paragraphs:
                if para.text.strip():
                    text_parts.append(para.text)

            # Also extract from tables
            for table in doc.tables:
                for row in table.rows:
                    for cell in row.cells:
                        if cell.text.strip():
                            text_parts.append(cell.text)

            return "\n".join(text_parts)

        except ImportError:
            logger.error("python-docx not installed. Run: pip install python-docx")
            return ""
        except Exception as e:
            logger.error(f"DOCX extraction failed: {e}")
            return ""

    def _extract_pptx(self, path: Path) -> str:
        """Extract text from a PPTX file."""
        try:
            from pptx import Presentation

            prs = Presentation(str(path))
            text_parts = []
            for slide in prs.slides:
                for shape in slide.shapes:
                    if shape.has_text_frame:
                        for para in shape.text_frame.paragraphs:
                            text = para.text.strip()
                            if text:
                                text_parts.append(text)

            return "\n".join(text_parts)

        except ImportError:
            logger.error("python-pptx not installed. Run: pip install python-pptx")
            return ""
        except Exception as e:
            logger.error(f"PPTX extraction failed: {e}")
            return ""

    def _llm_parse(self, raw_text: str) -> dict:
        """
        Use LLM to extract structured information from resume text.

        Args:
            raw_text: Raw text extracted from the resume.

        Returns:
            Structured data dict.
        """
        if not self.llm_client:
            return {}

        # Truncate if too long
        max_chars = 8000
        text = raw_text[:max_chars] if len(raw_text) > max_chars else raw_text

        prompt = PARSE_RESUME.format(resume_text=text)

        try:
            response = self.llm_client.chat(
                prompt=prompt,
                system_prompt="You are a precise resume/CV parser. Extract structured data from the resume text. Return ONLY valid JSON.",
                temperature=0.1,
            )

            # Parse JSON response
            import json
            # Try to find JSON in the response
            response = response.strip()
            if response.startswith("```"):
                # Remove markdown code block
                lines = response.split("\n")
                response = "\n".join(lines[1:-1])

            parsed = json.loads(response)
            return parsed

        except (json.JSONDecodeError, Exception) as e:
            logger.error(f"Failed to parse LLM resume response: {e}")
            return {}

    def get_resume_summary(self, resume_data: dict) -> str:
        """
        Generate a concise summary of the resume for use in LLM prompts.

        Args:
            resume_data: Parsed resume data dict.

        Returns:
            A formatted summary string.
        """
        parts = []

        if resume_data.get("name") and resume_data["name"] != "N/A":
            parts.append(f"Name: {resume_data['name']}")
        if resume_data.get("university") and resume_data["university"] != "N/A":
            parts.append(f"University: {resume_data['university']}")
        if resume_data.get("degree") and resume_data["degree"] != "N/A":
            parts.append(f"Degree: {resume_data['degree']}")
        if resume_data.get("gpa") and resume_data["gpa"] != "N/A":
            parts.append(f"GPA: {resume_data['gpa']}")

        interests = resume_data.get("research_interests", [])
        if interests and interests != "N/A":
            parts.append(f"Research Interests: {', '.join(interests) if isinstance(interests, list) else interests}")

        skills = resume_data.get("skills", [])
        if skills and skills != "N/A":
            parts.append(f"Skills: {', '.join(skills[:10]) if isinstance(skills, list) else skills}")

        pubs = resume_data.get("publications", [])
        if pubs and pubs != "N/A":
            parts.append(f"Publications: {', '.join(pubs[:5]) if isinstance(pubs, list) else pubs}")

        experience = resume_data.get("research_experience", [])
        if experience and experience != "N/A":
            parts.append(f"Research Experience: {'; '.join(experience[:3]) if isinstance(experience, list) else experience}")

        return "\n".join(parts) if parts else resume_data.get("_raw_text", "")[:2000]
