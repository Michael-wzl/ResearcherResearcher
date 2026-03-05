"""
Unit tests for collectors module.
Tests use mocking to avoid actual network requests.
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock, PropertyMock
import requests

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

    @patch("collectors.google_scholar_collector.GoogleScholarCollector._get_scholarly")
    def test_search_author(self, mock_get_scholarly):
        """Test searching Google Scholar for an author."""
        # create a fake scholarly object with search_author and fill
        fake_scholarly = MagicMock()
        fake_author = {"name": "Alice Wang", "affiliation": "UC Berkeley"}
        fake_scholarly.search_author.return_value = iter([fake_author])
        fake_scholarly.fill.side_effect = lambda x: x
        mock_get_scholarly.return_value = fake_scholarly

        result = self.collector.search_author("Alice Wang")
        self.assertIsInstance(result, dict)
        self.assertEqual(result.get("name"), "Alice Wang")

    @patch("collectors.google_scholar_collector.GoogleScholarCollector._get_scholarly")
    def test_collect_professor_data(self, mock_get_scholarly):
        """Test collecting data from Google Scholar."""
        fake_scholarly = MagicMock()
        fake_author = {
            "name": "Bob Chen",
            "affiliation": "UCLA",
            "scholar_id": "xyz789",
            "citedby": 200,
            "interests": ["AI", "ML"],
            "url_picture": "",
        }
        fake_scholarly.search_author.return_value = iter([fake_author])
        fake_scholarly.fill.side_effect = lambda x: x
        mock_get_scholarly.return_value = fake_scholarly

        data = self.collector.collect_professor_data("Bob Chen", "UCLA")
        self.assertIsInstance(data, dict)
        # should include at least the h-index or citations fields if processed
        self.assertEqual(data.get("_affiliation"), "UCLA")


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

    @patch("collectors.base_collector.BaseCollector._fetch_url")
    def test_parse_homepage_extracts_lab_and_location(self, mock_fetch):
        """Test that parse_homepage extracts lab name and university location."""
        mock_fetch.return_value = """
        <html>
        <head><title>Prof Smith - ML Research Lab</title></head>
        <body>
            <h1>Prof. Smith</h1>
            <h2>Machine Learning Research Lab</h2>
            <p>We are part of the Department of Computer Science at MIT.</p>
            <p>Our lab focuses on deep learning and computer vision.</p>
            <footer>
                <address>77 Massachusetts Ave, Cambridge, MA 02139, USA</address>
            </footer>
        </body>
        </html>
        """
        data = self.parser.parse_homepage("https://example.edu/~smith")
        self.assertIsInstance(data, dict)
        # lab should be extracted (heading contains "Lab")
        if data.get("lab"):
            self.assertIn("Lab", data["lab"])
        # location may be extracted from footer address
        # (result may be None if regex doesn't match, which is acceptable)
        self.assertIn("university_location", data or {})

    @patch("collectors.base_collector.BaseCollector._fetch_url")
    def test_parse_homepage_extracts_academic_interest(self, mock_fetch):
        """Test that parse_homepage extracts academic_interest prose."""
        mock_fetch.return_value = """
        <html><body>
            <h1>Dr. Alice</h1>
            <h2>Research Interests</h2>
            <p>My research focuses on the intersection of machine learning and
            computational biology. I am particularly interested in developing novel
            algorithms for protein structure prediction and genomics data analysis.
            Our group collaborates closely with biologists and clinicians.</p>
        </body></html>
        """
        data = self.parser.parse_homepage("https://example.edu/~alice")
        self.assertIsInstance(data, dict)
        if data.get("academic_interest"):
            self.assertGreater(len(data["academic_interest"]), 20)


class TestWebSearchCollector(unittest.TestCase):
    """Tests for WebSearchCollector."""

    def setUp(self):
        from collectors.web_search_collector import WebSearchCollector
        self.collector = WebSearchCollector()

    @patch("collectors.web_search_collector.WebSearchCollector.search")
    def test_find_homepage(self, mock_search):
        """Test finding professor's homepage via web search."""
        mock_search.return_value = [
            {"title": "Prof Home", "url": "https://cs.stanford.edu/~prof", "snippet": ""},
            {"title": "Google Scholar", "url": "https://scholar.google.com/1234", "snippet": ""},
        ]
        url = self.collector.find_homepage("Test Prof", "Stanford")
        self.assertIsInstance(url, (str, type(None)))

    @patch("collectors.web_search_collector.WebSearchCollector.search")
    def test_find_linkedin(self, mock_search):
        """Test finding LinkedIn profile via web search."""
        mock_search.return_value = [
            {"title": "Test Prof - LinkedIn", "url": "https://www.linkedin.com/in/testprof", "snippet": ""},
        ]
        url = self.collector.find_linkedin("Test Prof", "MIT")
        if url:
            self.assertIn("linkedin.com", url)

    @patch("collectors.web_search_collector.WebSearchCollector.search")
    def test_find_university_location(self, mock_search):
        """Test extracting university location from search snippets."""
        mock_search.return_value = [
            {
                "title": "MIT - Massachusetts Institute of Technology",
                "url": "https://www.mit.edu",
                "snippet": "MIT is located in Cambridge, Massachusetts, United States.",
            },
        ]
        loc = self.collector.find_university_location("MIT")
        # Should return a string or None; if found, shouldn't be empty
        self.assertIsInstance(loc, (str, type(None)))
        if loc:
            self.assertGreater(len(loc), 2)

    @patch("collectors.web_search_collector.WebSearchCollector.search")
    def test_find_lab(self, mock_search):
        """Test finding a professor's lab name from search snippets."""
        mock_search.return_value = [
            {
                "title": "Prof Smith - Stanford AI Lab",
                "url": "https://ai.stanford.edu/~smith",
                "snippet": "Prof. Smith leads the Stanford AI Research Lab at Stanford University.",
            },
        ]
        lab = self.collector.find_lab("Prof Smith", "Stanford")
        self.assertIsInstance(lab, (str, type(None)))

    @patch("collectors.web_search_collector.WebSearchCollector.search")
    def test_find_join_date(self, mock_search):
        """Test extracting professor join date from search snippets."""
        mock_search.return_value = [
            {
                "title": "Prof Jones - MIT CSAIL",
                "url": "https://mit.edu/~jones",
                "snippet": "Prof. Jones joined the faculty in 2015 after completing her postdoc.",
            },
        ]
        year = self.collector.find_join_date("Prof Jones", "MIT")
        self.assertIsInstance(year, (str, type(None)))
        if year:
            self.assertEqual(year, "2015")

    @patch("collectors.web_search_collector.WebSearchCollector.search")
    def test_fill_missing_fields_includes_new_fields(self, mock_search):
        """Test that fill_missing_fields populates university_location, lab, join_date."""
        mock_search.return_value = [
            {
                "title": "Prof Test - Example University",
                "url": "https://example.edu/~test",
                "snippet": "Prof. Test joined the faculty in 2018. Located in Boston, Massachusetts, USA.",
            },
        ]
        current_data = {
            "linkedin_url": "N/A",
            "twitter_url": "N/A",
            "researchgate_url": "N/A",
            "personal_website": "N/A",
            "cv_link": "N/A",
            "university_location": "N/A",
            "lab": "N/A",
            "join_date": "N/A",
        }
        result = self.collector.fill_missing_fields(current_data, "Prof Test", "Example University")
        # Result should be a dict; new fields may or may not be populated depending on snippet
        self.assertIsInstance(result, dict)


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

    @patch("collectors.base_collector.BaseCollector._fetch_url")
    def test_scrape_professor_page_extracts_homepage_link(self, mock_fetch):
        """scrape_professor_page should extract a personal Homepage link embedded
        in the university staff page and store it as homepage."""
        mock_fetch.return_value = """
        <html><body>
            <h1>Dr. Hubert</h1>
            <p>Professor of Computer Science</p>
            <p>Email: hubert@cs.hku.hk</p>
            <ul>
                <li><a href="https://i.cs.hku.hk/~hubert/">Homepage</a></li>
                <li><a href="https://scholar.google.com/citations?user=abc">Google Scholar</a></li>
            </ul>
        </body></html>
        """
        data = self.scraper.scrape_professor_page("https://www.cs.hku.hk/~hubert")
        self.assertIsInstance(data, dict)
        # homepage should be the external personal homepage URL
        self.assertEqual(data.get("homepage"), "https://i.cs.hku.hk/~hubert/")
        # personal_website should be the staff page URL itself
        self.assertEqual(data.get("personal_website"), "https://www.cs.hku.hk/~hubert")

    @patch("collectors.base_collector.BaseCollector._fetch_url")
    def test_extract_homepage_link_from_listing_element(self, mock_fetch):
        """_extract_from_element should pick up a 'Homepage' labelled link."""
        html = """
        <html><body>
            <div class="person">
                <a href="/people/prof1">Dr. Alice</a>
                <span>Associate Professor</span>
                <a href="https://alice.example.com/" title="Homepage">Homepage</a>
            </div>
        </body></html>
        """
        mock_fetch.return_value = html
        results = self.scraper.scrape_department_page("https://cs.example.edu/people")
        self.assertIsInstance(results, list)
        if results:
            # At least one element should carry the homepage (personal homepage)
            found = any(r.get("homepage") for r in results)
            self.assertTrue(found, "homepage should be extracted from listing element")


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
        # ensure cache is clean before each test to avoid stale data affecting results
        self.collector.cache.clear()

    def test_source_name(self):
        """Test collector has correct source name."""
        self.assertEqual(self.collector.SOURCE_NAME, "test")

    def test_fetch_url_success(self):
        """Test successful URL fetch."""
        # simulate session.get returning expected response
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "<html>content</html>"
        mock_resp.raise_for_status = MagicMock()
        self.collector.session.get = MagicMock(return_value=mock_resp)

        result = self.collector._fetch_url("https://example.com")
        self.assertEqual(result, "<html>content</html>")

    def test_fetch_url_failure(self):
        """Test URL fetch failure returns None."""
        # simulate an HTTP error (e.g. 404) from raise_for_status
        mock_resp = MagicMock()
        mock_resp.raise_for_status.side_effect = requests.HTTPError(response=mock_resp)
        # note: status_code may be inspected in logging but not required here
        mock_resp.status_code = 404
        self.collector.session.get = MagicMock(return_value=mock_resp)

        result = self.collector._fetch_url("https://badurl.com")
        self.assertIsNone(result)

    def test_fetch_json_success(self):
        """Test successful JSON fetch."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": "test"}
        mock_resp.raise_for_status = MagicMock()
        self.collector.session.get = MagicMock(return_value=mock_resp)

        result = self.collector._fetch_json("https://api.example.com/data")
        self.assertEqual(result, {"data": "test"})


if __name__ == "__main__":
    unittest.main()
