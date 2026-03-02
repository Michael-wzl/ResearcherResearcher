"""
ResearcherResearcher - Streamlit Web Application
Main entry point for the web UI.

Run with: streamlit run app.py
"""

import streamlit as st
import pandas as pd
import logging
from pathlib import Path

import config
from core.user_manager import UserManager
from core.data_manager import DataManager
from core.professor_researcher import ProfessorResearcher
from core.resume_parser import ResumeParser
from llm.llm_client import LLMClient
from utils.helpers import setup_logging

# ============================================================
# App Configuration
# ============================================================

st.set_page_config(
    page_title="ResearcherResearcher",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded",
)

setup_logging(config.LOG_LEVEL)
logger = logging.getLogger(__name__)

# Initialize user manager (singleton)
if "user_manager" not in st.session_state:
    st.session_state.user_manager = UserManager()

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
    st.session_state.username = ""

if "resume_data" not in st.session_state:
    st.session_state.resume_data = None

if "progress_messages" not in st.session_state:
    st.session_state.progress_messages = []


# ============================================================
# Helper Functions
# ============================================================

def get_data_manager() -> DataManager:
    """Get the data manager for the current user."""
    um = st.session_state.user_manager
    db_path = um.get_user_db_path(st.session_state.username)
    excel_path = um.get_user_excel_path(st.session_state.username)
    return DataManager(db_path, excel_path)


def get_llm_client() -> LLMClient:
    """Get or create the LLM client."""
    if "llm_client" not in st.session_state:
        st.session_state.llm_client = LLMClient()
    return st.session_state.llm_client


def get_researcher() -> ProfessorResearcher:
    """Get the professor researcher instance."""
    return ProfessorResearcher(
        data_manager=get_data_manager(),
        llm_client=get_llm_client(),
    )


def get_output_language() -> str:
    """Get the current user's preferred output language."""
    user_info = st.session_state.user_manager.get_user_info(st.session_state.username)
    if user_info:
        return user_info.get("output_language", config.DEFAULT_OUTPUT_LANGUAGE)
    return config.DEFAULT_OUTPUT_LANGUAGE


# ============================================================
# Authentication Pages
# ============================================================

def show_login_page():
    """Display the login/registration page."""
    st.title("🎓 ResearcherResearcher")
    st.markdown(
        "**Your AI-powered assistant for finding and cold-emailing professors**"
    )
    st.markdown("---")

    tab_login, tab_register = st.tabs(["🔑 Login", "📝 Register"])

    with tab_login:
        with st.form("login_form"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Login", use_container_width=True)

            if submitted:
                if username and password:
                    success, msg = st.session_state.user_manager.login(username, password)
                    if success:
                        st.session_state.logged_in = True
                        st.session_state.username = username
                        st.rerun()
                    else:
                        st.error(msg)
                else:
                    st.warning("Please enter both username and password.")

    with tab_register:
        with st.form("register_form"):
            new_username = st.text_input("Username", key="reg_username")
            new_password = st.text_input("Password", type="password", key="reg_password")
            confirm_password = st.text_input(
                "Confirm Password", type="password", key="reg_confirm"
            )
            display_name = st.text_input("Display Name (optional)", key="reg_display")
            language = st.selectbox(
                "Preferred Output Language",
                ["English", "Chinese", "Japanese", "Korean", "French", "German", "Spanish"],
                key="reg_language",
            )
            submitted = st.form_submit_button("Register", use_container_width=True)

            if submitted:
                if not new_username or not new_password:
                    st.warning("Please enter both username and password.")
                elif new_password != confirm_password:
                    st.error("Passwords do not match.")
                else:
                    success, msg = st.session_state.user_manager.register(
                        new_username, new_password, display_name, language
                    )
                    if success:
                        st.success("Registration successful! Please login.")
                    else:
                        st.error(msg)


# ============================================================
# Main Application Pages
# ============================================================

def show_sidebar():
    """Display the sidebar with navigation and settings."""
    with st.sidebar:
        st.title("🎓 ResearcherResearcher")

        user_info = st.session_state.user_manager.get_user_info(st.session_state.username)
        display_name = user_info.get("display_name", st.session_state.username) if user_info else st.session_state.username
        st.markdown(f"Welcome, **{display_name}**!")

        st.markdown("---")

        # Navigation
        page = st.radio(
            "Navigation",
            [
                "🔍 Research Professor",
                "🌐 Research from URL",
                "📊 My Professors",
                "📄 Upload Resume",
                "⚙️ Settings",
            ],
            label_visibility="collapsed",
        )

        st.markdown("---")

        # Quick stats
        dm = get_data_manager()
        total = dm.get_record_count()
        st.metric("Total Professors", total)

        # Resume status
        if st.session_state.resume_data:
            st.success("✅ Resume uploaded")
        else:
            st.info("📄 No resume uploaded")

        st.markdown("---")

        # LLM status
        llm = get_llm_client()
        if llm.is_available():
            st.success("🤖 LLM Connected")
        else:
            st.warning("⚠️ LLM not configured")

        st.markdown("---")

        if st.button("🚪 Logout", use_container_width=True):
            st.session_state.logged_in = False
            st.session_state.username = ""
            st.session_state.resume_data = None
            st.rerun()

        return page


def show_research_professor_page():
    """Page for researching a single professor."""
    st.header("🔍 Research a Professor")
    st.markdown("Enter professor information to start researching.")

    col1, col2 = st.columns(2)

    with col1:
        professor_name = st.text_input(
            "Professor Name *",
            placeholder="e.g., Andrew Ng",
        )
        university = st.text_input(
            "University / Institution",
            placeholder="e.g., Stanford University",
        )
        department = st.text_input(
            "Department",
            placeholder="e.g., Computer Science",
        )

    with col2:
        homepage_url = st.text_input(
            "Homepage URL (optional)",
            placeholder="e.g., https://cs.stanford.edu/~ang/",
        )
        additional_info = st.text_area(
            "Additional Information (optional)",
            placeholder="Any other context, e.g., research area, lab name...",
            height=100,
        )

    if st.button("🔬 Start Research", type="primary", use_container_width=True):
        if not professor_name:
            st.error("Please enter a professor name.")
            return

        # Save search to user memory
        st.session_state.user_manager.save_memory(
            st.session_state.username,
            "search_query",
            f"professor:{professor_name}",
            f"{professor_name} at {university} ({department})",
        )

        # Run research
        progress_container = st.container()
        progress_bar = st.progress(0)
        status_text = st.empty()

        progress_steps = []

        def progress_callback(msg):
            progress_steps.append(msg)
            progress = min(len(progress_steps) / 10, 0.95)
            progress_bar.progress(progress)
            status_text.text(msg)

        try:
            researcher = get_researcher()
            result = researcher.research_professor(
                name=professor_name,
                university=university,
                department=department,
                homepage_url=homepage_url,
                additional_info=additional_info,
                resume_data=st.session_state.resume_data,
                output_language=get_output_language(),
                progress_callback=progress_callback,
            )

            progress_bar.progress(1.0)
            status_text.text("✅ Research complete!")

            # Display result
            st.success(f"Successfully researched **{professor_name}**!")
            _display_professor_card(result)

        except Exception as e:
            st.error(f"Research failed: {str(e)}")
            logger.error(f"Research failed: {e}", exc_info=True)


def show_research_from_url_page():
    """Page for researching professors from a URL."""
    st.header("🌐 Research Professors from URL")
    st.markdown(
        "Enter a department, lab, or professor page URL to discover and research professors."
    )

    url = st.text_input(
        "Page URL *",
        placeholder="e.g., https://www.csail.mit.edu/people",
    )

    if st.button("🔬 Scan & Research", type="primary", use_container_width=True):
        if not url:
            st.error("Please enter a URL.")
            return

        # Save to memory
        st.session_state.user_manager.save_memory(
            st.session_state.username,
            "search_query",
            f"url:{url}",
            url,
        )

        progress_bar = st.progress(0)
        status_text = st.empty()

        progress_steps = []

        def progress_callback(msg):
            progress_steps.append(msg)
            progress = min(len(progress_steps) / 20, 0.95)
            progress_bar.progress(progress)
            status_text.text(msg)

        try:
            researcher = get_researcher()
            results = researcher.research_from_url(
                url=url,
                resume_data=st.session_state.resume_data,
                output_language=get_output_language(),
                progress_callback=progress_callback,
            )

            progress_bar.progress(1.0)

            if results:
                status_text.text(f"✅ Found and researched {len(results)} professors!")
                st.success(f"Successfully researched **{len(results)}** professors!")
            else:
                status_text.text("No professors found on this page.")
                st.warning("No professors found. Try a different URL.")

        except Exception as e:
            st.error(f"Research failed: {str(e)}")
            logger.error(f"URL research failed: {e}", exc_info=True)


def show_professors_page():
    """Page displaying all researched professors in a table."""
    st.header("📊 My Professors")

    dm = get_data_manager()
    professors = dm.get_all_professors()

    if not professors:
        st.info(
            "No professors researched yet. "
            "Go to '🔍 Research Professor' to get started!"
        )
        return

    # Search/filter
    col1, col2, col3 = st.columns([3, 1, 1])
    with col1:
        search_query = st.text_input(
            "🔍 Search", placeholder="Search by name, university, or research area..."
        )
    with col2:
        status_filter = st.selectbox(
            "Status Filter",
            ["All"] + config.STATUS_OPTIONS,
        )
    with col3:
        st.markdown("<br>", unsafe_allow_html=True)
        export_clicked = st.button("📥 Export to Excel", use_container_width=True)

    # Apply filters
    if search_query:
        professors = dm.search_professors(search_query)

    if status_filter != "All":
        professors = [p for p in professors if p.get("status") == status_filter]

    # Display table
    if professors:
        # Create display DataFrame
        display_fields = [
            "name", "university", "department", "title",
            "research_areas", "h_index", "total_citations",
            "accepting_students", "research_overlap_score",
            "status", "data_confidence",
        ]

        df_data = []
        for p in professors:
            row = {config.PROFESSOR_FIELDS.get(f, f): p.get(f, "N/A") for f in display_fields}
            row["_id"] = p.get("id", "")
            df_data.append(row)

        df = pd.DataFrame(df_data)

        # Display as interactive table
        st.dataframe(
            df.drop(columns=["_id"]),
            use_container_width=True,
            height=400,
        )

        # Detail view for selected professor
        st.markdown("---")
        st.subheader("📋 Professor Details")

        professor_names = [f"{p['name']} ({p.get('university', 'N/A')})" for p in professors]
        selected = st.selectbox("Select a professor to view details:", professor_names)

        if selected:
            idx = professor_names.index(selected)
            prof = professors[idx]
            _display_professor_detail(prof, dm)

    # Export
    if export_clicked:
        excel_path = dm.export_to_excel()
        with open(excel_path, "rb") as f:
            st.download_button(
                "📥 Download Excel File",
                data=f.read(),
                file_name="professors.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )
        st.success(f"Exported {len(professors)} records to Excel!")


def show_upload_resume_page():
    """Page for uploading and managing student resume."""
    st.header("📄 Upload Resume")
    st.markdown(
        "Upload your resume/CV to enable research overlap scoring "
        "and personalized cold email generation."
    )

    # Current resume status
    if st.session_state.resume_data:
        st.success("✅ Resume is loaded!")
        resume = st.session_state.resume_data

        with st.expander("📋 Parsed Resume Summary", expanded=True):
            for key, value in resume.items():
                if not key.startswith("_") and value and value != "N/A":
                    if isinstance(value, list):
                        st.markdown(f"**{key.replace('_', ' ').title()}:** {', '.join(str(v) for v in value)}")
                    else:
                        st.markdown(f"**{key.replace('_', ' ').title()}:** {value}")

        if st.button("🗑️ Remove Resume"):
            st.session_state.resume_data = None
            st.rerun()

        st.markdown("---")
        st.markdown("Upload a new resume to replace the current one:")

    # Upload widget
    uploaded_file = st.file_uploader(
        "Choose a resume file",
        type=["pdf", "docx", "doc", "pptx", "ppt"],
        help="Supported formats: PDF, DOCX, DOC, PPTX, PPT",
    )

    if uploaded_file:
        if st.button("📤 Parse Resume", type="primary", use_container_width=True):
            with st.spinner("Parsing resume..."):
                try:
                    parser = ResumeParser(get_llm_client())
                    resume_data = parser.parse_bytes(
                        uploaded_file.getvalue(),
                        uploaded_file.name,
                    )

                    st.session_state.resume_data = resume_data

                    # Save to user memory
                    raw_text = resume_data.get("_raw_text", "")
                    if raw_text:
                        st.session_state.user_manager.save_memory(
                            st.session_state.username,
                            "resume",
                            "latest_resume",
                            raw_text[:5000],
                        )

                    st.success("Resume parsed successfully!")
                    st.rerun()

                except Exception as e:
                    st.error(f"Failed to parse resume: {str(e)}")


def show_settings_page():
    """Page for user settings and preferences."""
    st.header("⚙️ Settings")

    user_info = st.session_state.user_manager.get_user_info(st.session_state.username)
    if not user_info:
        st.error("Could not load user information.")
        return

    # Output language
    st.subheader("🌐 Output Language")
    current_lang = user_info.get("output_language", "English")
    new_lang = st.selectbox(
        "Preferred output language for generated content",
        ["English", "Chinese", "Japanese", "Korean", "French", "German", "Spanish"],
        index=["English", "Chinese", "Japanese", "Korean", "French", "German", "Spanish"].index(current_lang)
        if current_lang in ["English", "Chinese", "Japanese", "Korean", "French", "German", "Spanish"]
        else 0,
    )
    if new_lang != current_lang:
        if st.button("Save Language Setting"):
            st.session_state.user_manager.set_output_language(
                st.session_state.username, new_lang
            )
            st.success(f"Output language set to: {new_lang}")

    st.markdown("---")

    # LLM Configuration
    st.subheader("🤖 LLM Configuration")
    st.info(
        f"Current model: **{config.LLM_MODEL}**\n\n"
        f"API Key configured: **{'Yes ✅' if config.DASHSCOPE_API_KEY else 'No ❌'}**\n\n"
        "To change the LLM settings, update the `.env` file."
    )

    st.markdown("---")

    # Search Memory
    st.subheader("🧠 Search Memory")
    memories = st.session_state.user_manager.get_memories(st.session_state.username)
    if memories:
        for mem in memories[:20]:
            st.text(f"[{mem['type']}] {mem['key']}: {mem['value'][:100]}")
    else:
        st.info("No search history yet.")

    st.markdown("---")

    # Cache Management
    st.subheader("🗄️ Cache Management")
    from utils.cache import Cache

    cache = Cache()
    if st.button("🧹 Clear Cache"):
        count = cache.clear()
        st.success(f"Cleared {count} cache entries.")

    if st.button("🧹 Clean Expired Cache"):
        count = cache.cleanup_expired()
        st.success(f"Removed {count} expired entries.")


# ============================================================
# Display Components
# ============================================================

def _display_professor_card(data: dict):
    """Display a professor's information as a card."""
    with st.expander(
        f"📋 {data.get('name', 'Unknown')} - {data.get('university', 'N/A')}",
        expanded=True,
    ):
        col1, col2, col3 = st.columns(3)

        with col1:
            st.markdown("**Basic Information**")
            st.markdown(f"🏫 University: {data.get('university', 'N/A')}")
            st.markdown(f"🏢 Department: {data.get('department', 'N/A')}")
            st.markdown(f"🔬 Lab: {data.get('lab', 'N/A')}")
            st.markdown(f"👔 Title: {data.get('title', 'N/A')}")
            st.markdown(f"📍 Location: {data.get('university_location', 'N/A')}")

        with col2:
            st.markdown("**Academic Impact**")
            st.markdown(f"📊 h-index: {data.get('h_index', 'N/A')}")
            st.markdown(f"📈 Total Citations: {data.get('total_citations', 'N/A')}")
            st.markdown(f"📈 5-Year Citations: {data.get('recent_5yr_citations', 'N/A')}")
            st.markdown(f"✍️ First Author Ratio: {data.get('first_author_ratio', 'N/A')}")
            st.markdown(f"🎯 Overlap Score: {data.get('research_overlap_score', 'N/A')}")

        with col3:
            st.markdown("**Links**")
            _display_link("🌐 Website", data.get("personal_website"))
            _display_link("📄 CV", data.get("cv_link"))
            _display_link("🎓 Google Scholar", data.get("google_scholar_url"))
            _display_link("💼 LinkedIn", data.get("linkedin_url"))
            _display_link("🐦 Twitter/X", data.get("twitter_url"))
            _display_link("🔬 ResearchGate", data.get("researchgate_url"))

        # Research details
        if data.get("research_areas") and data["research_areas"] != "N/A":
            st.markdown("---")
            st.markdown(f"**🔬 Research Areas:** {data['research_areas']}")

        if data.get("recent_papers") and data["recent_papers"] != "N/A":
            st.markdown(f"**📝 Recent Papers:** {data['recent_papers']}")

        # Cold email
        if data.get("draft_email") and data["draft_email"] != "N/A":
            st.markdown("---")
            st.markdown("**✉️ Draft Cold Email:**")
            st.code(data["draft_email"], language=None)


def _display_professor_detail(prof: dict, dm: DataManager):
    """Display detailed professor information with editing capabilities."""
    col1, col2 = st.columns([3, 1])

    with col2:
        # Status update
        current_status = prof.get("status", "Pending")
        new_status = st.selectbox(
            "Update Status",
            config.STATUS_OPTIONS,
            index=config.STATUS_OPTIONS.index(current_status)
            if current_status in config.STATUS_OPTIONS
            else 0,
            key=f"status_{prof.get('id', '')}",
        )
        if new_status != current_status:
            if st.button("💾 Save Status", key=f"save_status_{prof.get('id', '')}"):
                dm.update_status(prof["id"], new_status)
                st.success("Status updated!")
                st.rerun()

        # Notes
        notes = st.text_area(
            "Notes",
            value=prof.get("notes", ""),
            height=100,
            key=f"notes_{prof.get('id', '')}",
        )
        if st.button("💾 Save Notes", key=f"save_notes_{prof.get('id', '')}"):
            dm.update_notes(prof["id"], notes)
            st.success("Notes saved!")

        # Confidence badge
        confidence = prof.get("data_confidence", "Unverified")
        if confidence == "Verified":
            st.success(f"🟢 {confidence}")
        elif confidence == "Inferred":
            st.warning(f"🟡 {confidence}")
        else:
            st.error(f"🔴 {confidence}")

    with col1:
        _display_professor_card(prof)


def _display_link(label: str, url=None):
    """Display a link if available."""
    if url and url != "N/A":
        st.markdown(f"{label}: [{url[:50]}...]({url})" if len(str(url)) > 50 else f"{label}: [{url}]({url})")
    else:
        st.markdown(f"{label}: N/A")


# ============================================================
# Main App
# ============================================================

def main():
    """Main application entry point."""
    if not st.session_state.logged_in:
        show_login_page()
        return

    page = show_sidebar()

    if page == "🔍 Research Professor":
        show_research_professor_page()
    elif page == "🌐 Research from URL":
        show_research_from_url_page()
    elif page == "📊 My Professors":
        show_professors_page()
    elif page == "📄 Upload Resume":
        show_upload_resume_page()
    elif page == "⚙️ Settings":
        show_settings_page()


if __name__ == "__main__":
    main()
