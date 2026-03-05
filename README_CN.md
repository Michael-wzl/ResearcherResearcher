# 🎓 ResearcherResearcher

**AI 驱动的套磁助手，帮你找到合适的教授并撰写套磁邮件。**

ResearcherResearcher 帮助本科生和硕士生寻找暑期科研机会和潜在的博士导师。它能够从可靠来源自动收集教授信息、分析研究方向匹配度，并生成个性化的套磁邮件。

[English Documentation](README.md)

---

## ✨ 功能特性

### 🔍 教授信息研究
- 从**多个可靠来源**自动收集教授信息：
  - Semantic Scholar API（论文、引用、h-index）
  - Google Scholar（学术指标、出版物）
  - 大学官网（联系方式、院系、职称）
  - 教授个人主页（实验室成员、CV、研究方向）
  - DuckDuckGo / SerpAPI（社交链接、补充数据）

### 📊 全面的数据收集（34 个字段）
- **基本信息**：大学、院系、实验室、姓名、职称、所在城市
- **链接**：个人主页、CV、Google Scholar、LinkedIn、Twitter/X、ResearchGate
- **教育背景**：本科院校、研究生/博士/博后院校、入职时间
- **研究**：研究方向、最近论文、学术兴趣
- **影响力**：h-index、总引用数、近5年引用数、一作论文比例
- **学生情况**：学生数量、学生国籍 Top 3、是否招生
- **套磁策略**：研究匹配度评分、套磁重点、邮件草稿、谈话要点
- **管理**：处理状态、数据可信度、备注、时间戳

### 🤖 AI 驱动的分析
- 根据近期论文总结研究方向
- 从实验室成员名单分析学生国籍
- 学生-教授研究匹配度评分
- 个性化套磁邮件生成
- 数据可信度评估

### 👤 用户体系
- 独立用户账号，数据完全隔离
- 每个用户拥有独立的 SQLite 数据库和 Excel 输出
- 用户偏好设置（输出语言等）
- 搜索记忆功能，跨会话保持上下文

### 📄 简历支持
- 支持上传 **PDF、DOCX、PPTX** 格式的简历
- AI 驱动的结构化信息提取
- 启用研究匹配度评分和个性化邮件生成

### 📥 Excel 导出
- 专业格式化的 Excel 输出
- 同一教授自动合并更新
- 状态跟踪：待处理 → 已联系 → 已回复 → 面试中 → 完成

---

## 🚀 快速开始

### 前置要求
- Python 3.10+
- 阿里云 DashScope API 密钥（[在此获取](https://dashscope.aliyun.com/)）

### 安装

```bash
# 克隆仓库
git clone https://github.com/yourusername/ResearcherResearcher.git
cd ResearcherResearcher

# 创建虚拟环境
python -m venv venv
source venv/bin/activate  # Windows 系统: venv\Scripts\activate

# 安装依赖
pip install -r requirements.txt

# 设置环境变量
cp .env.example .env
# 编辑 .env 文件，添加你的 DASHSCOPE_API_KEY
```

### 配置

编辑 `.env` 文件：

```env
# 必需：阿里云 DashScope API 密钥（用于通义千问 LLM）
DASHSCOPE_API_KEY=your_api_key_here

# 可选：SerpAPI 密钥（用于 Google 搜索，默认使用 DuckDuckGo）
SERP_API_KEY=

# 可选：自定义频率限制、缓存有效期等
```

注意事项：
- 在某些公司/校园网络或使用 HTTP 代理的环境中，对外部 LLM 服务（例如阿里 DashScope）或学术站点（例如 Google Scholar）的请求可能被代理/防火墙拦截或以不兼容的方式处理，导致连接异常（如 SSL/TLS 隧道中断）。如果你在运行时遇到类似问题，请在启动应用前设置直连：

```bash
# 让本机直连 DashScope（仅示例）
export NO_PROXY=dashscope.aliyuncs.com
export no_proxy=dashscope.aliyuncs.com
```

- Google Scholar 对自动化抓取非常敏感，可能会封 IP 或要求验证码。项目默认将 Google Scholar 作为**次要/可选**来源；若需要更稳定的学术数据，建议使用 Semantic Scholar 或付费的学术/搜索 API（例如 SerpAPI）。


### 运行

```bash
streamlit run app.py
```

在浏览器中打开 `http://localhost:8501`。

---

## 📖 使用指南

### 1. 注册与登录
在登录页面创建账号。每个用户的数据完全隔离。

### 2. 上传简历（可选但推荐）
前往"📄 上传简历"页面上传你的 CV。上传后可启用：
- 研究匹配度评分
- 个性化套磁邮件生成
- 更精准的教授-学生匹配
- 上传的简历会被存档，可在页面中下载或删除

### 3. 研究单个教授
前往"🔍 研究教授"页面，输入：
- **教授姓名**（必填）
- **大学名称**（推荐，用于消歧义）
- **院系**（可选）
- **个人主页 URL**（可选，可加速数据收集）

### 4. 从 URL 研究
前往"🌐 从 URL 研究"页面，输入以下一个或多个字段：
- **大学/院系列表页 URL** — 列出多位教授的页面（批量模式：将自动研究页面上所有教授）
- **Staff Website URL** — 大学官方的教授个人页面
- **个人主页 URL** — 教授自己的个人网站或实验室主页
- **教授姓名**（可选）— 批量模式下用于过滤列表；单人模式下作为搜索种子

系统使用**大学专用适配器（Adapter）**架构来优化已知院校（如 HKU）的页面解析。对于未知站点，会回退到通用启发式抓取器。HTML 提取后，**LLM 验证步骤**会根据可靠度元数据检查并修正提取到的字段，然后从 Semantic Scholar、Google Scholar 和网页搜索中补充缺失信息。

### 5. 查看与管理结果
前往"📊 我的教授"页面。侧边栏中的 **总教授数** 本身就是一个按钮，点击数字即可跳转。
- 在表格中查看所有已研究的教授
- 按姓名、大学或研究方向搜索筛选
- 更新处理状态（待处理 → 已联系 → 已回复 → 完成）
- 添加备注
- 导出到 Excel

---

## 🏗️ 项目架构

```
ResearcherResearcher/
├── app.py                       # Streamlit Web 应用
├── config.py                    # 全局配置
├── core/
│   ├── user_manager.py          # 用户认证与偏好
│   ├── data_manager.py          # SQLite + Excel 数据管理
│   ├── professor_researcher.py  # 主研究协调器
│   └── resume_parser.py         # 多格式简历解析
├── collectors/
│   ├── base_collector.py        # 基类（含频率限制与缓存）
│   ├── semantic_scholar_collector.py
│   ├── google_scholar_collector.py
│   ├── university_scraper.py    # 通用启发式大学网页抓取器
│   ├── homepage_parser.py
│   ├── web_search_collector.py
│   └── university_adapters/     # 可扩展的大学专用适配器
│       ├── __init__.py          # 适配器注册表 & get_adapter()
│       ├── base_adapter.py      # 抽象基类，含字段可靠度 API
│       ├── generic_adapter.py   # 回退适配器，封装 UniversityScraper
│       └── hku_adapter.py       # HKU 专用适配器（示例）
├── llm/
│   ├── llm_client.py            # 通义千问 (DashScope) LLM 客户端
│   └── prompts.py               # 提示词模板
├── utils/
│   ├── rate_limiter.py          # 按来源频率限制
│   ├── cache.py                 # 基于文件的缓存
│   └── helpers.py               # 通用工具函数
├── data/                        # 用户数据（已 gitignore）
│   ├── accounts.db              # 用户账号数据库
│   ├── cache/                   # 请求缓存
│   └── users/{username}/        # 每个用户隔离的数据
│       ├── professors.db
│       └── professors.xlsx
└── tests/
```

---

## ⚙️ 数据来源与频率控制

| 来源 | 类型 | 请求间隔 | 备注 |
|------|------|---------|------|
| Semantic Scholar | 官方 API | 0.5-1.5 秒 | 主要论文数据来源 |
| Google Scholar | scholarly 库 | 5-10 秒 | 过度使用可能被封 |
| 大学官网 | 网页抓取 | 2-5 秒 | 因站点而异 |
| DuckDuckGo | 网页搜索 | 3-7 秒 | 缺失数据的补充来源 |
| SerpAPI | Google 搜索 API | 3-7 秒 | 可选，需要 API 密钥 |

所有请求均使用：
- 随机 User-Agent 轮换
- 可配置的延迟和抖动
- 基于文件的缓存（24 小时 TTL）
- 指数退避自动重试

---

## 🔒 数据可信度等级

| 等级 | 含义 |
|------|------|
| 🟢 已验证 (Verified) | 数据来自官方来源（大学官网、学术 API） |
| 🟡 推断 (Inferred) | 由 AI 从非结构化文本提取，或来自间接来源 |
| 🔴 未验证 (Unverified) | 无法从任何可靠来源验证 |

---

## 🗺️ 路线图

### V2（计划中）
- [ ] Follow-up 邮件管理与跟踪
- [ ] 统计仪表板和时间线视图
- [ ] 按大学排名范围批量扫描
- [ ] 代理池支持
- [ ] 学生去向跟踪
- [ ] 基金/资助信息
- [ ] 实验室规模变化趋势
- [ ] Docker 部署

---

## 📝 许可证

本项目仅供教育和个人使用。请遵守所有数据来源的服务条款。

---

## ⚠️ 免责声明

- 所有事实信息均来自公开来源，系统**不会**伪造任何数据。
- AI 生成的内容（套磁邮件、分析）在使用前应进行审查和个性化修改。
- 请负责任地使用此工具，遵守外部服务的频率限制。
- 本工具与任何大学或学术机构无关。
