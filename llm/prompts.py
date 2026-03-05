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
    "department": "Department name at the professor's CURRENT institution",
    "university": "The professor's CURRENT employer / institution (where they work NOW, NOT where they did their PhD or postdoc). E.g. if the text says 'assistant professor at University of Hong Kong' and 'received PhD from Georgia Tech', the university is 'The University of Hong Kong'.",
    "university_location": "City and country/state of the CURRENT institution (e.g., Hong Kong; Cambridge, MA, USA)",
    "lab": "Lab or research group name (e.g., MIT CSAIL, Stanford AI Lab)",
    "contact_email": "Email address",
    "homepage": "Professor's personal academic homepage URL (e.g. https://i.cs.hku.hk/~pun/) — self-maintained personal site",
    "personal_website": "University staff profile page URL (e.g. https://www.cs.hku.hk/people/academic-staff/pun) — university-managed staff page",
    "cv_link": "CV / Resume link",
    "research_areas": "Comma-separated research areas (short keywords/topics)",
    "academic_interest": "A 2-3 sentence description of the professor's specific research interests and current focus",
    "join_date": "Year when they joined the current institution (e.g., 2018)",
    "undergrad_school": "Undergraduate institution (where they did their bachelor's degree)",
    "grad_school": "Graduate / PhD institution(s) — where they obtained their PhD or Master's degree BEFORE joining the current institution. E.g. 'Georgia Institute of Technology (PhD)'",
    "linkedin_url": "LinkedIn profile URL",
    "twitter_url": "Twitter / X profile URL",
    "researchgate_url": "ResearchGate profile URL",
    "accepting_students": "Yes/No/Unknown - whether they are accepting new students",
    "student_info": "Any information about current students or lab members"
}}

IMPORTANT RULES for university vs grad_school:
- "university" = where the professor is CURRENTLY employed as faculty (professor/lecturer/researcher).
- "grad_school" = where the professor received their PhD/Master's, which is typically mentioned as "received PhD from X" or "before joining Y, completed PhD at X".
- A phrase like "PhD Georgia Institute of Technology" or "received his Ph.D. from Georgia Tech" means Georgia Tech goes into "grad_school", NOT "university".
- If the page says "assistant/associate/full professor at University X", that X is the "university".

For any field where information is not available, use "N/A".

Web page content:
---
{page_content}
---"""

# ============================================================
# Validate + Extract (used by the new Research-from-URL pipeline)
# ============================================================

EXTRACT_AND_VALIDATE_PROFESSOR_INFO = """You are given three inputs:

1. **EXTRACTED DATA** — structured fields already extracted from a professor's \
web page by automated HTML parsing.
2. **FIELD RELIABILITY** — the parsing engine's self-assessed confidence level \
for each field ("high" / "medium" / "low").  Pay extra attention to \
"low"-reliability fields.
3. **RAW PAGE TEXT** — the original page content.

Perform TWO tasks:

**A. VALIDATE** every extracted field against the raw page text:
- For "low"-reliability fields: carefully verify.  Correct the value if it is \
wrong, nonsensical, or does not match the page content.  Common problems \
include: name containing navigation text or garbage, university not matching \
the page, email with an invalid format, lab name concatenated from menu items.
- For "medium"-reliability fields: quick sanity check.  Correct only if \
clearly wrong.
- For "high"-reliability fields: trust the value unless it is *obviously* \
contradicted by the page text.

**B. FILL** any field that is empty or "N/A" by extracting the information \
from the raw page text.

Return ONLY a valid JSON object with ALL of the following fields.  \
For fields that passed validation, keep the original value.  \
For corrected fields, use the corrected value.  \
For newly extracted fields, provide the extracted value.  \
For fields where no information is available, use "N/A".

{{
    "name": "Full name of the professor",
    "title": "Academic title (e.g., Assistant Professor)",
    "department": "Department name at current institution",
    "university": "Current employer institution (where they work NOW, not PhD school)",
    "university_location": "City and country of the current institution",
    "lab": "Lab or research group name",
    "contact_email": "Email address",
    "homepage": "Personal academic homepage URL (self-maintained)",
    "personal_website": "University staff profile page URL",
    "cv_link": "CV / Resume link",
    "research_areas": "Comma-separated research areas",
    "academic_interest": "2-3 sentence description of specific research interests",
    "join_date": "Year joined current institution",
    "undergrad_school": "Undergraduate institution",
    "grad_school": "Graduate / PhD institution(s)",
    "linkedin_url": "LinkedIn profile URL",
    "twitter_url": "Twitter / X profile URL",
    "researchgate_url": "ResearchGate profile URL",
    "accepting_students": "Yes/No/Unknown",
    "student_info": "Information about current students or lab members"
}}

FIELD RELIABILITY:
{reliability}

EXTRACTED DATA:
{extracted_data}

RAW PAGE TEXT:
{page_content}
"""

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
