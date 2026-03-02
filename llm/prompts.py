"""
Prompt templates for LLM interactions.
All prompts are in English as per project requirements.
"""

# ============================================================
# System Prompts
# ============================================================

SYSTEM_PROMPT_RESEARCHER = """You are ResearcherResearcher, an expert academic advisor who helps \
students find potential PhD advisors and research opportunities. You have deep knowledge of \
academia, cold emailing professors, and evaluating research fit.

Your responses should be:
- Factual and based on provided data (never fabricate information)
- Practical and actionable
- Professional in tone
- Focused on helping students succeed in their academic outreach

When analyzing professor information, be thorough but concise. When generating cold emails, \
make them personalized and compelling."""

SYSTEM_PROMPT_PARSER = """You are a precise information extraction assistant. Your job is to \
extract structured data from unstructured web page content. 

Rules:
- Only extract information that is explicitly stated in the provided text
- If a piece of information is not found, return "N/A"
- Do not guess or fabricate any information
- Return data in the exact JSON format requested"""

# ============================================================
# Information Extraction Prompts
# ============================================================

EXTRACT_PROFESSOR_INFO = """Extract the following information about the professor from the \
provided web page content. Return ONLY a valid JSON object with these fields:

{{
    "name": "Full name of the professor",
    "title": "Academic title (e.g., Assistant Professor, Associate Professor, Full Professor)",
    "department": "Department name",
    "university": "University / Institution name",
    "lab": "Lab or research group name",
    "contact_email": "Email address",
    "personal_website": "Personal website URL",
    "cv_link": "CV / Resume link",
    "research_areas": "Comma-separated research areas",
    "academic_interest": "Research interests or topics they are working on",
    "join_date": "When they joined the current institution",
    "undergrad_school": "Undergraduate institution",
    "grad_school": "Graduate / PhD / Postdoc institution(s)",
    "linkedin_url": "LinkedIn profile URL",
    "twitter_url": "Twitter / X profile URL",
    "researchgate_url": "ResearchGate profile URL",
    "accepting_students": "Yes/No/Unknown - whether they are accepting new students",
    "student_info": "Any information about current students or lab members"
}}

For any field where information is not available, use "N/A".

Web page content:
---
{page_content}
---"""

EXTRACT_STUDENT_NATIONALITIES = """Analyze the following list of student/lab member names and \
estimate the most likely nationalities based on name patterns. This is for understanding the \
diversity of a research lab.

Return ONLY a valid JSON object:
{{
    "total_students": <number>,
    "nationalities_top3": ["Country1", "Country2", "Country3"],
    "nationality_distribution": {{"Country": count, ...}},
    "confidence": "High/Medium/Low"
}}

Student/Lab member names:
---
{student_names}
---"""

# ============================================================
# Analysis Prompts
# ============================================================

ANALYZE_RESEARCH_AREAS = """Based on the following recent papers by Professor {professor_name}, \
summarize their current research focus areas in 2-3 sentences. Also list the top 3-5 specific \
research topics.

Return ONLY a valid JSON object:
{{
    "summary": "2-3 sentence summary of research focus",
    "top_topics": ["topic1", "topic2", "topic3"],
    "trending_direction": "Brief note on any apparent shift in research direction"
}}

Recent papers:
---
{papers}
---"""

ANALYZE_RESEARCH_OVERLAP = """You are evaluating the research fit between a student and a \
professor. Based on the student's resume/CV and the professor's research profile, provide a \
match analysis.

Return ONLY a valid JSON object:
{{
    "overlap_score": <0-100 integer>,
    "matching_areas": ["area1", "area2"],
    "gaps": ["What the student lacks relative to the professor's work"],
    "strengths": ["What makes the student a good fit"],
    "talking_points": ["Specific papers or projects to mention in the cold email"],
    "recommendation": "Brief recommendation on whether to proceed with cold email"
}}

Student Resume:
---
{resume_text}
---

Professor Research Profile:
- Name: {professor_name}
- University: {university}
- Research Areas: {research_areas}
- Recent Papers: {recent_papers}
---"""

# ============================================================
# Cold Email Generation Prompts
# ============================================================

GENERATE_COLD_EMAIL = """Write a professional cold email from a student to Professor \
{professor_name} at {university}. The email should express interest in joining their research \
group.

Requirements:
- Keep it concise (under 250 words)
- Mention specific research interests that align with the professor's work
- Reference 1-2 specific recent papers by the professor
- Briefly highlight the student's relevant background
- Be professional but not overly formal
- Include a clear ask (e.g., meeting, summer research, PhD position)
- Write in {language}

Professor Information:
- Name: {professor_name}
- University: {university}
- Department: {department}
- Research Areas: {research_areas}
- Recent Papers: {recent_papers}

Student Information:
{student_info}

Key Talking Points to Include:
{talking_points}

Return ONLY the email text (subject line + body), formatted as:
Subject: [subject line]

[email body]"""

GENERATE_EMAIL_KEY_POINTS = """Based on the following professor profile and student background, \
suggest 3-5 key points that should be emphasized in a cold email to this professor.

Return ONLY a valid JSON array of strings:
["point1", "point2", "point3"]

Professor Profile:
- Name: {professor_name}
- Research Areas: {research_areas}
- Recent Papers: {recent_papers}
- Department: {department}

Student Background:
{student_info}"""

# ============================================================
# Resume Analysis Prompts
# ============================================================

PARSE_RESUME = """Extract the following structured information from this resume/CV text.

Return ONLY a valid JSON object:
{{
    "name": "Student's full name",
    "email": "Email address",
    "university": "Current university",
    "degree": "Current degree program (e.g., B.S. Computer Science)",
    "gpa": "GPA if mentioned",
    "research_interests": ["interest1", "interest2"],
    "skills": ["skill1", "skill2"],
    "publications": ["paper title 1", "paper title 2"],
    "research_experience": ["Brief description of each research experience"],
    "work_experience": ["Brief description of relevant work experience"],
    "awards": ["Award or honor"],
    "languages": ["Language proficiency"]
}}

For any field where information is not available, use "N/A" for strings or empty arrays for lists.

Resume text:
---
{resume_text}
---"""

# ============================================================
# Data Confidence Assessment
# ============================================================

ASSESS_DATA_CONFIDENCE = """Review the following professor data record and assess the \
confidence level of each field based on its data source.

Rules:
- "Verified": Data comes directly from official sources (university website, Google Scholar)
- "Inferred": Data was extracted by AI from unstructured text, or comes from indirect sources
- "Unverified": Data could not be verified from any reliable source

Return ONLY a valid JSON object mapping field names to confidence levels:
{{
    "field_name": "Verified/Inferred/Unverified",
    ...
}}

Professor data:
{professor_data}

Data sources used:
{data_sources}"""
