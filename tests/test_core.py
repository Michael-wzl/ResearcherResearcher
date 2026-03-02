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
from unittest.mock import patch, MagicMock

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))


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
            "email": "john@mit.edu",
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
            "email": "bob@harvard.edu",
        })
        self.dm.add_or_update_professor({
            "name": "Bob Lee",
            "university": "Harvard",
            "email": "N/A",  # Should NOT overwrite
            "department": "Math",
        })
        professors = self.dm.get_all_professors()
        bob = [p for p in professors if p["name"] == "Bob Lee"][0]
        self.assertEqual(bob["email"], "bob@harvard.edu")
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
        self.assertEqual(prof["name"], "Dr. Test")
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
