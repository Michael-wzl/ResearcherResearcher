# 🎓 ResearcherResearcher

**Your AI-powered assistant for finding and cold-emailing professors.**

ResearcherResearcher helps undergraduate and master's students find summer research opportunities and potential PhD advisors. It automatically collects professor information from reliable sources, analyzes research fit, and generates personalized cold emails.

[中文文档](README_CN.md)

---

## ✨ Features

### 🔍 Professor Research
- Automatically collect professor information from **multiple reliable sources**:
  - Semantic Scholar API (papers, citations, h-index)
  - Google Scholar (academic metrics, publications)
  - University websites (contact info, department, title)
  - Professor homepages (lab members, CV, research areas)
  - DuckDuckGo / SerpAPI (social links, supplementary data)

### 📊 Comprehensive Data Collection (34 Fields)
- **Basic Info**: University, department, lab, name, title, location
- **Links**: Personal website, CV, Google Scholar, LinkedIn, Twitter/X, ResearchGate
- **Education**: Undergraduate school, graduate/PhD/postdoc schools, join date
- **Research**: Research areas, recent papers, academic interests
- **Impact**: h-index, total citations, 5-year citations, first-author ratio
- **Students**: Student count, nationality Top 3, accepting students status
- **Cold Email Strategy**: Research overlap score, key points, draft email, talking points
- **Management**: Processing status, data confidence, notes, timestamps

### 🤖 AI-Powered Analysis
- Research area summarization from recent papers
- Student nationality analysis from lab member names
- Research overlap scoring between student and professor
- Personalized cold email generation
- Data confidence assessment

### 👤 User System
- Individual user accounts with data isolation
- Each user gets their own SQLite database and Excel output
- User preference settings (output language, etc.)
- Search memory for context retention across sessions

### 📄 Resume Support
- Upload resumes in **PDF, DOCX, PPTX** formats
- AI-powered structured information extraction
- Enables research overlap scoring and personalized email generation

### 📥 Excel Export
- Professional formatted Excel output
- Auto-merge updates for the same professor
- Status tracking: Pending → Contacted → Replied → Interview → Done

---

## 🚀 Quick Start

### Prerequisites
- Python 3.10+
- Alibaba DashScope API key ([Get one here](https://dashscope.aliyun.com/))

### Installation

```bash
# Clone the repository
git clone https://github.com/yourusername/ResearcherResearcher.git
cd ResearcherResearcher

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Set up environment variables
cp .env.example .env
# Edit .env and add your DASHSCOPE_API_KEY
```

### Configuration

Edit the `.env` file:

```env
# Required: Alibaba DashScope API key for Qwen LLM
DASHSCOPE_API_KEY=your_api_key_here

# Optional: SerpAPI key for Google search (DuckDuckGo is used by default)
SERP_API_KEY=

# Optional: Customize rate limits, cache TTL, etc.
```

### Run

```bash
streamlit run app.py
```

Open your browser at `http://localhost:8501`.

---

## 📖 Usage Guide

### 1. Register & Login
Create an account on the login page. Each user's data is fully isolated.

### 2. Upload Resume (Optional but Recommended)
Navigate to "📄 Upload Resume" and upload your CV. This enables:
- Research overlap scoring
- Personalized cold email generation
- Better professor-student matching

### 3. Research a Professor
Navigate to "🔍 Research Professor" and enter:
- **Professor Name** (required)
- **University** (recommended for disambiguation)
- **Department** (optional)
- **Homepage URL** (optional, speeds up data collection)

### 4. Research from URL
Navigate to "🌐 Research from URL" and enter a department or lab page URL. The system will automatically discover and research all professors on the page.

### 5. View & Manage Results
Navigate to "📊 My Professors" to:
- View all researched professors in a table
- Search and filter by name, university, or research area
- Update processing status (Pending → Contacted → Replied → Done)
- Add notes
- Export to Excel

---

## 🏗️ Architecture

```
ResearcherResearcher/
├── app.py                       # Streamlit web application
├── config.py                    # Global configuration
├── core/
│   ├── user_manager.py          # User authentication & preferences
│   ├── data_manager.py          # SQLite + Excel data management
│   ├── professor_researcher.py  # Main research orchestrator
│   └── resume_parser.py         # Multi-format resume parsing
├── collectors/
│   ├── base_collector.py        # Base class with rate limiting & caching
│   ├── semantic_scholar_collector.py
│   ├── google_scholar_collector.py
│   ├── university_scraper.py
│   ├── homepage_parser.py
│   └── web_search_collector.py
├── llm/
│   ├── llm_client.py            # Qwen (DashScope) LLM client
│   └── prompts.py               # Prompt templates
├── utils/
│   ├── rate_limiter.py          # Per-source rate limiting
│   ├── cache.py                 # File-based caching
│   └── helpers.py               # Common utilities
├── data/                        # User data (gitignored)
│   ├── accounts.db              # User accounts database
│   ├── cache/                   # Request cache
│   └── users/{username}/        # Per-user isolated data
│       ├── professors.db
│       └── professors.xlsx
└── tests/
```

---

## ⚙️ Data Sources & Rate Limiting

| Source | Type | Rate Limit | Notes |
|--------|------|------------|-------|
| Semantic Scholar | Official API | 0.5-1.5s between requests | Primary paper data source |
| Google Scholar | scholarly library | 5-10s between requests | May be blocked if overused |
| University Websites | Web scraping | 2-5s between requests | Varies by site |
| DuckDuckGo | Web search | 3-7s between requests | Fallback for missing data |
| SerpAPI | Google Search API | 3-7s between requests | Optional, requires API key |

All requests use:
- Random User-Agent rotation
- Configurable delay with jitter
- File-based caching (24h TTL)
- Automatic retry with exponential backoff

---

## 🔒 Data Confidence Levels

| Level | Meaning |
|-------|---------|
| 🟢 Verified | Data from official sources (university website, academic APIs) |
| 🟡 Inferred | Extracted by AI from unstructured text, or from indirect sources |
| 🔴 Unverified | Could not be verified from any reliable source |

---

## 🗺️ Roadmap

### V2 (Planned)
- [ ] Follow-up email management & tracking
- [ ] Dashboard with statistics and timeline
- [ ] Batch scanning by university ranking range
- [ ] Proxy pool support for heavy scraping
- [ ] Student placement tracking
- [ ] Grant/funding information
- [ ] Lab size trend analysis
- [ ] Docker deployment

---

## 📝 License

This project is for educational and personal use. Please respect the terms of service of all data sources.

---

## ⚠️ Disclaimer

- All factual information is collected from public sources. The system does NOT fabricate any data.
- AI-generated content (cold emails, analysis) should be reviewed and personalized before use.
- Please use this tool responsibly and respect rate limits of external services.
- This tool is not affiliated with any university or academic institution.
