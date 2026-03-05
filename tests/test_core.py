"""
Unit tests for core modules: data_manager, user_manager.
These tests use temporary databases so they don't affect real data.
"""

import os
import sys
import shutil
import tempfile
import unittest
from pathlib import Path
import config
from unittest.mock import patch, MagicMock

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

# bcrypt may not be installed in test environment; provide simple fake implementation
import types
if "bcrypt" not in sys.modules:
    fake_bcrypt = types.SimpleNamespace()
    # simple deterministic hash: append constant suffix
    # support being called with str or bytes
    def fake_hashpw(pw, salt):
        if isinstance(pw, bytes):
            pw_bytes = pw
        else:
            pw_bytes = pw.encode("utf-8")
        return pw_bytes + b"_hashed"

    fake_bcrypt.hashpw = fake_hashpw
    fake_bcrypt.gensalt = lambda: b"fakesalt"
    def fake_checkpw(pw, h):
        if isinstance(pw, bytes):
            pw_bytes = pw
        else:
            pw_bytes = pw.encode("utf-8")
        return h == pw_bytes + b"_hashed"

    fake_bcrypt.checkpw = fake_checkpw
    sys.modules["bcrypt"] = fake_bcrypt


class TestDataManager(unittest.TestCase):
    """Tests for core.data_manager.DataManager."""

    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp())
        self.db_path = self.temp_dir / "test_professors.db"
        self.excel_path = self.temp_dir / "test_professors.xlsx"

        from core.data_manager import DataManager
        self.dm = DataManager(db_path=self.db_path, excel_path=self.excel_path)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_init_creates_db(self):
        """Test that initialization creates the database file."""
        self.assertTrue(self.db_path.exists())

    def test_add_professor(self):
        """Test adding a new professor record."""
        action, record_id = self.dm.add_or_update_professor({
            "name": "John Smith",
            "university": "MIT",
            "department": "Computer Science",
            "contact_email": "john@mit.edu",
        })
        self.assertEqual(action, "added")
        self.assertGreater(record_id, 0)

    def test_add_professor_requires_name(self):
        """Test that name is required."""
        with self.assertRaises(ValueError):
            self.dm.add_or_update_professor({"university": "MIT"})

    def test_update_professor(self):
        """Test updating an existing professor record."""
        self.dm.add_or_update_professor({
            "name": "Jane Doe",
            "university": "Stanford",
            "email": "jane@stanford.edu",
        })
        action, record_id = self.dm.add_or_update_professor({
            "name": "Jane Doe",
            "university": "Stanford",
            "department": "Physics",
        })
        self.assertEqual(action, "updated")

    def test_merge_update_no_overwrite(self):
        """Test that merge update doesn't overwrite existing data with N/A."""
        self.dm.add_or_update_professor({
            "name": "Bob Lee",
            "university": "Harvard",
            "contact_email": "bob@harvard.edu",
        })
        self.dm.add_or_update_professor({
            "name": "Bob Lee",
            "university": "Harvard",
            "contact_email": "N/A",  # Should NOT overwrite
            "department": "Math",
        })
        professors = self.dm.get_all_professors()
        bob = [p for p in professors if p["name"] == "Bob Lee"][0]
        self.assertEqual(bob.get("contact_email"), "bob@harvard.edu")
        self.assertEqual(bob["department"], "Math")

    def test_get_all_professors(self):
        """Test retrieving all professor records."""
        self.dm.add_or_update_professor({"name": "Prof A", "university": "UCLA"})
        self.dm.add_or_update_professor({"name": "Prof B", "university": "Yale"})
        professors = self.dm.get_all_professors()
        self.assertEqual(len(professors), 2)

    def test_get_professor_by_id(self):
        """Test retrieving a professor by ID."""
        _, record_id = self.dm.add_or_update_professor({
            "name": "Dr. Test",
            "university": "Oxford",
        })
        prof = self.dm.get_professor(record_id)
        self.assertIsNotNone(prof)
        # "Dr." prefix is stripped by normalize_professor_name
        self.assertEqual(prof["name"], "Test")
        self.assertEqual(prof["university"], "Oxford")

    def test_get_professor_nonexistent(self):
        """Test retrieving a nonexistent professor returns None."""
        prof = self.dm.get_professor(999)
        self.assertIsNone(prof)

    def test_update_status(self):
        """Test updating professor status."""
        _, record_id = self.dm.add_or_update_professor({
            "name": "Dr. Status",
            "university": "Caltech",
        })
        # use the newly added helper method
        self.dm.update_professor_field(record_id, "status", "Contacted")
        prof = self.dm.get_professor(record_id)
        self.assertEqual(prof["status"], "Contacted")

    def test_search_professors(self):
        """Test searching professors by keyword."""
        self.dm.add_or_update_professor({
            "name": "Alice Zhang",
            "university": "CMU",
            "research_areas": "Machine Learning, NLP",
        })
        self.dm.add_or_update_professor({
            "name": "Bob Wang",
            "university": "Berkeley",
            "research_areas": "Computer Vision",
        })
        results = self.dm.search_professors("NLP")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Alice Zhang")

    def test_delete_professor(self):
        """Test deleting a professor record."""
        _, record_id = self.dm.add_or_update_professor({
            "name": "Dr. Delete",
            "university": "Princeton",
        })
        result = self.dm.delete_professor(record_id)
        self.assertTrue(result)
        prof = self.dm.get_professor(record_id)
        self.assertIsNone(prof)

    def test_export_to_excel(self):
        """Test exporting data to Excel."""
        self.dm.add_or_update_professor({
            "name": "Prof Excel",
            "university": "Columbia",
            "email": "excel@columbia.edu",
        })
        path = self.dm.export_to_excel()
        self.assertTrue(Path(path).exists())
        # verify that the generated file contains all headers defined in config
        import openpyxl

        wb = openpyxl.load_workbook(path)
        ws = wb.active
        headers = [cell.value for cell in ws[1]]
        # expected header order: id first, then all configured field names
        expected = ["id"] + list(config.PROFESSOR_FIELDS.values())
        # headers may contain trailing None values if excel added extra columns; trim
        headers = [h for h in headers if h is not None]
        self.assertEqual(headers, expected)

    def test_export_custom_records(self):
        """Test that export_to_excel can take an explicit list of records.

        This is useful for exporting the details view even if they haven't been
        saved to the database yet.
        """
        # create a fake professor dict containing some non-database-only fields
        record = {
            "id": 123,
            "name": "Temp Prof",
            "university": "Example U",
            "h_index": "42",
            "draft_email": "Hello there",
        }
        path = self.dm.export_to_excel(records=[record])
        self.assertTrue(Path(path).exists())
        import openpyxl
        wb = openpyxl.load_workbook(path)
        ws = wb.active
        headers = [cell.value for cell in ws[1]]
        # should include id and draft email headers
        self.assertIn("id", [h.lower() for h in headers if isinstance(h, str)])
        self.assertIn(config.PROFESSOR_FIELDS.get("draft_email"), headers)

    def test_empty_export(self):
        """Test exporting when there are no records."""
        path = self.dm.export_to_excel()
        self.assertTrue(Path(path).exists())

    def test_timestamps_are_set(self):
        """Test that created_at and updated_at are set."""
        _, record_id = self.dm.add_or_update_professor({
            "name": "Dr. Time",
            "university": "ETH Zurich",
        })
        prof = self.dm.get_professor(record_id)
        self.assertNotEqual(prof.get("created_at", ""), "")
        self.assertNotEqual(prof.get("updated_at", ""), "")

    def test_unique_constraint(self):
        """Test that same name+university doesn't create duplicates."""
        self.dm.add_or_update_professor({"name": "Dup Test", "university": "NYU"})
        self.dm.add_or_update_professor({"name": "Dup Test", "university": "NYU"})
        professors = self.dm.get_all_professors()
        dup_count = len([p for p in professors if p["name"] == "Dup Test"])
        self.assertEqual(dup_count, 1)

    def test_update_professor_fields(self):
        """Test updating multiple fields at once."""
        _, rid = self.dm.add_or_update_professor({"name": "Multi", "university": "MIT"})
        success = self.dm.update_professor_fields(rid, {"contact_email": "multi@mit.edu", "status": "Contacted"})
        self.assertTrue(success)
        prof = self.dm.get_professor(rid)
        # field returned should be contact_email
        self.assertEqual(prof.get("contact_email"), "multi@mit.edu")
        self.assertEqual(prof["status"], "Contacted")

    def test_recalc_overlap_updates(self):
        """ProfessorResearcher.recalc_all_overlaps should update scores."""
        # prepare two dummy professors
        self.dm.add_or_update_professor({"name": "P1", "university": "U1"})
        self.dm.add_or_update_professor({"name": "P2", "university": "U2"})
        from core.professor_researcher import ProfessorResearcher

        # stub _calculate_overlap to return a fixed score for testing
        pr = ProfessorResearcher(self.dm, None)
        def fake_calc(prof, resume):
            return {"research_overlap_score": "0.5"}
        pr._calculate_overlap = fake_calc

        updated = pr.recalc_all_overlaps({"dummy": True})
        self.assertEqual(updated, 2)
        profs = self.dm.get_all_professors()
        for prof in profs:
            self.assertEqual(prof["research_overlap_score"], "0.5")

    def test_homepage_fallback_to_personal_website(self):
        """If only personal_website is provided, homepage should be set to it."""
        action, rid = self.dm.add_or_update_professor({
            "name": "Prof Home",
            "university": "TestU",
            "personal_website": "https://testu.edu/~home",
        })
        self.assertEqual(action, "added")
        prof = self.dm.get_professor(rid)
        self.assertEqual(prof.get("homepage"), "https://testu.edu/~home")
        # personal_website should still remain intact
        self.assertEqual(prof.get("personal_website"), "https://testu.edu/~home")

    def test_homepage_not_overwritten_by_empty(self):
        """Existing homepage should not be overwritten by an N/A personal_website update."""
        _, rid = self.dm.add_or_update_professor({
            "name": "Prof Persist",
            "university": "TestU",
            "homepage": "https://testu.edu/~persist",
        })
        # now update with a blank personal_website; homepage should stay unchanged
        self.dm.add_or_update_professor({
            "name": "Prof Persist",
            "university": "TestU",
            "personal_website": "N/A",
        })
        prof = self.dm.get_professor(rid)
        self.assertEqual(prof.get("homepage"), "https://testu.edu/~persist")


class TestUserManager(unittest.TestCase):
    """Tests for core.user_manager.UserManager."""

    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp())
        # Patch config paths
        self.patches = [
            patch("config.DATA_DIR", self.temp_dir),
            patch("config.USERS_DATA_DIR", self.temp_dir / "users"),
        ]
        for p in self.patches:
            p.start()

        from core.user_manager import UserManager
        self.um = UserManager()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_register_success(self):
        """Test successful user registration."""
        success, msg = self.um.register("testuser", "password123")
        self.assertTrue(success)
        self.assertIn("successful", msg.lower())

    def test_register_duplicate(self):
        """Test registering duplicate username fails."""
        self.um.register("dupuser", "password123")
        success, msg = self.um.register("dupuser", "password456")
        self.assertFalse(success)
        self.assertIn("exists", msg.lower())

    def test_register_empty_username(self):
        """Test registration with empty username fails."""
        success, msg = self.um.register("", "password123")
        self.assertFalse(success)

    def test_register_short_password(self):
        """Test registration with short password fails."""
        success, msg = self.um.register("user1", "123")
        self.assertFalse(success)
        self.assertIn("6", msg)

    def test_login_success(self):
        """Test successful login."""
        self.um.register("loginuser", "mypassword")
        success, msg = self.um.login("loginuser", "mypassword")
        self.assertTrue(success)

    def test_login_wrong_password(self):
        """Test login with wrong password."""
        self.um.register("wrongpw", "correct")
        success, msg = self.um.login("wrongpw", "wrong")
        self.assertFalse(success)
        self.assertIn("incorrect", msg.lower())

    def test_login_nonexistent_user(self):
        """Test login for nonexistent user."""
        success, msg = self.um.login("ghostuser", "password")
        self.assertFalse(success)
        self.assertIn("not found", msg.lower())

    def test_get_user_info(self):
        """Test retrieving user information."""
        self.um.register("infouser", "password123", display_name="Info User")
        info = self.um.get_user_info("infouser")
        self.assertIsNotNone(info)
        self.assertEqual(info["username"], "infouser")
        self.assertEqual(info["display_name"], "Info User")

    def test_get_user_info_nonexistent(self):
        """Test get_user_info returns None for nonexistent user."""
        info = self.um.get_user_info("nobody")
        self.assertIsNone(info)

    def test_get_user_data_paths(self):
        """Test that user data paths are correct."""
        self.um.register("pathuser", "password123")
        db_path, excel_path = self.um.get_user_data_paths("pathuser")
        self.assertIn("pathuser", str(db_path))
        self.assertTrue(str(db_path).endswith(".db"))
        self.assertTrue(str(excel_path).endswith(".xlsx"))

    def test_user_directory_created(self):
        """Test user data directory is created on registration."""
        self.um.register("diruser", "password123")
        user_dir = self.temp_dir / "users" / "diruser"
        self.assertTrue(user_dir.exists())

    def test_resume_archiving(self):
        """Resumes uploaded by a user are saved, listed, downloadable, and removable."""
        username = "archiveuser"
        self.um.register(username, "password123")
        # create fake resume bytes
        data = b"resume content"
        filename = "cv.pdf"

        path = self.um.save_resume(username, data, filename)
        self.assertTrue(path.exists())

        files = self.um.list_resumes(username)
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].name.endswith("cv.pdf"))

        # delete and ensure removed
        removed = self.um.delete_resume(username, files[0].name)
        self.assertTrue(removed)
        self.assertEqual(self.um.list_resumes(username), [])

    def test_resume_cache_saved_and_loaded(self):
        """Parsed resume data can be saved to cache and retrieved."""
        username = "cacheuser"
        self.um.register(username, "password123")

        resume_data = {"name": "Alice", "skills": ["Python", "ML"], "_raw_text": "Alice..."}
        # No cache yet
        self.assertIsNone(self.um.get_cached_resume_data(username))

        self.um.save_cached_resume_data(username, resume_data)
        loaded = self.um.get_cached_resume_data(username)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded["name"], "Alice")
        self.assertEqual(loaded["skills"], ["Python", "ML"])

    def test_resume_cache_invalidated_on_save(self):
        """Saving a new resume file clears the parse cache."""
        username = "cacheinv_save"
        self.um.register(username, "password123")

        # populate cache
        self.um.save_cached_resume_data(username, {"name": "Bob"})
        self.assertIsNotNone(self.um.get_cached_resume_data(username))

        # saving a new file must invalidate the cache
        self.um.save_resume(username, b"new file bytes", "resume2.pdf")
        self.assertIsNone(self.um.get_cached_resume_data(username))

    def test_resume_cache_invalidated_on_delete(self):
        """Deleting a resume file clears the parse cache."""
        username = "cacheinv_del"
        self.um.register(username, "password123")

        # archive a file so we have something to delete
        self.um.save_resume(username, b"bytes", "cv.pdf")
        # populate cache manually (save_resume already invalidated; re-add)
        self.um.save_cached_resume_data(username, {"name": "Carol"})
        self.assertIsNotNone(self.um.get_cached_resume_data(username))

        # deleting the file must invalidate the cache
        files = self.um.list_resumes(username)
        self.um.delete_resume(username, files[0].name)
        self.assertIsNone(self.um.get_cached_resume_data(username))

    def test_list_resumes_excludes_cache_file(self):
        """list_resumes() should not include the _resume_cache.json file."""
        username = "listcacheuser"
        self.um.register(username, "password123")

        self.um.save_resume(username, b"bytes", "cv.pdf")
        self.um.save_cached_resume_data(username, {"name": "Dave"})

        files = self.um.list_resumes(username)
        names = [f.name for f in files]
        self.assertFalse(any(n == "_resume_cache.json" for n in names))
        self.assertEqual(len(files), 1)

    def test_update_output_language(self):
        """Test updating user output language."""
        self.um.register("languser", "password123")
        self.um.update_output_language("languser", "Chinese")
        info = self.um.get_user_info("languser")
        self.assertEqual(info["output_language"], "Chinese")

    def test_memory_save_and_get(self):
        """Test saving and retrieving user memory."""
        self.um.register("memuser", "password123")
        self.um.save_memory("memuser", "search", "last_query", "NLP professors at MIT")
        memories = self.um.get_memories("memuser", "search")
        self.assertTrue(len(memories) > 0)
        found = any(m["memory_key"] == "last_query" for m in memories)
        self.assertTrue(found)


if __name__ == "__main__":
    unittest.main()
