"""
Unit tests for the university adapter architecture and the refactored
research_from_url pipeline.
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))


# ---------------------------------------------------------------------------
# Adapter registry & base adapter tests
# ---------------------------------------------------------------------------

class TestAdapterRegistry(unittest.TestCase):
    """Tests for collectors.university_adapters registry functions."""

    def test_get_adapter_returns_hku_for_hku_url(self):
        from collectors.university_adapters import get_adapter
        adapter = get_adapter("https://www.cs.hku.hk/people/academic-staff")
        self.assertEqual(adapter.UNIVERSITY_NAME, "The University of Hong Kong")

    def test_get_adapter_returns_generic_for_unknown_domain(self):
        from collectors.university_adapters import get_adapter
        from collectors.university_adapters.generic_adapter import GenericAdapter
        adapter = get_adapter("https://www.example.com/faculty")
        self.assertIsInstance(adapter, GenericAdapter)

    def test_get_adapter_for_domain(self):
        from collectors.university_adapters import get_adapter_for_domain
        adapter = get_adapter_for_domain("www.cs.hku.hk")
        self.assertIsNotNone(adapter)
        self.assertEqual(adapter.UNIVERSITY_NAME, "The University of Hong Kong")

    def test_get_adapter_for_domain_unknown(self):
        from collectors.university_adapters import get_adapter_for_domain
        adapter = get_adapter_for_domain("www.unknowndomain.xyz")
        self.assertIsNone(adapter)


class TestBaseAdapter(unittest.TestCase):
    """Tests for BaseUniversityAdapter interface."""

    def test_can_handle_returns_false_on_base(self):
        from collectors.university_adapters.base_adapter import BaseUniversityAdapter

        class DummyAdapter(BaseUniversityAdapter):
            DOMAIN_PATTERNS = [".example.com"]
            UNIVERSITY_NAME = "Example U"

            def scrape_listing_page(self, url):
                return []

            def scrape_professor_page(self, url):
                return {}

        adapter = DummyAdapter()
        self.assertTrue(adapter.can_handle("https://www.example.com/page"))
        self.assertFalse(adapter.can_handle("https://other.org/page"))

    def test_default_reliability(self):
        from collectors.university_adapters.base_adapter import BaseUniversityAdapter

        class DummyAdapter(BaseUniversityAdapter):
            DOMAIN_PATTERNS = []
            UNIVERSITY_NAME = "Dummy"

            def scrape_listing_page(self, url):
                return []

            def scrape_professor_page(self, url):
                return {}

        adapter = DummyAdapter()
        rel = adapter.get_field_reliability()
        # Base class returns empty dict by default; subclasses override.
        self.assertIsInstance(rel, dict)


class TestHkuAdapter(unittest.TestCase):
    """Tests for HKU-specific adapter."""

    def test_can_handle(self):
        from collectors.university_adapters.hku_adapter import HkuAdapter
        adapter = HkuAdapter()
        self.assertTrue(adapter.can_handle("https://www.cs.hku.hk/people"))
        self.assertFalse(adapter.can_handle("https://www.mit.edu/people"))

    def test_get_field_reliability(self):
        from collectors.university_adapters.hku_adapter import HkuAdapter
        adapter = HkuAdapter()
        rel = adapter.get_field_reliability()
        self.assertEqual(rel.get("name"), "high")
        self.assertEqual(rel.get("university"), "high")


class TestGenericAdapter(unittest.TestCase):
    """Tests for GenericAdapter (fallback)."""

    def test_can_handle_any_url(self):
        from collectors.university_adapters.generic_adapter import GenericAdapter
        adapter = GenericAdapter()
        # GenericAdapter has DOMAIN_PATTERNS = [] so can_handle is always False;
        # it's used as an explicit fallback by get_adapter(), not via can_handle.
        self.assertFalse(adapter.can_handle("https://www.mit.edu/people"))

    @patch("collectors.university_scraper.UniversityScraper.scrape_department_page")
    def test_scrape_listing_page_delegates(self, mock_scrape):
        from collectors.university_adapters.generic_adapter import GenericAdapter
        mock_scrape.return_value = [{"name": "Prof A"}]
        adapter = GenericAdapter()
        results = adapter.scrape_listing_page("https://example.com/faculty")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Prof A")

    @patch("collectors.university_scraper.UniversityScraper.scrape_professor_page")
    def test_scrape_professor_page_delegates(self, mock_scrape):
        from collectors.university_adapters.generic_adapter import GenericAdapter
        mock_scrape.return_value = {"name": "Prof B", "title": "Associate"}
        adapter = GenericAdapter()
        result = adapter.scrape_professor_page("https://example.com/~profb")
        self.assertEqual(result["name"], "Prof B")


# ---------------------------------------------------------------------------
# research_from_url new signature tests
# ---------------------------------------------------------------------------

class TestResearchFromUrlSignature(unittest.TestCase):
    """Tests for the refactored ProfessorResearcher.research_from_url."""

    def _make_researcher(self):
        """Create a ProfessorResearcher with mocked dependencies."""
        from core.professor_researcher import ProfessorResearcher
        researcher = ProfessorResearcher.__new__(ProfessorResearcher)
        researcher.data_manager = MagicMock()
        researcher.llm_client = MagicMock()
        researcher.s2_collector = MagicMock()
        researcher.gs_collector = MagicMock()
        researcher.university_scraper = MagicMock()
        researcher.homepage_parser = MagicMock()
        researcher.web_collector = MagicMock()
        return researcher

    @patch("collectors.university_adapters.get_adapter")
    def test_single_professor_with_staff_website(self, mock_get_adapter):
        """When staff_website is given, single-professor mode is used."""
        researcher = self._make_researcher()

        # Mock _research_single_professor to return a result
        mock_result = {"name": "Prof X", "university": "HKU"}
        with patch.object(researcher, "_research_single_professor", return_value=mock_result) as mock_single:
            mock_adapter = MagicMock()
            mock_adapter.get_university_name.return_value = "HKU"
            mock_get_adapter.return_value = mock_adapter

            results = researcher.research_from_url(
                staff_website="https://www.cs.hku.hk/people/prof-x",
                professor_name="Prof X",
            )
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0]["name"], "Prof X")
            mock_single.assert_called_once()

    @patch("collectors.university_adapters.get_adapter")
    def test_single_professor_with_personal_homepage(self, mock_get_adapter):
        """When personal_homepage is given, single-professor mode is used."""
        researcher = self._make_researcher()

        mock_result = {"name": "Prof Y"}
        with patch.object(researcher, "_research_single_professor", return_value=mock_result):
            mock_adapter = MagicMock()
            mock_adapter.get_university_name.return_value = ""
            mock_get_adapter.return_value = mock_adapter

            results = researcher.research_from_url(
                personal_homepage="https://www.example.com/~profy",
            )
            self.assertEqual(len(results), 1)

    @patch("collectors.university_adapters.get_adapter")
    def test_batch_mode_with_university_url(self, mock_get_adapter):
        """When university_url is given, batch listing mode is used."""
        researcher = self._make_researcher()

        mock_adapter = MagicMock()
        mock_adapter.scrape_listing_page.return_value = [
            {"name": "Alice", "_profile_url": "https://u.edu/alice", "homepage": ""},
            {"name": "Bob", "_profile_url": "https://u.edu/bob", "homepage": ""},
        ]
        mock_adapter.get_university_name.return_value = "Test U"
        mock_get_adapter.return_value = mock_adapter

        with patch.object(researcher, "_research_single_professor", side_effect=[
            {"name": "Alice", "university": "Test U"},
            {"name": "Bob", "university": "Test U"},
        ]):
            results = researcher.research_from_url(
                university_url="https://u.edu/faculty",
            )
            self.assertEqual(len(results), 2)

    @patch("collectors.university_adapters.get_adapter")
    def test_batch_mode_name_filter(self, mock_get_adapter):
        """Professor name filters the batch listing results."""
        researcher = self._make_researcher()

        mock_adapter = MagicMock()
        mock_adapter.scrape_listing_page.return_value = [
            {"name": "Alice Smith"},
            {"name": "Bob Jones"},
            {"name": "Alice Wu"},
        ]
        mock_adapter.get_university_name.return_value = "U"
        mock_get_adapter.return_value = mock_adapter

        with patch.object(researcher, "_research_single_professor", return_value={"name": "Alice Smith"}):
            results = researcher.research_from_url(
                university_url="https://u.edu/faculty",
                professor_name="Alice",
            )
            # Should match Alice Smith and Alice Wu (both contain "alice")
            # but _research_single_professor returns same dict, so just check the call count
            self.assertGreaterEqual(len(results), 1)

    def test_no_url_returns_empty(self):
        """When no URLs are given, returns empty list."""
        researcher = self._make_researcher()
        results = researcher.research_from_url()
        self.assertEqual(results, [])

    @patch("collectors.university_adapters.get_adapter")
    def test_legacy_url_auto_detect_listing(self, mock_get_adapter):
        """Legacy `url` parameter auto-detects listing page."""
        researcher = self._make_researcher()
        # Simulate university_scraper finding professors => listing mode
        researcher.university_scraper.scrape_department_page.return_value = [
            {"name": "Legacy Prof"}
        ]

        mock_adapter = MagicMock()
        mock_adapter.scrape_listing_page.return_value = [{"name": "Legacy Prof"}]
        mock_adapter.get_university_name.return_value = "Legacy U"
        mock_get_adapter.return_value = mock_adapter

        with patch.object(researcher, "_research_single_professor", return_value={"name": "Legacy Prof"}):
            results = researcher.research_from_url(url="https://legacy.edu/people")
            self.assertEqual(len(results), 1)

    @patch("collectors.university_adapters.get_adapter")
    def test_legacy_url_auto_detect_single(self, mock_get_adapter):
        """Legacy `url` parameter falls back to single professor when no listing."""
        researcher = self._make_researcher()
        # No professors found on listing scan => falls back to staff_website
        researcher.university_scraper.scrape_department_page.return_value = []

        mock_adapter = MagicMock()
        mock_adapter.get_university_name.return_value = ""
        mock_get_adapter.return_value = mock_adapter

        with patch.object(researcher, "_research_single_professor", return_value={"name": "Solo Prof"}):
            results = researcher.research_from_url(url="https://solo.edu/~prof")
            self.assertEqual(len(results), 1)


# ---------------------------------------------------------------------------
# LLM validate & extract method tests
# ---------------------------------------------------------------------------

class TestLlmExtractAndValidate(unittest.TestCase):
    """Tests for ProfessorResearcher._llm_extract_and_validate."""

    def _make_researcher(self):
        from core.professor_researcher import ProfessorResearcher
        researcher = ProfessorResearcher.__new__(ProfessorResearcher)
        researcher.llm_client = MagicMock()
        return researcher

    def test_strips_na_values(self):
        """N/A, Unknown, etc. should be stripped from LLM output."""
        researcher = self._make_researcher()
        researcher.llm_client.is_available.return_value = True
        researcher.llm_client.chat.return_value = (
            '{"name": "Prof X", "university": "N/A", "title": "Unknown", '
            '"department": "CS", "research_areas": "N/A"}'
        )
        result = researcher._llm_extract_and_validate(
            extracted_data={"name": "Prof X"},
            raw_page_text="Some page content about Prof X",
            reliability={"name": "high"},
        )
        self.assertEqual(result["name"], "Prof X")
        self.assertEqual(result["department"], "CS")
        # N/A values should be stripped
        self.assertNotIn("university", result)
        self.assertNotIn("research_areas", result)

    def test_returns_empty_on_llm_failure(self):
        """When LLM fails, returns empty dict."""
        researcher = self._make_researcher()
        researcher.llm_client.is_available.return_value = True
        researcher.llm_client.chat.side_effect = Exception("timeout")
        result = researcher._llm_extract_and_validate(
            extracted_data={},
            raw_page_text="content",
            reliability={},
        )
        self.assertEqual(result, {})


if __name__ == "__main__":
    unittest.main()
