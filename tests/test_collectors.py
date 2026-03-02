"""
Unit tests for collectors module.
Tests use mocking to avoid actual network requests.
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock, PropertyMock

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))


class TestSemanticScholarCollector(unittest.TestCase):
    """Tests for SemanticScholarCollector."""

    def setUp(self):
        from collectors.semantic_scholar_collector import SemanticScholarCollector
        self.collector = SemanticScholarCollector()

    @patch("collectors.base_collector.BaseCollector._fetch_json")
    def test_search_author(self, mock_fetch):
        """Test searching for an author by name."""
        mock_fetch.return_value = {
            "data": [
                {
                    "authorId": "12345",
                    "name": "John Smith",
                    "affiliations": ["MIT"],
                    "paperCount": 50,
                    "citationCount": 1000,
                    "hIndex": 20,
                }
            ]
        }
        result = self.collector.search_author("John Smith")
        # search_author returns Optional[dict] (best match)
        self.assertIsNotNone(result)
        self.assertEqual(result["name"], "John Smith")

    @patch("collectors.base_collector.BaseCollector._fetch_json")
    def test_search_author_empty(self, mock_fetch):
        """Test search returns None when no results."""
        mock_fetch.return_value = {"data": []}
        result = self.collector.search_author("Nobody Exists")
        self.assertIsNone(result)

    @patch("collectors.base_collector.BaseCollector._fetch_json")
    def test_get_author_details(self, mock_fetch):
        """Test getting detailed author info."""
        mock_fetch.return_value = {
            "authorId": "12345",
            "name": "Jane Doe",
            "affiliations": ["Stanford"],
            "paperCount": 30,
            "citationCount": 500,
            "hIndex": 15,
            "url": "https://semanticscholar.org/author/12345",
        }
        result = self.collector.get_author_details("12345")
        self.assertIsNotNone(result)
        self.assertEqual(result["name"], "Jane Doe")

    @patch("collectors.base_collector.BaseCollector._fetch_json")
    def test_get_author_papers(self, mock_fetch):
        """Test retrieving author's papers."""
        mock_fetch.return_value = {
            "data": [
                {
                    "paperId": "p1",
                    "title": "Deep Learning for NLP",
                    "year": 2023,
                    "citationCount": 100,
                    "authors": [{"name": "Jane Doe"}],
                },
                {
                    "paperId": "p2",
                    "title": "Transformer Architecture",
                    "year": 2022,
                    "citationCount": 200,
                    "authors": [{"name": "Jane Doe"}, {"name": "John Smith"}],
                },
            ]
        }
        papers = self.collector.get_author_papers("12345", limit=2)
        self.assertEqual(len(papers), 2)
        self.assertEqual(papers[0]["title"], "Deep Learning for NLP")

    @patch("collectors.base_collector.BaseCollector._fetch_json")
    def test_collect_professor_data(self, mock_fetch):
        """Test the full collection pipeline."""
        # Mock search
        mock_fetch.side_effect = [
            # search_author response
            {
                "data": [
                    {
                        "authorId": "12345",
                        "name": "Test Prof",
                        "affiliations": ["MIT"],
                        "paperCount": 50,
                        "citationCount": 1000,
                        "hIndex": 20,
                    }
                ]
            },
            # get_author_details response
            {
                "authorId": "12345",
                "name": "Test Prof",
                "affiliations": ["MIT"],
                "paperCount": 50,
                "citationCount": 1000,
                "hIndex": 20,
                "url": "https://semanticscholar.org/author/12345",
            },
            # get_author_papers response
            {
                "data": [
                    {
                        "paperId": "p1",
                        "title": "Test Paper",
                        "year": 2023,
                        "citationCount": 50,
                        "authors": [{"name": "Test Prof"}],
                    }
                ]
            },
        ]
        data = self.collector.collect_professor_data("Test Prof", "MIT")
        self.assertIsInstance(data, dict)
        self.assertEqual(data.get("name"), "Test Prof")


class TestGoogleScholarCollector(unittest.TestCase):
    """Tests for GoogleScholarCollector."""

    def setUp(self):
        from collectors.google_scholar_collector import GoogleScholarCollector
        self.collector = GoogleScholarCollector()

    @patch("collectors.google_scholar_collector.GoogleScholarCollector._search_scholarly")
    def test_search_author(self, mock_search):
        """Test searching Google Scholar for an author."""
        mock_search.return_value = [
            {
                "name": "Alice Wang",
                "affiliation": "UC Berkeley",
                "scholar_id": "abc123",
                "citedby": 500,
            }
        ]
        results = self.collector.search_author("Alice Wang")
        self.assertIsInstance(results, list)

    @patch("collectors.google_scholar_collector.GoogleScholarCollector._search_scholarly")
    def test_collect_professor_data(self, mock_search):
        """Test collecting data from Google Scholar."""
        mock_search.return_value = [
            {
                "name": "Bob Chen",
                "affiliation": "UCLA",
                "scholar_id": "xyz789",
                "citedby": 200,
                "interests": ["AI", "ML"],
                "url_picture": "",
            }
        ]
        data = self.collector.collect_professor_data("Bob Chen", "UCLA")
        self.assertIsInstance(data, dict)


class TestHomepageParser(unittest.TestCase):
    """Tests for HomepageParser."""

    def setUp(self):
        from collectors.homepage_parser import HomepageParser
        self.parser = HomepageParser()

    @patch("collectors.base_collector.BaseCollector._fetch_url")
    def test_parse_homepage(self, mock_fetch):
        """Test parsing a professor homepage."""
        mock_fetch.return_value = """
        <html>
        <head><title>Dr. Test - Home</title></head>
        <body>
            <h1>Dr. Test</h1>
            <p>Email: test@example.edu</p>
            <p>I am a Professor of Computer Science at MIT.</p>
            <h2>Research</h2>
            <p>My research focuses on machine learning and NLP.</p>
            <h2>Students</h2>
            <ul>
                <li>Alice Wang (PhD)</li>
                <li>Bob Chen (MS)</li>
            </ul>
            <a href="https://linkedin.com/in/drtest">LinkedIn</a>
            <a href="cv.pdf">CV</a>
        </body>
        </html>
        """
        data = self.parser.parse_homepage("https://example.edu/~test")
        self.assertIsInstance(data, dict)

    @patch("collectors.base_collector.BaseCollector._fetch_url")
    def test_parse_homepage_empty(self, mock_fetch):
        """Test parsing returns empty dict when page is empty."""
        mock_fetch.return_value = None
        data = self.parser.parse_homepage("https://example.edu/~empty")
        self.assertIsInstance(data, dict)


class TestWebSearchCollector(unittest.TestCase):
    """Tests for WebSearchCollector."""

    def setUp(self):
        from collectors.web_search_collector import WebSearchCollector
        self.collector = WebSearchCollector()

    @patch("collectors.web_search_collector.WebSearchCollector._duckduckgo_search")
    def test_find_homepage(self, mock_search):
        """Test finding professor's homepage via web search."""
        mock_search.return_value = [
            {"href": "https://cs.stanford.edu/~prof", "title": "Prof Home"},
            {"href": "https://scholar.google.com/1234", "title": "Google Scholar"},
        ]
        url = self.collector.find_homepage("Test Prof", "Stanford")
        self.assertIsInstance(url, (str, type(None)))

    @patch("collectors.web_search_collector.WebSearchCollector._duckduckgo_search")
    def test_find_linkedin(self, mock_search):
        """Test finding LinkedIn profile via web search."""
        mock_search.return_value = [
            {"href": "https://www.linkedin.com/in/testprof", "title": "Test Prof - LinkedIn"},
        ]
        url = self.collector.find_linkedin("Test Prof", "MIT")
        if url:
            self.assertIn("linkedin.com", url)


class TestUniversityScraper(unittest.TestCase):
    """Tests for UniversityScraper."""

    def setUp(self):
        from collectors.university_scraper import UniversityScraper
        self.scraper = UniversityScraper()

    @patch("collectors.base_collector.BaseCollector._fetch_url")
    def test_scrape_department_page(self, mock_fetch):
        """Test scraping a department page for professor links."""
        mock_fetch.return_value = """
        <html><body>
            <div class="faculty">
                <div class="person">
                    <a href="/~prof1">Dr. Professor One</a>
                    <span class="title">Assistant Professor</span>
                </div>
                <div class="person">
                    <a href="/~prof2">Dr. Professor Two</a>
                    <span class="title">Associate Professor</span>
                </div>
            </div>
        </body></html>
        """
        results = self.scraper.scrape_department_page("https://cs.example.edu/people")
        self.assertIsInstance(results, list)

    @patch("collectors.base_collector.BaseCollector._fetch_url")
    def test_scrape_professor_page(self, mock_fetch):
        """Test scraping an individual professor page."""
        mock_fetch.return_value = """
        <html><body>
            <h1>Dr. Example Professor</h1>
            <p>Associate Professor of Computer Science</p>
            <p>Email: prof@university.edu</p>
            <p>Phone: 123-456-7890</p>
            <h2>Research Interests</h2>
            <p>Machine Learning, Natural Language Processing</p>
        </body></html>
        """
        data = self.scraper.scrape_professor_page("https://cs.example.edu/~prof")
        self.assertIsInstance(data, dict)


class TestBaseCollector(unittest.TestCase):
    """Tests for BaseCollector functionality."""

    def setUp(self):
        from collectors.base_collector import BaseCollector
        # Create concrete subclass for testing
        class TestCollector(BaseCollector):
            SOURCE_NAME = "test"
            def collect_professor_data(self, name, university="", department=""):
                return {}
        self.collector = TestCollector()

    def test_source_name(self):
        """Test collector has correct source name."""
        self.assertEqual(self.collector.SOURCE_NAME, "test")

    @patch("requests.get")
    def test_fetch_url_success(self, mock_get):
        """Test successful URL fetch."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "<html>content</html>"
        mock_response.raise_for_status = MagicMock()
        mock_get.return_value = mock_response

        result = self.collector._fetch_url("https://example.com")
        self.assertEqual(result, "<html>content</html>")

    @patch("requests.get")
    def test_fetch_url_failure(self, mock_get):
        """Test URL fetch failure returns None."""
        mock_get.side_effect = Exception("Connection error")
        result = self.collector._fetch_url("https://badurl.com")
        self.assertIsNone(result)

    @patch("requests.get")
    def test_fetch_json_success(self, mock_get):
        """Test successful JSON fetch."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"data": "test"}
        mock_response.raise_for_status = MagicMock()
        mock_get.return_value = mock_response

        result = self.collector._fetch_json("https://api.example.com/data")
        self.assertEqual(result, {"data": "test"})


if __name__ == "__main__":
    unittest.main()
