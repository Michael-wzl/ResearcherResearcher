"""
Basic tests for the Streamlit application logic.
Because Streamlit is stateful and interactive, we only verify
small pieces of logic such as sidebar navigation button behavior.
"""

import sys
import unittest
from unittest.mock import MagicMock, patch
from pathlib import Path

# ensure project root is importable
sys.path.insert(0, str(Path(__file__).parent.parent))

import sys
import types

# create a fake streamlit module before importing app so that app.py can
# import it without raising ImportError during tests.
if "streamlit" not in sys.modules:
    fake_module = types.ModuleType("streamlit")
    # session_state needs to support both attribute access and membership tests
    class FakeState(dict):
        def __getattr__(self, name):
            return self.get(name, None)
        def __setattr__(self, name, value):
            self[name] = value
    fake_module.session_state = FakeState()

    # no-op helper functions expected by app
    fake_module.set_page_config = lambda *args, **kwargs: None
    fake_module.title = lambda *args, **kwargs: None
    fake_module.markdown = lambda *args, **kwargs: None
    fake_module.radio = lambda *args, **kwargs: None
    fake_module.metric = lambda *args, **kwargs: None
    fake_module.success = lambda *args, **kwargs: None
    fake_module.info = lambda *args, **kwargs: None
    fake_module.header = lambda *args, **kwargs: None
    fake_module.dataframe = lambda *args, **kwargs: None
    fake_module.subheader = lambda *args, **kwargs: None
    fake_module.spinner = lambda *args, **kwargs: make_ctx()
    fake_module.header = lambda *args, **kwargs: None

    # convenience context manager factory for sidebar/container/progress/empty
    def make_ctx():
        ctx = MagicMock()
        ctx.__enter__.return_value = ctx
        ctx.__exit__.return_value = False
        ctx.text = lambda *a, **k: None
        ctx.progress = lambda *a, **k: None
        return ctx

    fake_module.sidebar = make_ctx()
    fake_module.container = make_ctx()
    fake_module.progress = make_ctx()
    fake_module.empty = make_ctx()
    # simple columns stub returning context managers for each column
    def _fake_columns(*args, **kwargs):
        # args[0] may be a list of proportions or an int
        count = 2
        if args:
            first = args[0]
            if isinstance(first, int):
                count = first
            else:
                try:
                    count = len(first)
                except Exception:
                    count = 2
        return tuple(make_ctx() for _ in range(count))
    fake_module.columns = _fake_columns

    # button defaults to False; individual tests can override as needed
    fake_module.button = lambda *args, **kwargs: False
    # selectbox stub returns first option by default
    fake_module.selectbox = lambda *args, **kwargs: args[1][0] if len(args) > 1 and isinstance(args[1], (list, tuple)) else None
    fake_module.text_area = lambda *args, **kwargs: ""
    fake_module.error = lambda *args, **kwargs: None
    fake_module.expander = lambda *args, **kwargs: make_ctx()

    sys.modules["streamlit"] = fake_module

# bcrypt is used by core.user_manager; stub it so imports succeed without the
# actual package installed. We use a simple deterministic implementation so
# that password checks behave sensibly across the full test suite.
if "bcrypt" not in sys.modules:
    import types

    fake_bcrypt = types.SimpleNamespace()
    # simple deterministic hash implementation
    def fake_hashpw(pw, salt):
        # pw may be bytes or str
        if isinstance(pw, bytes):
            pw_bytes = pw
        else:
            pw_bytes = pw.encode("utf-8")
        return pw_bytes + b"_hashed"

    def fake_checkpw(pw, h):
        if isinstance(pw, bytes):
            pw_bytes = pw
        else:
            pw_bytes = pw.encode("utf-8")
        return h == pw_bytes + b"_hashed"

    fake_bcrypt.hashpw = fake_hashpw
    fake_bcrypt.gensalt = lambda: b"fakesalt"
    fake_bcrypt.checkpw = fake_checkpw
    sys.modules["bcrypt"] = fake_bcrypt

import app
import streamlit as st
import config


class TestAppSidebar(unittest.TestCase):
    """Tests for sidebar behavior."""

    def setUp(self):
        # reset any streamlit session_state keys that might be used
        st.session_state.clear()
        # make sure user_manager has the minimal interface
        um = MagicMock()
        um.get_user_info.return_value = {"display_name": "Tester"}
        st.session_state.user_manager = um
        st.session_state.username = "tester"

        # stub get_data_manager to return count
        dm = MagicMock()
        dm.get_record_count.return_value = 42
        app.get_data_manager = lambda: dm

    @patch("streamlit.sidebar", new_callable=lambda: MagicMock(__enter__=lambda s: s, __exit__=lambda s, *args: False))
    def test_sidebar_button_navigates(self, mock_sidebar):
        """Clicking the total count button should switch to My Professors."""
        # stub radio to return initial page
        st.radio = lambda *args, **kwargs: "🔍 Research Professor"
        # when button label contains the total count, return True
        def fake_button(label, **kwargs):
            if "Total Professors" in label:
                return True
            return False
        st.button = fake_button

        page = app.show_sidebar()
        self.assertEqual(page, "📊 My Professors")

    def test_export_button_on_professors_page_calls_export(self):
        """The export button on the My Professors page should trigger a full export."""
        # stub data manager and inject
        dm = MagicMock()
        # ensure there is at least one professor so page renders the export buttons
        dm.get_all_professors.return_value = [{"id":1, "name":"A","university":"U"}]
        dm.export_to_excel = MagicMock(return_value=__file__)
        app.get_data_manager = lambda: dm

        # stub other widgets to satisfy page logic
        st.text_input = lambda *args, **kwargs: ""
        # selectbox returns first option in the provided list
        st.selectbox = lambda label, options, **kwargs: options[0] if options else None

        # simulate the single export button pressing
        def fake_button(label, **kwargs):
            if label == "📥 Export All to Excel":
                return True
            return False
        st.button = fake_button
        # track download button invocation
        download_calls = []
        def fake_download(*args, **kwargs):
            download_calls.append((args, kwargs))
        st.download_button = fake_download
        # call page, should invoke export once
        app.show_professors_page()
        dm.export_to_excel.assert_called_once()
        self.assertEqual(len(download_calls), 1, "download button should be shown once after export")

    def test_detail_view_displays_all_fields(self):
        """The detailed card should render every configured field even if empty."""
        # prepare a minimal professor record (only required fields)
        prof = {"id": 1, "name": "Test", "university": "U"}
        # capture markdown output
        rendered = []
        st.markdown = lambda text, **kwargs: rendered.append(text)
        # also capture st.code calls (draft_email is rendered via st.code)
        code_rendered = []
        st.code = lambda text, **kwargs: code_rendered.append(str(text))
        # call the private helper directly
        app._display_professor_card(prof)
        # verify that each label in config.PROFESSOR_FIELDS appears somewhere.
        # draft_email is handled specially: its label is emitted via st.markdown
        # and its value via st.code, so we check markdown for the label text.
        for key, label in config.PROFESSOR_FIELDS.items():
            if key == "draft_email":
                # label is written as "**✉️ Draft Cold Email:**" only when value
                # is present; when value is missing the code block is skipped.
                # The important thing is NO duplicate plain-text row is rendered.
                continue
            found = any(label in str(entry) for entry in rendered)
            self.assertTrue(found, f"Label '{label}' should be rendered")

    def test_detail_view_shows_memory_history(self):
        """If the user has memory entries for a professor, they should be listed."""
        prof = {"id": 1, "name": "Test", "university": "U"}
        # prepare a fake history list to be returned
        history = [
            {"memory_key": "professor:Test::U:1", "memory_value": '{"homepage":"h1"}', "created_at": "2026-01-01"},
            {"memory_key": "professor:Test::U:2", "memory_value": '{"homepage":"h2"}', "created_at": "2026-02-01"},
        ]
        st.session_state.user_manager.get_professor_memories.return_value = history
        rendered = []
        st.markdown = lambda text, **kwargs: rendered.append(str(text))
        # the detail function also uses DataManager for status/notes logic; just supply a dummy
        dm = MagicMock()
        app._display_professor_detail(prof, dm)
        # both entries should appear in the markdown output
        self.assertTrue(any("2026-01-01" in txt for txt in rendered))
        self.assertTrue(any("h1" in txt for txt in rendered))
        self.assertTrue(any("2026-02-01" in txt for txt in rendered))
        self.assertTrue(any("h2" in txt for txt in rendered))
        # there should also be a separator and header text
        self.assertTrue(any("Search History" in txt for txt in rendered))

    def test_detail_view_shows_empty_history_message(self):
        """Even when there are no history entries, the section header should appear."""
        prof = {"id": 1, "name": "Test", "university": "U"}
        # return empty history
        st.session_state.user_manager.get_professor_memories.return_value = []
        rendered = []
        st.markdown = lambda text, **kwargs: rendered.append(str(text))
        dm = MagicMock()
        app._display_professor_detail(prof, dm)
        # header should be present
        self.assertTrue(any("Search History" in txt for txt in rendered))
        # empty message should appear
        self.assertTrue(any("No search history" in txt for txt in rendered))

    def test_get_professor_memory_history_helper(self):
        """The helper should call user_manager and return its value."""
        # prepare return value
        expected = ["entry1", "entry2"]
        st.session_state.user_manager.get_professor_memories.return_value = expected
        result = app._get_professor_memory_history("Name", "Uni", limit=3)
        self.assertEqual(result, expected)
        # verify the right key was constructed and passed
        st.session_state.user_manager.get_professor_memories.assert_called_with(
            "tester", "professor:Name::Uni", limit=3
        )

    def test_get_professor_memory_urls_helper(self):
        """URL extractor should return homepage/staff from the most recent entry."""
        # prepare a fake history entry with both urls
        hist_entry = {"memory_value": '{"homepage":"h1","personal_website":"s1"}'}
        st.session_state.user_manager.get_professor_memories.return_value = [hist_entry]
        urls = app._get_professor_memory_urls("Name", "Uni")
        self.assertEqual(urls, {"homepage": "h1", "personal_website": "s1"})

    def test_show_professors_respects_selected_id(self):
        """If session_state.selected_prof_id is set, that professor is used."""
        fake_list = [
            {"id": 1, "name": "Prof X", "university": "U"},
            {"id": 2, "name": "Prof Y", "university": "U"},
        ]
        # return a minimal data manager supporting required methods
        app.get_data_manager = lambda: types.SimpleNamespace(
            get_all_professors=lambda: fake_list,
            export_to_excel=lambda: "/tmp/fake.xlsx",
        )

        # mark id 2 as selected
        st.session_state.selected_prof_id = 2

        # intercept detail display to capture which prof is shown
        shown = {}
        def fake_display(prof, dm):
            shown['id'] = prof.get('id')
        app._display_professor_detail = fake_display

        # stub text_input used earlier
        st.text_input = lambda *args, **kwargs: ""

        app.show_professors_page()
        self.assertEqual(shown.get('id'), 2)



if __name__ == "__main__":
    unittest.main()
