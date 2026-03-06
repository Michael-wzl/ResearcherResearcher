"""
ResearcherResearcher - Streamlit Web Application
Main entry point for the web UI.

Run with: streamlit run app.py
"""

import streamlit as st
import pandas as pd
import logging
from pathlib import Path
import threading
import concurrent.futures

import config
from core.user_manager import UserManager
from core.data_manager import DataManager
from core.professor_researcher import ProfessorResearcher
from core.resume_parser import ResumeParser
from llm.llm_client import LLMClient
from utils.helpers import setup_logging, normalize_professor_name

# optional AgGrid support for row-clickable tables
try:
    from st_aggrid import AgGrid, GridOptionsBuilder, GridUpdateMode
    _aggrid_available = True
except ImportError:
    _aggrid_available = False

# Sentinel object used to distinguish "never set" from None in AgGrid selection tracking
_SENTINEL = object()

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
# Cancellation / background task state for long-running research-from-URL jobs
if "research_running" not in st.session_state:
    st.session_state.research_running = False
if "research_future" not in st.session_state:
    st.session_state.research_future = None
if "cancel_event" not in st.session_state:
    st.session_state.cancel_event = None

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


def _ensure_resume_loaded() -> None:
    """Ensure session_state.resume_data is populated.

    Priority:
    1. Already in session – nothing to do.
    2. Parse cache exists in UserManager – load it instantly (no LLM call needed).
    3. Archived resume files exist – parse the most-recent one via ResumeParser,
       then save the result to the cache so subsequent calls hit path 2.
    """
    if st.session_state.resume_data:
        return  # already loaded

    username = st.session_state.get("username", "")
    if not username:
        return

    um = st.session_state.user_manager

    # Path 2: try the fast cache first
    try:
        cached = um.get_cached_resume_data(username)
        if cached:
            st.session_state.resume_data = cached
            logger.info("Auto-loaded resume from cache for research.")
            return
    except Exception as e:
        logger.warning(f"Could not read resume cache: {e}")

    # Path 3: fall back to re-parsing the most recent archived file
    try:
        files = um.list_resumes(username)
        if not files:
            return
        # most recent file is last after sorted()
        latest = files[-1]
        file_bytes = latest.read_bytes()
        parser = ResumeParser(get_llm_client())
        resume_data = parser.parse_bytes(file_bytes, latest.name)
        if resume_data:
            st.session_state.resume_data = resume_data
            # persist cache so next time we skip the LLM call
            try:
                um.save_cached_resume_data(username, resume_data)
            except Exception:
                pass
            logger.info(f"Auto-loaded and cached archived resume: {latest.name}")
    except Exception as e:
        logger.warning(f"Failed to auto-load archived resume: {e}")


def _professor_memory_key(name: str, university: str) -> str:
    """Build a canonical memory group-key for a professor."""
    return f"professor:{name.strip()}::{university.strip()}"


def _save_research_professor_input(
    name: str,
    university: str,
    department: str,
    homepage_url: str,
    additional_info: str,
) -> None:
    """Record the exact form inputs from the 'Research a Professor' page.

    Only the raw values the user typed are stored — no extra fields inferred
    from the research results are added here.
    """
    import json as _json
    username = st.session_state.get("username", "")
    if not username or not name.strip():
        return
    payload = {
        "source": "research_professor",
        # ── exact form fields, stored verbatim ──
        "professor_name": name.strip(),
        "university": university.strip(),
        "department": department.strip(),
        "homepage_url": homepage_url.strip(),
        "additional_info": additional_info.strip(),
    }
    group_key = _professor_memory_key(name, university)
    try:
        st.session_state.user_manager.append_memory(
            username, "search_query", group_key,
            _json.dumps(payload, ensure_ascii=False),
        )
    except Exception as e:
        logger.warning(f"Failed to save research_professor input for {name}: {e}")


def _save_research_from_url_input(
    university_url: str = "",
    staff_website: str = "",
    personal_homepage: str = "",
    professor_name: str = "",
    # When associating with a specific professor after research:
    resolved_professor_name: str = "",
    resolved_university: str = "",
) -> None:
    """Record the exact form input from the 'Research Professors from URL' page.

    Called twice per research session:
    1. Before research (no professor known yet):
       group_key = "url::<primary_url>" — global record of the scan.
    2. After research, once per professor found:
       group_key = professor key — so the record shows up in Professor Details.
    """
    import json as _json
    username = st.session_state.get("username", "")
    primary_url = (staff_website or personal_homepage or university_url).strip()
    if not username or not primary_url:
        return
    payload: dict = {
        "source": "research_from_url",
    }
    if university_url.strip():
        payload["university_url"] = university_url.strip()
    if staff_website.strip():
        payload["staff_website"] = staff_website.strip()
    if personal_homepage.strip():
        payload["personal_homepage"] = personal_homepage.strip()
    if professor_name.strip():
        payload["professor_name"] = professor_name.strip()

    if resolved_professor_name.strip():
        # Associate with the specific professor so their details page shows it.
        group_key = _professor_memory_key(resolved_professor_name, resolved_university)
    else:
        group_key = f"url::{primary_url}"
    try:
        st.session_state.user_manager.append_memory(
            username, "search_query", group_key,
            _json.dumps(payload, ensure_ascii=False),
        )
    except Exception as e:
        logger.warning(f"Failed to save research_from_url input for {primary_url}: {e}")


def _get_professor_memory_urls(name: str, university: str) -> dict:
    """
    Retrieve hint URLs from the most recent search-query memory for a professor.

    Returns a dict with key 'homepage_url' (may be empty).
    Only the URL explicitly provided by the user in the Research a Professor
    form is returned — no inferred data.
    """
    import json as _json
    username = st.session_state.get("username", "")
    if not username:
        return {}
    try:
        entries = _get_professor_memory_history(name, university, limit=5)
        for entry in entries:
            try:
                payload = _json.loads(entry["memory_value"])
                # new format: source == "research_professor", field is homepage_url
                if payload.get("source") == "research_professor":
                    hp = payload.get("homepage_url", "")
                    if hp:
                        return {"homepage_url": hp}
                # Legacy entry format: older memories stored 'homepage' and
                # 'personal_website' keys directly without a 'source' field.
                legacy_hp = payload.get("homepage") or payload.get("homepage_url")
                legacy_staff = payload.get("personal_website") or payload.get("staff_website")
                if legacy_hp or legacy_staff:
                    return {"homepage": legacy_hp or "", "personal_website": legacy_staff or ""}
            except Exception:
                continue
    except Exception as e:
        logger.warning(f"Failed to retrieve professor memory for {name}: {e}")
    return {}


def _get_professor_memory_history(name: str, university: str, limit: int = 10) -> list:
    """Return the raw memory entries for a professor, newest first.

    This is a thin convenience wrapper around ``user_manager.get_professor_memories``
    that builds the group key and handles missing username gracefully.
    """
    username = st.session_state.get("username", "")
    if not username:
        return []
    try:
        return st.session_state.user_manager.get_professor_memories(
            username,
            _professor_memory_key(name, university),
            limit=limit,
        )
    except Exception as e:
        logger.warning(f"Failed to retrieve professor memory history for {name}: {e}")
        return []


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
                        # Restore parsed resume from cache if available
                        try:
                            cached = st.session_state.user_manager.get_cached_resume_data(username)
                            if cached:
                                st.session_state.resume_data = cached
                        except Exception:
                            pass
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
                "📄 My Resume",
                "⚙️ Settings",
            ],
            label_visibility="collapsed",
        )

        st.markdown("---")

        # Quick stats
        dm = get_data_manager()
        total = dm.get_record_count()

        # show the total and make the entire element clickable. using a
        # single button keeps the UI compact: the label displays both the
        # title and the count on separate lines, and clicking anywhere on the
        # button navigates to the "My Professors" page.  because Streamlit
        # reruns the script on each interaction, the count will update
        # immediately after a new professor is added or an existing record is
        # modified.
        if st.button(f"Total Professors\n\n{total}", key="total_click", use_container_width=True):
            page = "📊 My Professors"

        # Resume status: indicate whether a resume is currently loaded or
        # whether any files have been archived for this user. previously we
        # only looked at `resume_data` which led to the misleading "No resume
        # uploaded" message even if the user had uploaded files earlier.
        um = st.session_state.user_manager
        resume_loaded = bool(st.session_state.resume_data)
        archived = False
        try:
            archived_files = um.list_resumes(st.session_state.username)
            archived = len(archived_files) > 0
        except Exception:
            archived_files = []

        if resume_loaded:
            st.success("✅ Resume loaded")
        elif archived:
            st.info(f"📁 {len(archived_files)} archived resume(s)")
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

        # always include logout in sidebar (inside with block)
        if st.button("🚪 Logout", use_container_width=True):
            st.session_state.logged_in = False
            st.session_state.username = ""
            st.session_state.resume_data = None
            st.rerun()


    # return the selected page (possibly overridden above)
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

        # ── Record the user's raw form inputs BEFORE running research.
        # Only what the user typed is stored here — no inferred data.
        _save_research_professor_input(
            name=professor_name,
            university=university,
            department=department,
            homepage_url=homepage_url,
            additional_info=additional_info,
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

        # Auto-load archived resume into session if not already loaded
        _ensure_resume_loaded()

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
    """Page for researching professors from URL(s).

    Provides four input fields:
    - University URL: department / lab listing page (batch mode)
    - Staff Website: university staff profile page (single professor)
    - Personal Homepage: professor's own website (single professor)
    - Professor Name: optional name filter (batch) or seed (single)
    """
    st.header("🌐 Research Professors from URL")
    st.markdown(
        "Enter one or more URLs to discover and research professors. "
        "You must provide at least one URL."
    )

    # ── Input fields ──
    col_left, col_right = st.columns(2)
    with col_left:
        university_url = st.text_input(
            "University / Department Listing URL",
            placeholder="e.g., https://www.cs.hku.hk/people/academic-staff",
            help="A page that lists multiple faculty members. "
                 "All professors found will be researched.",
        )
        staff_website = st.text_input(
            "Staff Website URL",
            placeholder="e.g., https://www.cs.hku.hk/people/academic-staff/smyth",
            help="A university staff profile page for a single professor.",
        )
    with col_right:
        personal_homepage = st.text_input(
            "Personal Homepage URL",
            placeholder="e.g., https://www.example.com/~professor",
            help="The professor's personal / lab website.",
        )
        professor_name = st.text_input(
            "Professor Name (optional)",
            placeholder="e.g., John Smith",
            help="Optional. In batch mode this filters the listing; "
                 "in single-professor mode it seeds the research.",
        )

    # Start background research job when user clicks. The job runs in a
    # background thread so the UI remains responsive and the user can click
    # the Stop button to request cooperative cancellation.
    if st.button("🔬 Scan & Research", type="primary", use_container_width=True):
        # Validation: at least one URL must be provided.
        if not university_url.strip() and not staff_website.strip() and not personal_homepage.strip():
            st.error("Please enter at least one URL.")
            return

        # Record the user's raw form input BEFORE running research.
        _save_research_from_url_input(
            university_url=university_url,
            staff_website=staff_website,
            personal_homepage=personal_homepage,
            professor_name=professor_name,
        )

        # prepare cancellation event and background executor
        cancel_event = threading.Event()
        st.session_state.cancel_event = cancel_event
        st.session_state.progress_messages = []
        st.session_state.research_results = None
        st.session_state.research_exception = None
        st.session_state.research_running = True

        # Pre-build all objects in the main thread — background threads cannot
        # access st.session_state (no ScriptRunContext).
        _researcher = get_researcher()
        _cancel_ev = cancel_event
        # Use plain Python containers for cross-thread communication.
        # The main thread reads these containers on each rerun.
        _progress_list: list = []   # worker appends progress strings here
        _result_box: dict = {}      # worker writes: {"results": [...]} or {"error": "..."}
        st.session_state["progress_messages"] = _progress_list
        st.session_state["_result_box"] = _result_box

        # background worker — receives everything it needs as plain arguments,
        # never touches st.session_state directly.
        def _bg_worker(researcher, univ, staff, personal, prof_name, resume, out_lang,
                       cancel_ev, progress_list, result_box):
            def _progress(msg: str):
                progress_list.append(msg)
                if cancel_ev.is_set():
                    raise OperationCancelled("User requested stop.")

            try:
                results = researcher.research_from_url(
                    university_url=univ,
                    staff_website=staff,
                    personal_homepage=personal,
                    professor_name=prof_name,
                    resume_data=resume,
                    output_language=out_lang,
                    progress_callback=_progress,
                )
                result_box["results"] = results
            except OperationCancelled as oc:
                result_box["error"] = str(oc)
            except Exception as e:
                result_box["error"] = str(e)
                logger.error(f"Background URL research failed: {e}", exc_info=True)
            finally:
                result_box["done"] = True

        # submit background job
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        future = executor.submit(
            _bg_worker,
            _researcher,
            university_url.strip(),
            staff_website.strip(),
            personal_homepage.strip(),
            professor_name.strip(),
            st.session_state.resume_data,
            get_output_language(),
            _cancel_ev,
            _progress_list,
            _result_box,
        )
        st.session_state.research_future = future
        st.session_state.research_executor = executor

        # trigger a rerun so UI shows the running state (Stop button, progress)
        st.rerun()

    # If a background job is running, show Stop button and live progress.
    # Poll the shared _result_box; when done, transfer results to session_state
    # and rerun once more to render the results section below.
    if st.session_state.research_running:
        result_box = st.session_state.get("_result_box") or {}
        if result_box.get("done"):
            # Job finished — move results into session_state and stop running flag
            st.session_state.research_running = False
            if "results" in result_box:
                st.session_state["research_results"] = result_box["results"]
            if "error" in result_box:
                st.session_state["research_exception"] = result_box["error"]
            st.session_state.pop("_result_box", None)
            st.rerun()
        else:
            # Still running — show Stop button and progress, then auto-refresh
            st.markdown("---")
            stop_col, prog_col = st.columns([1, 4])
            with stop_col:
                if st.button("⏹️ Stop", use_container_width=True):
                    ev = st.session_state.get("cancel_event")
                    if ev:
                        ev.set()
                        st.info("Stop requested — attempting to cancel. This may take a moment.")
            with prog_col:
                msgs = st.session_state.get("progress_messages") or []
                if msgs:
                    for m in msgs[-20:]:
                        st.write(m)
                else:
                    st.info("Research started — progress messages will appear here.")
            # Auto-refresh every 2 seconds to pick up new progress / completion
            import time as _time
            _time.sleep(2)
            st.rerun()

    # If background job finished, display results or error
    if not st.session_state.research_running and st.session_state.get("research_results") is not None:
        results = st.session_state.pop("research_results", None)
        if results:
            st.success(f"✅ Found and researched {len(results)} professors!")
            for _r in results:
                _prof_name = _r.get("name", "").strip()
                _prof_uni = _r.get("university", "").strip()
                if _prof_name:
                    _save_research_from_url_input(
                        university_url=university_url,
                        staff_website=staff_website,
                        personal_homepage=personal_homepage,
                        professor_name=professor_name,
                        resolved_professor_name=_prof_name,
                        resolved_university=_prof_uni,
                    )
        else:
            st.warning("No professors found. Try a different URL.")

    if st.session_state.get("research_exception"):
        ex = st.session_state.pop("research_exception")
        st.error(f"Research failed or cancelled: {ex}")


def show_professors_page():
    """Page displaying all researched professors in a table."""
    st.header("📊 My Professors")

    dm = get_data_manager()
    professors = dm.get_all_professors()

    if not professors:
        st.info(
            "No professors researched yet. "
            "Go to '🔍 Research Professor or Research from URL' to get started!"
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
        st.markdown("")  # placeholder for alignment

    # a short note above the table explaining export contains all fields
    st.markdown(
        "_Note: the interactive table only shows a subset of fields. "
        "Click the **Export All to Excel** button above to download a file containing *all* professor fields._"
    )

    # Apply search and status filters
    filtered_professors = professors
    
    # Apply search query filter
    if search_query.strip():
        search_lower = search_query.lower().strip()
        filtered_professors = [
            p for p in filtered_professors
            if any([
                search_lower in (p.get("name", "") or "").lower(),
                search_lower in (p.get("university", "") or "").lower(),
                search_lower in (p.get("research_areas", "") or "").lower(),
            ])
        ]
    
    # Apply status filter
    if status_filter != "All":
        filtered_professors = [
            p for p in filtered_professors
            if p.get("status", "Pending") == status_filter
        ]

    # build data for display
    display_fields = [
        "name", "university", "department", "title",
        "research_areas", "h_index", "total_citations",
        "accepting_students", "research_overlap_score",
        "status", "data_confidence",
    ]
    df_data = []
    for p in filtered_professors:
        row = {config.PROFESSOR_FIELDS.get(f, f): p.get(f, "N/A") for f in display_fields}
        row["_id"] = p.get("id")
        df_data.append(row)
    df = pd.DataFrame(df_data)

    # Build the set of valid IDs in the current filtered view so we can
    # detect stale / auto-echoed selections from AgGrid.
    valid_ids = {p.get("id") for p in filtered_professors}

    # single-row selection; clicking a row will update selected_prof_id.
    if _aggrid_available:
        gb = GridOptionsBuilder.from_dataframe(df)
        gb.configure_selection(selection_mode="single", use_checkbox=False)
        gb.configure_column("_id", hide=True)
        grid_response = AgGrid(
            df,
            gridOptions=gb.build(),
            update_mode=GridUpdateMode.SELECTION_CHANGED,
            fit_columns_on_grid_load=True,
            height=400,
            use_container_width=True,
        )
        # AgGrid may return a pandas DataFrame for selected_rows; coerce to list.
        selected = grid_response.get("selected_rows")
        if isinstance(selected, pd.DataFrame):
            selected = selected.to_dict(orient="records")
        if not selected:
            selected = []

        aggrid_sel_id = selected[0].get("_id") if selected else None
        prev_sel_id = st.session_state.get("_aggrid_prev_sel_id", _SENTINEL)

        # Only update the displayed selection when AgGrid reports a DIFFERENT
        # row from the last time we processed its output.  This filters out
        # the "echo on first render" where AgGrid re-reports the previously
        # selected row (or auto-selects a row) without any real user action.
        if aggrid_sel_id != prev_sel_id:
            st.session_state["_aggrid_prev_sel_id"] = aggrid_sel_id
            if aggrid_sel_id is not None and aggrid_sel_id in valid_ids:
                st.session_state["selected_prof_id"] = aggrid_sel_id
            else:
                st.session_state.pop("selected_prof_id", None)
    else:
        # fallback to basic st.dataframe when AgGrid not installed
        st.dataframe(df.drop(columns=["_id"]), use_container_width=True, height=400)

    st.markdown("---")

    # If user clicked a row, selected_prof_id will be set.
    # Only look up the professor from the current (possibly filtered) list;
    # if the ID is stale (e.g. after deletion) prof stays None and we show
    # a gentle prompt instead of a fallback selectbox.
    sel_id = st.session_state.get("selected_prof_id")
    prof = None
    if sel_id is not None:
        for p in professors:
            if p.get("id") == sel_id:
                prof = p
                break
        # ID no longer exists (deleted or filtered out) — clear it silently
        if prof is None:
            st.session_state.pop("selected_prof_id", None)

    # Action buttons: Update this professor, Delete this professor, Export All to Excel, Clear All (all in one row)
    btn_col1, btn_col2, btn_col3, btn_col4 = st.columns([1, 1, 1, 1])
    
    export_clicked = False
    update_clicked = False
    delete_clicked = False
    
    if prof:
        prof_id = prof.get("id", "")
        with btn_col1:
            update_clicked = st.button(
                "🔄 Update this professor",
                key=f"upd_{prof_id}",
                help="Re-run research and update all fields for this professor",
                use_container_width=True,
            )
        with btn_col2:
            delete_clicked = st.button(
                "🗑️ Delete this professor",
                key=f"del_{prof_id}",
                help="Remove this professor record",
                use_container_width=True,
            )
    
    with btn_col3:
        export_clicked = st.button("📥 Export All to Excel", key="export_btn", use_container_width=True)
    
    with btn_col4:
        if st.button("🗑️ Clear All", use_container_width=True, key="clear_all_btn"):
            st.session_state.clear_confirm = True

    # Clear All confirmation dialog — rendered immediately after the button row
    if st.session_state.get("clear_confirm"):
        st.warning("⚠️ This will permanently delete ALL professor records. This action cannot be undone.")
        cc, cd = st.columns([1, 1])
        with cc:
            if st.button("✅ Confirm delete all", key="confirm_clear", type="primary"):
                try:
                    deleted = dm.delete_all_professors()
                    st.success(f"Deleted {deleted} professor records.")
                    if "selected_prof_id" in st.session_state:
                        del st.session_state["selected_prof_id"]
                    st.session_state.pop("_aggrid_last_sel_id", None)
                    st.session_state.pop("_aggrid_prev_sel_id", None)
                    st.session_state["_prof_render"] = 0
                    st.session_state.clear_confirm = False
                    st.rerun()
                except Exception as e:
                    st.error(f"Failed to delete records: {e}")
        with cd:
            if st.button("❌ Cancel", key="cancel_clear"):
                st.session_state.clear_confirm = False
                st.rerun()
    
    # Handle export
    if export_clicked:
        with st.spinner("Preparing Excel file..."):
            excel_path = dm.export_to_excel()
        try:
            with open(excel_path, "rb") as f:
                st.download_button(
                    "📥 Download Excel File",
                    data=f.read(),
                    file_name="professors.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                    key="download_btn",
                )
                st.success(f"Exported {len(professors)} records to Excel! (click the download button above)")
        except FileNotFoundError:
            st.error("Failed to generate export file.")
    
    # Update and Delete buttons logic (only if prof is selected)
    if prof:
        prof_id = prof.get("id", "")

        # handle delete confirmation
        if delete_clicked:
            st.session_state[f"confirm_del_{prof_id}"] = True
        if st.session_state.get(f"confirm_del_{prof_id}"):
            st.warning(
                f"Confirm deletion of **{prof.get('name', '')}**? This action cannot be undone.",
                icon="⚠️",
            )
            c1, c2 = st.columns(2)
            with c1:
                if st.button("✅ Confirm Delete", key=f"confirm_del_yes_{prof_id}", type="primary"):
                    dm.delete_professor(prof_id)
                    # Also wipe the professor's search history from memory so
                    # the details page shows a clean state if re-researched.
                    try:
                        username = st.session_state.get("username", "")
                        if username:
                            mem_key = _professor_memory_key(
                                prof.get("name", ""), prof.get("university", "")
                            )
                            st.session_state.user_manager.delete_professor_memories(
                                username, mem_key
                            )
                    except Exception as _me:
                        logger.warning(f"Failed to clear memory on delete: {_me}")
                    st.session_state.pop(f"confirm_del_{prof_id}", None)
                    # Clear selection so the fallback selectbox doesn't appear
                    st.session_state.pop("selected_prof_id", None)
                    st.session_state.pop("_aggrid_last_sel_id", None)
                    st.session_state.pop("_aggrid_prev_sel_id", None)
                    st.session_state["_prof_render"] = 0
                    st.success(f"Deleted {prof.get('name', '')}.")
                    st.rerun()
            with c2:
                if st.button("❌ Cancel", key=f"confirm_del_no_{prof_id}"):
                    st.session_state.pop(f"confirm_del_{prof_id}", None)
                    st.rerun()

        # handle update flow
        if update_clicked:
            status_placeholder = st.empty()
            progress_bar = st.progress(0)
            progress_msgs: list[str] = []

            def _upd_progress(msg: str, _ph=status_placeholder, _pb=progress_bar, _pm=progress_msgs):
                _pm.append(msg)
                _pb.progress(min(len(_pm) / 10, 0.95))
                _ph.caption(msg)

            try:
                _ensure_resume_loaded()
                clean_name = normalize_professor_name(prof.get("name", "")) or prof.get("name", "")

                # Retrieve historical hint URLs from memory (most recent first).
                # Only the URL the user explicitly typed is used as a hint.
                mem_urls = _get_professor_memory_urls(clean_name, prof.get("university", ""))
                hint_homepage = (
                    mem_urls.get("homepage_url")
                    or prof.get("homepage", "")
                    or prof.get("personal_website", "")
                )

                researcher = get_researcher()
                researcher.research_professor(
                    name=clean_name,
                    university=prof.get("university", ""),
                    department=prof.get("department", ""),
                    homepage_url=hint_homepage,
                    additional_info="",
                    resume_data=st.session_state.resume_data,
                    output_language=get_output_language(),
                    progress_callback=_upd_progress,
                )
                progress_bar.progress(1.0)
                status_placeholder.empty()
                progress_bar.empty()
                st.success(f"✅ {prof.get('name', '')} updated!")
                st.rerun()
            except Exception as _e:
                status_placeholder.empty()
                progress_bar.empty()
                st.error(f"Update failed: {_e}")
                logger.error(f"In-place professor update failed: {_e}", exc_info=True)

    st.subheader("📋 Professor Details")

    if prof:
        _display_professor_detail(prof, dm)
    else:
        st.info("👆 Click a row in the table above to view professor details.")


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

                    # archive the raw file on disk for this user
                    try:
                        um = st.session_state.user_manager
                        um.save_resume(
                            st.session_state.username,
                            uploaded_file.getvalue(),
                            uploaded_file.name,
                        )
                        # save_resume() already invalidated the old cache;
                        # now persist the freshly parsed result as new cache
                        um.save_cached_resume_data(
                            st.session_state.username,
                            resume_data,
                        )
                    except Exception:
                        # non-critical if archiving fails
                        logger.warning("Failed to archive uploaded resume")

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

                    # recompute overlap score for all existing professors
                    try:
                        researcher = get_researcher()
                        updated = researcher.recalc_all_overlaps(resume_data)
                        if updated:
                            st.info(f"Research overlap score updated for {updated} professor(s).")
                    except Exception as e:
                        logger.warning(f"Failed to recalc overlaps after resume upload: {e}")

                    st.success("Resume parsed successfully!")
                    st.rerun()

                except Exception as e:
                    st.error(f"Failed to parse resume: {str(e)}")

    # -----------------------------------------------------------------
    # Archived resumes management section
    # -----------------------------------------------------------------
    st.markdown("---")
    st.subheader("📁 Archived Resumes")
    um = st.session_state.user_manager
    files = um.list_resumes(st.session_state.username)
    if files:
        for path in files:
            fname = path.name
            col1, col2, col3 = st.columns([5, 1, 1])
            with col1:
                st.write(fname)
            with col2:
                st.download_button(
                    "Download",
                    data=path.read_bytes(),
                    file_name=fname,
                    key=f"download_{fname}",
                )
            with col3:
                if st.button("Delete", key=f"delete_{fname}"):
                    if um.delete_resume(st.session_state.username, fname):
                        st.success(f"Deleted {fname}")
                        st.rerun()
    else:
        st.info("No archived resumes yet.")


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
            # support both old and new memory key names
            mtype = mem.get("type") or mem.get("memory_type")
            mkey = mem.get("key") or mem.get("memory_key")
            mval = mem.get("value") or mem.get("memory_value")
            if mtype is None or mkey is None or mval is None:
                continue
            # when the key encodes the URL and the value is exactly the same URL
            # (which happens for "research from URL" searches), displaying both
            # looks redundant. collapse them into a single entry.
            if mkey.startswith("url:"):
                url_part = mkey.split(":", 1)[1]
                if url_part == mval:
                    st.text(f"[{mtype}] {mval}")
                    continue
            st.text(f"[{mtype}] {mkey}: {mval[:100]}")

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
    # expand to show full details; users should see every configured field
    with st.expander(
        f"📋 {data.get('name', 'Unknown')} - {data.get('university', 'N/A')}",
        expanded=True,
    ):
        # iterate through all defined fields, showing value or N/A explicitly
        # NOTE: skip the draft_email field here because it is rendered below
        # as a formatted code block.  leaving it in the iteration would
        # cause the same content to appear twice.
        for key, label in config.PROFESSOR_FIELDS.items():
            if key == "draft_email":
                continue
            val = data.get(key, "N/A") or "N/A"
            # special handling for links to keep markdown formatting
            if key.endswith("_url") or key in ("homepage", "personal_website", "cv_link"):
                _display_link(label, val)
            else:
                st.markdown(f"**{label}:** {val}")
        # display draft email separately as a code block if present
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
            dm.update_notes(prof["id"], notes or "")
            st.success("Notes saved!")

        # Confidence badge
        confidence = prof.get("data_confidence", "Unverified")
        if confidence == "Verified":
            st.success(f"🟢 {confidence}")
        elif confidence == "Inferred":
            st.warning(f"🟡 {confidence}")
        else:
            st.error(f"🔴 {confidence}")

        # Professor search history (memory entries)
        # Shows the exact inputs the user typed when researching this professor.
        try:
            username = st.session_state.get("username", "")
            if username:
                history = _get_professor_memory_history(
                    prof.get("name", ""), prof.get("university", ""), limit=10
                )
                st.markdown("---")
                st.markdown("**🔁 Search History (most recent first):**")
                if history:
                    import json as _json
                    for entry in history:
                        ts = entry.get("created_at", "")
                        raw = entry.get("memory_value", "")
                        try:
                            data = _json.loads(raw)
                        except Exception:
                            st.markdown(f"- `{ts}` {raw}")
                            continue
                        source = data.get("source", "")
                        if source == "research_professor":
                            # show the exact form fields the user filled in
                            parts = []
                            if data.get("professor_name"):
                                parts.append(f"**Name:** {data['professor_name']}")
                            if data.get("university"):
                                parts.append(f"**University:** {data['university']}")
                            if data.get("department"):
                                parts.append(f"**Dept:** {data['department']}")
                            if data.get("homepage_url"):
                                parts.append(f"**Homepage URL:** {data['homepage_url']}")
                            if data.get("additional_info"):
                                parts.append(f"**Additional Info:** {data['additional_info']}")
                            summary = " · ".join(parts) if parts else "(no fields entered)"
                            st.markdown(f"- `{ts}` [📖 Research a Professor] {summary}")
                        elif source == "research_from_url":
                            # Show the URLs the user entered.
                            url_parts = []
                            if data.get("university_url"):
                                url_parts.append(f"**Listing:** {data['university_url']}")
                            if data.get("staff_website"):
                                url_parts.append(f"**Staff:** {data['staff_website']}")
                            if data.get("personal_homepage"):
                                url_parts.append(f"**Homepage:** {data['personal_homepage']}")
                            if data.get("professor_name"):
                                url_parts.append(f"**Name:** {data['professor_name']}")
                            # Legacy: old format stored a single "url" field.
                            if not url_parts and data.get("url"):
                                url_parts.append(f"**URL:** {data['url']}")
                            summary = " · ".join(url_parts) if url_parts else "(unknown)"
                            st.markdown(f"- `{ts}` [🌐 Research from URL] {summary}")
                        else:
                            # legacy / unknown format — show raw
                            st.markdown(f"- `{ts}` {raw}")
                else:
                    st.markdown("_No search history available for this professor._")
        except Exception:
            pass

    with col1:
        _display_professor_card(prof)


def _display_link(label: str, url=None):
    """Display a link if available."""
    if url and url != "N/A":
        st.markdown(f"{label}: [{url[:50]}...]({url})" if len(str(url)) > 50 else f"{label}: [{url}]({url})")
    else:
        st.markdown(f"{label}: N/A")


# Custom exception used to signal cooperative cancellation
class OperationCancelled(Exception):
    pass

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
        st.session_state.pop("_prof_page_interacted", None)
        st.session_state.pop("selected_prof_id", None)
        st.session_state.pop("_aggrid_last_sel_id", None)
        st.session_state.pop("_aggrid_prev_sel_id", None)
        st.session_state["_prof_render"] = 0
        show_research_professor_page()
    elif page == "🌐 Research from URL":
        st.session_state.pop("_prof_page_interacted", None)
        st.session_state.pop("selected_prof_id", None)
        st.session_state.pop("_aggrid_last_sel_id", None)
        st.session_state.pop("_aggrid_prev_sel_id", None)
        st.session_state["_prof_render"] = 0
        show_research_from_url_page()
    elif page == "📊 My Professors":
        show_professors_page()
    elif page == "📄 My Resume":
        show_upload_resume_page()
    elif page == "⚙️ Settings":
        show_settings_page()


if __name__ == "__main__":
    main()
