"""
Global configuration for ResearcherResearcher.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# ============================================================
# Base paths
# ============================================================
PROJECT_ROOT = Path(__file__).parent
DATA_DIR = PROJECT_ROOT / "data"
USERS_DATA_DIR = DATA_DIR / "users"
CACHE_DIR = DATA_DIR / "cache"

# Ensure data directories exist
USERS_DATA_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# ============================================================
# LLM Configuration
# ============================================================
DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen-plus")
LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "4096"))
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.7"))

# ============================================================
# Search Configuration
# ============================================================
SERP_API_KEY = os.getenv("SERP_API_KEY", "")

# ============================================================
# Rate Limiting Configuration
# ============================================================
# Default delay range (seconds) between requests
RATE_LIMIT_MIN_DELAY = float(os.getenv("RATE_LIMIT_MIN_DELAY", "3.0"))
RATE_LIMIT_MAX_DELAY = float(os.getenv("RATE_LIMIT_MAX_DELAY", "8.0"))

# Per-source rate limits (seconds)
RATE_LIMITS = {
    "google_scholar": {"min_delay": 5.0, "max_delay": 10.0},
    "semantic_scholar": {"min_delay": 0.5, "max_delay": 1.5},
    "university_website": {"min_delay": 2.0, "max_delay": 5.0},
    "web_search": {"min_delay": 3.0, "max_delay": 7.0},
    "homepage": {"min_delay": 2.0, "max_delay": 5.0},
}

# ============================================================
# User-Agent Rotation
# ============================================================
USER_AGENTS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
    "Mozilla/5.0 (X11; Linux x86_64; rv:121.0) Gecko/20100101 Firefox/121.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36 Edg/119.0.0.0",
]

# ============================================================
# Cache Configuration
# ============================================================
CACHE_TTL_HOURS = int(os.getenv("CACHE_TTL_HOURS", "24"))

# ============================================================
# Application Settings
# ============================================================
APP_PORT = int(os.getenv("APP_PORT", "8501"))
APP_HOST = os.getenv("APP_HOST", "localhost")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
DEFAULT_OUTPUT_LANGUAGE = os.getenv("DEFAULT_OUTPUT_LANGUAGE", "English")

# ============================================================
# Professor record fields definition
# ============================================================
PROFESSOR_FIELDS = {
    # Basic Information
    "university": "University / Institution",
    "department": "Department",
    "lab": "Lab / Research Group",
    "name": "Professor Name",
    "title": "Title (e.g., Assistant/Associate/Full Professor)",
    "university_location": "University Location (City, State/Country)",

    # Links
    "homepage": "Personal Homepage",
    "personal_website": "Staff Website",
    "cv_link": "CV Link",
    "google_scholar_url": "Google Scholar URL",
    "contact_email": "Contact Email",
    "linkedin_url": "LinkedIn URL",
    "twitter_url": "Twitter / X URL",
    "researchgate_url": "ResearchGate URL",

    # Education Background
    "undergrad_school": "Undergraduate School",
    "grad_school": "Graduate / PhD / Postdoc School(s)",
    "join_date": "When Joined Current Institution",

    # Research
    "research_areas": "Research Areas",
    "recent_papers": "Recent Papers (Title + Year)",
    "academic_interest": "Research Interest Summary",

    # Impact
    "h_index": "h-index",
    "total_citations": "Total Citations",
    "recent_5yr_citations": "Recent 5-Year Citations",
    "first_author_ratio": "First-Author Paper Ratio",

    # Students
    "student_count": "Current Student Count",
    "student_nationalities_top3": "Student Nationalities Top 3",
    "accepting_students": "Accepting Students (Yes/No/Unknown)",

    # Cold Email Strategy
    "research_overlap_score": "Research Overlap Score (0-100)",
    "email_key_points": "Cold Email Key Points",
    "draft_email": "Draft Cold Email",
    "talking_points": "Talking Points (Specific Papers/Projects)",

    # Management
    "status": "Processing Status",
    "data_confidence": "Data Confidence (Verified/Inferred/Unverified)",
    "notes": "Notes",
    "created_at": "Created At",
    "updated_at": "Updated At",
}

# Status options for the processing status field
STATUS_OPTIONS = ["Pending", "Contacted", "Replied", "Interview", "Done", "Skipped"]

# Data confidence levels
CONFIDENCE_LEVELS = ["Verified", "Inferred", "Unverified"]
