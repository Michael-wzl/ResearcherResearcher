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

Notes:

- In some corporate or campus networks (or when using an HTTP proxy), requests to external LLM services (e.g. Alibaba DashScope) or academic sites (e.g. Google Scholar) may be intercepted or handled incompatibly by the proxy/firewall, which can cause connection issues such as TLS/SSL tunnel termination. If you see connection errors when running the app, consider setting a NO_PROXY for the specific host before starting the application:

```bash
# Example: bypass proxy for DashScope
export NO_PROXY=dashscope.aliyuncs.com
export no_proxy=dashscope.aliyuncs.com
```

- Google Scholar is sensitive to automated scraping and may block or throttle requests. The project treats Google Scholar as a secondary/optional data source; for more robust academic data consider using Semantic Scholar, CrossRef, or paid SERP APIs (e.g. SerpAPI).


### Run

```bash
streamlit run app.py
```

Open your browser at `http://localhost:8501`.

---

## 部署与代理设置（重要）

在多用户或服务器环境中（尤其是在公司/校园网络、使用系统级 VPN 或本地代理工具时），系统和终端/服务进程可能存在不同的代理/路由配置。为避免如下问题：

- 浏览器可以访问外部站点但终端/后台服务不能；
- 代理对 TLS CONNECT 隧道造成中断，影响 LLM（DashScope）或其它 API 调用；

请在部署环境中显式设置代理相关环境变量，并对需要直连的主机设置 `NO_PROXY`。下面给出常用示例（请根据你的代理类型/端口调整）：

1) 临时在 shell 中设置（仅当前会话有效）

```bash
# 通过本地 SOCKS5 隧道访问外网（例如本地代理监听 127.0.0.1:9674）
export ALL_PROXY="socks5h://127.0.0.1:9674"
export HTTP_PROXY="http://127.0.0.1:9674"
export HTTPS_PROXY="http://127.0.0.1:9674"

# 保证 DashScope 直连（避免代理干扰 TLS）
export NO_PROXY=dashscope.aliyuncs.com
export no_proxy=dashscope.aliyuncs.com
```

2) systemd 服务示例（Linux 服务器）

Create: `/etc/systemd/system/researcherresearcher.service`

```ini
[Unit]
Description=ResearcherResearcher Streamlit App

[Service]
Type=simple
User=youruser
WorkingDirectory=/path/to/ResearcherResearcher
Environment="ALL_PROXY=socks5h://127.0.0.1:9674"
Environment="HTTP_PROXY=http://127.0.0.1:9674"
Environment="HTTPS_PROXY=http://127.0.0.1:9674"
Environment="NO_PROXY=dashscope.aliyuncs.com"
ExecStart=/path/to/venv/bin/streamlit run /path/to/ResearcherResearcher/app.py --server.port 8501
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

然后启用并启动：

```bash
sudo systemctl daemon-reload
sudo systemctl enable researcherresearcher
sudo systemctl start researcherresearcher
```

3) macOS launchd / launchctl 示例（将环境变量写入 plist）

在 macOS 上用 LaunchAgent 可以在 `~/Library/LaunchAgents/` 下创建 plist，示例（`com.example.researcherresearcher.plist`）中包含 `EnvironmentVariables`：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd"> 
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.example.researcherresearcher</string>
  <key>ProgramArguments</key>
  <array>
    <string>/path/to/venv/bin/streamlit</string>
    <string>run</string>
    <string>/path/to/ResearcherResearcher/app.py</string>
    <string>--server.port</string>
    <string>8501</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>ALL_PROXY</key>
    <string>socks5h://127.0.0.1:9674</string>
    <key>HTTP_PROXY</key>
    <string>http://127.0.0.1:9674</string>
    <key>HTTPS_PROXY</key>
    <string>http://127.0.0.1:9674</string>
    <key>NO_PROXY</key>
    <string>dashscope.aliyuncs.com</string>
  </dict>
  <key>RunAtLoad</key>
  <true/>
</dict>
</plist>
```

加载：

```bash
launchctl load ~/Library/LaunchAgents/com.example.researcherresearcher.plist
```

4) Docker 示例

Dockerfile（示例片段）

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY . /app
RUN pip install -r requirements.txt
ENV ALL_PROXY="socks5h://127.0.0.1:9674"
ENV HTTP_PROXY="http://127.0.0.1:9674"
ENV HTTPS_PROXY="http://127.0.0.1:9674"
ENV NO_PROXY="dashscope.aliyuncs.com"
CMD ["streamlit", "run", "app.py", "--server.port", "8501"]
```

或使用 `docker run` 时传入环境变量：

```bash
docker run -e ALL_PROXY="socks5h://127.0.0.1:9674" -e NO_PROXY="dashscope.aliyuncs.com" -p 8501:8501 researcherresearcher:latest
```

5) 验证（常见排查步骤）

- 在服务运行的 shell 中检查环境变量：
  ```bash
  env | egrep -i "proxy|no_proxy"
  ```
- 用 curl 验证外网连通性（通过代理与直连）：
  ```bash
  # 直连（应能重现超时，取决于你的网络）
  curl -v -L 'https://scholar.google.com' --max-time 15 || true

  # 通过本地 SOCKS5 代理（如果本地代理可用，应该成功）
  curl -v -L --socks5-hostname 127.0.0.1:9674 'https://scholar.google.com' --max-time 15 || true
  ```

注意：如果你希望给 LLM（DashScope）保持直连，请务必把 DashScope 域名加入 `NO_PROXY`，否则代理可能会在 TLS 隧道阶段中断连接并导致类似 `UNEXPECTED_EOF_WHILE_READING` 的错误。


---

## 📖 Usage Guide

### 1. Register & Login
Create an account on the login page. Each user's data is fully isolated.

### 2. Upload Resume (Optional but Recommended)
Navigate to "📄 Upload Resume" and upload your CV. This enables:
- Research overlap scoring
- Personalized cold email generation
- Better professor-student matching
- Archived copies of each uploaded resume can be downloaded or deleted later on the same page

### 3. Research a Professor
Navigate to "🔍 Research Professor" and enter:
- **Professor Name** (required)
- **University** (recommended for disambiguation)
- **Department** (optional)
- **Homepage URL** (optional, speeds up data collection)

### 4. Research from URL
Navigate to "🌐 Research from URL" and enter one or more of the following fields:
- **University / Department Listing URL** — a page that lists multiple faculty members (batch mode: all professors found will be researched)
- **Staff Website URL** — a university staff profile page for a single professor
- **Personal Homepage URL** — the professor's personal or lab website
- **Professor Name** (optional) — in batch mode this filters the listing; in single-professor mode it seeds the research

The system uses a **university-specific adapter** architecture to optimise parsing for known institutions (e.g. HKU). For unknown sites it falls back to a generic heuristic scraper. After HTML extraction, an **LLM validation step** checks and corrects extracted fields based on reliability metadata, then fills any remaining gaps from Semantic Scholar, Google Scholar, and web search.

### 5. View & Manage Results
Navigate to "📊 My Professors" to. In the sidebar the **Total Professors** number itself is clickable – just tap the count and you’ll be taken to the page.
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
│   ├── university_scraper.py    # Generic heuristic university page scraper
│   ├── homepage_parser.py
│   ├── web_search_collector.py
│   └── university_adapters/     # Extensible university-specific adapters
│       ├── __init__.py          # Adapter registry & get_adapter()
│       ├── base_adapter.py      # Abstract base with field reliability API
│       ├── generic_adapter.py   # Fallback wrapping UniversityScraper
│       └── hku_adapter.py       # HKU-specific adapter (example)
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
