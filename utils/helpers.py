"""
Common helper functions used across the project.
"""

import re
import random
import logging
from typing import Optional
from datetime import datetime

import config

logger = logging.getLogger(__name__)


def get_random_user_agent() -> str:
    """Return a random User-Agent string for HTTP requests."""
    return random.choice(config.USER_AGENTS)


def get_request_headers(extra_headers: Optional[dict] = None) -> dict:
    """
    Build HTTP request headers with a random User-Agent.

    Args:
        extra_headers: Additional headers to include.

    Returns:
        A dictionary of HTTP headers.
    """
    headers = {
        "User-Agent": get_random_user_agent(),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
    }
    if extra_headers:
        headers.update(extra_headers)
    return headers


def clean_text(text: str) -> str:
    """
    Clean and normalize text content from web pages.

    Args:
        text: Raw text to clean.

    Returns:
        Cleaned text with normalized whitespace.
    """
    if not text:
        return ""
    # Remove extra whitespace
    text = re.sub(r"\s+", " ", text)
    # Remove leading/trailing whitespace
    text = text.strip()
    return text


def extract_email(text: str) -> Optional[str]:
    """
    Extract the first email address from text.

    Args:
        text: Text that may contain an email address.

    Returns:
        The first email address found, or None.
    """
    if not text:
        return None
    pattern = r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"
    match = re.search(pattern, text)
    return match.group(0) if match else None


def extract_emails(text: str) -> list[str]:
    """
    Extract all email addresses from text.

    Args:
        text: Text that may contain email addresses.

    Returns:
        A list of email addresses found.
    """
    if not text:
        return []
    pattern = r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"
    return re.findall(pattern, text)


def extract_urls(text: str) -> list[str]:
    """
    Extract all URLs from text.

    Args:
        text: Text that may contain URLs.

    Returns:
        A list of URLs found.
    """
    if not text:
        return []
    pattern = r"https?://[^\s<>\"')\]]+"
    return re.findall(pattern, text)


def normalize_university_name(name: str) -> str:
    """
    Normalize university names for consistent matching.

    Args:
        name: Raw university name.

    Returns:
        Normalized university name.
    """
    if not name:
        return ""
    # Common abbreviations
    replacements = {
        "MIT": "Massachusetts Institute of Technology",
        "CMU": "Carnegie Mellon University",
        "UCLA": "University of California, Los Angeles",
        "UIUC": "University of Illinois Urbana-Champaign",
        "UC Berkeley": "University of California, Berkeley",
        "UCB": "University of California, Berkeley",
        "Stanford": "Stanford University",
        "Harvard": "Harvard University",
        "Caltech": "California Institute of Technology",
        "Georgia Tech": "Georgia Institute of Technology",
        "GT": "Georgia Institute of Technology",
        "UMich": "University of Michigan",
        "UW": "University of Washington",
        "ETH": "ETH Zurich",
        "NUS": "National University of Singapore",
        "NTU": "Nanyang Technological University",
        "THU": "Tsinghua University",
        "PKU": "Peking University",
    }

    name_stripped = name.strip()
    if name_stripped.upper() in {k.upper() for k in replacements}:
        for k, v in replacements.items():
            if name_stripped.upper() == k.upper():
                return v
    return name_stripped


def normalize_professor_name(name: str) -> str:
    """
    Normalize professor names for consistent matching.

    Args:
        name: Raw professor name.

    Returns:
        Normalized name (Title Case, trimmed).
    """
    if not name:
        return ""
    cleaned = name.strip()
    # Remove common prefixes/titles at the start (Prof., Dr., etc.)
    cleaned = re.sub(r'^(?:prof(?:essor)?\.?|dr\.?|mr\.?|ms\.?|mrs\.?|miss\.?|prof)\s+', '', cleaned, flags=re.IGNORECASE)

    # Remove parenthetical content and trailing descriptors like building/room codes
    # e.g. "(on leave)", "CB-403", "Room 123", "Dept. of ..."
    cleaned = re.sub(r"\(.*?\)", "", cleaned)
    cleaned = re.sub(r"\b[A-Z]{1,4}-\d{1,4}\b", "", cleaned)  # building-room like CB-403
    cleaned = re.sub(r"\bRoom\s*\d{1,4}\b", "", cleaned, flags=re.IGNORECASE)

    # Remove common academic suffixes / job titles that may appear after the name
    suffix_patterns = [
        r"\b(?:Assistant|Associate|Full|Emeritus|Adjunct|Visiting|Senior|Junior|Distinguished)\s+Professor\b",
        r"\b(?:Assistant|Associate|Senior|Lecturer|Research)\b",
        r"\bProfessor\b",
        r"\bFaculty\b",
    ]
    for pat in suffix_patterns:
        cleaned = re.sub(pat, '', cleaned, flags=re.IGNORECASE)

    # Remove extra separators and stray punctuation
    cleaned = re.sub(r"[-|—|–|·]+", ' ', cleaned)
    cleaned = re.sub(r"[\/:]+", ' ', cleaned)
    cleaned = re.sub(r"\s+", ' ', cleaned).strip()

    # If the name contains a comma (e.g. "CHOW, Ka Ho"), preserve its case for surname-first forms
    if ',' in cleaned:
        parts = [p.strip() for p in cleaned.split(',') if p.strip()]
        if len(parts) >= 2:
            surname = parts[0]
            given = parts[1]
            # Preserve surname as-is (often uppercase on pages), title-case the given names
            return f"{surname}, {given.title()}"

    # Fallback: return title-cased cleaned string
    return cleaned.title()


def get_current_timestamp() -> str:
    """Return the current timestamp as an ISO format string."""
    return datetime.now().isoformat(timespec="seconds")


def truncate_text(text: str, max_length: int = 500) -> str:
    """
    Truncate text to a maximum length, adding '...' if truncated.

    Args:
        text: Text to truncate.
        max_length: Maximum allowed length.

    Returns:
        Truncated text.
    """
    if not text or len(text) <= max_length:
        return text or ""
    return text[:max_length - 3] + "..."


def safe_get(data: dict, *keys, default=None):
    """
    Safely navigate nested dictionaries.

    Args:
        data: The dictionary to navigate.
        *keys: Keys to traverse.
        default: Default value if key is not found.

    Returns:
        The value found or the default.
    """
    current = data
    for key in keys:
        if isinstance(current, dict):
            current = current.get(key, default)
        else:
            return default
    return current


def setup_logging(level: str = "INFO"):
    """
    Configure logging for the application.

    Args:
        level: Logging level string (e.g., "INFO", "DEBUG").
    """
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric_level,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    # return the root logger for convenience/tests
    return logging.getLogger()
