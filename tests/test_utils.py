"""
Unit tests for utility modules: rate_limiter, cache, helpers.
"""

import os
import sys
import time
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))


class TestRateLimiter(unittest.TestCase):
    """Tests for rate_limiter.RateLimiter and RateLimiterManager."""

    def setUp(self):
        from utils.rate_limiter import RateLimiter, RateLimiterManager
        self.RateLimiter = RateLimiter
        self.RateLimiterManager = RateLimiterManager
        # Reset singleton
        RateLimiterManager._instance = None

    def test_limiter_init(self):
        """Test RateLimiter initializes with correct delay range."""
        limiter = self.RateLimiter(min_delay=1.0, max_delay=2.0)
        self.assertEqual(limiter.min_delay, 1.0)
        self.assertEqual(limiter.max_delay, 2.0)

    def test_limiter_wait_returns_float(self):
        """Test wait() returns a float value."""
        limiter = self.RateLimiter(min_delay=0.01, max_delay=0.02)
        result = limiter.wait()
        self.assertIsInstance(result, float)

    def test_limiter_wait_enforces_delay(self):
        """Test that consecutive calls to wait() enforce delay."""
        limiter = self.RateLimiter(min_delay=0.1, max_delay=0.15)
        limiter.wait()
        start = time.time()
        limiter.wait()
        elapsed = time.time() - start
        self.assertGreaterEqual(elapsed, 0.05)

    def test_limiter_reset(self):
        """Test reset clears last request time."""
        limiter = self.RateLimiter(min_delay=0.01, max_delay=0.02)
        limiter.wait()
        limiter.reset()
        self.assertEqual(limiter._last_request_time, 0.0)

    def test_manager_singleton(self):
        """Test RateLimiterManager is a singleton."""
        mgr1 = self.RateLimiterManager()
        mgr2 = self.RateLimiterManager()
        self.assertIs(mgr1, mgr2)

    def test_manager_get_limiter_creates_new(self):
        """Test get_limiter creates a new limiter for unknown source."""
        mgr = self.RateLimiterManager()
        limiter = mgr.get_limiter("test_source", min_delay=0.5, max_delay=1.0)
        self.assertIsInstance(limiter, self.RateLimiter)
        self.assertEqual(limiter.min_delay, 0.5)

    def test_manager_get_limiter_reuses_existing(self):
        """Test get_limiter returns same limiter for same source."""
        mgr = self.RateLimiterManager()
        limiter1 = mgr.get_limiter("test_source", min_delay=0.5, max_delay=1.0)
        limiter2 = mgr.get_limiter("test_source")
        self.assertIs(limiter1, limiter2)


class TestCache(unittest.TestCase):
    """Tests for cache.Cache."""

    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp())
        from utils.cache import Cache
        self.cache = Cache(cache_dir=self.temp_dir, ttl_hours=1)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_set_and_get(self):
        """Test basic set and get."""
        self.cache.set("key1", {"name": "Alice"})
        result = self.cache.get("key1")
        self.assertEqual(result, {"name": "Alice"})

    def test_get_missing_key(self):
        """Test get returns None for missing key."""
        result = self.cache.get("nonexistent")
        self.assertIsNone(result)

    def test_get_expired(self):
        """Test get returns None for expired entries."""
        self.cache.ttl_seconds = 0  # Expire immediately
        self.cache.set("key2", "value2")
        time.sleep(0.1)
        result = self.cache.get("key2")
        self.assertIsNone(result)

    def test_delete(self):
        """Test deleting a cache entry."""
        self.cache.set("key3", "value3")
        self.assertTrue(self.cache.delete("key3"))
        self.assertIsNone(self.cache.get("key3"))

    def test_delete_nonexistent(self):
        """Test deleting a nonexistent key returns False."""
        self.assertFalse(self.cache.delete("nonexistent"))

    def test_clear(self):
        """Test clearing all cache entries."""
        self.cache.set("a", 1)
        self.cache.set("b", 2)
        count = self.cache.clear()
        self.assertEqual(count, 2)
        self.assertIsNone(self.cache.get("a"))
        self.assertIsNone(self.cache.get("b"))

    def test_set_complex_data(self):
        """Test caching complex nested data structures."""
        data = {
            "list": [1, 2, 3],
            "nested": {"a": True, "b": None},
            "string": "hello",
        }
        self.cache.set("complex", data)
        result = self.cache.get("complex")
        self.assertEqual(result, data)

    def test_cache_key_consistency(self):
        """Test same key always resolves to same path."""
        key = "https://example.com/api?q=test"
        path1 = self.cache._get_cache_path(key)
        path2 = self.cache._get_cache_path(key)
        self.assertEqual(path1, path2)


class TestHelpers(unittest.TestCase):
    """Tests for helpers module functions."""

    def setUp(self):
        from utils import helpers
        self.helpers = helpers

    def test_get_random_user_agent(self):
        """Test get_random_user_agent returns a string."""
        ua = self.helpers.get_random_user_agent()
        self.assertIsInstance(ua, str)
        self.assertIn("Mozilla", ua)

    def test_get_request_headers(self):
        """Test get_request_headers returns proper headers."""
        headers = self.helpers.get_request_headers()
        self.assertIn("User-Agent", headers)
        self.assertIn("Accept", headers)

    def test_get_request_headers_with_extra(self):
        """Test extra headers are merged in."""
        headers = self.helpers.get_request_headers({"X-Custom": "value"})
        self.assertEqual(headers["X-Custom"], "value")
        self.assertIn("User-Agent", headers)

    def test_clean_text(self):
        """Test clean_text normalizes whitespace."""
        self.assertEqual(self.helpers.clean_text("  hello   world  "), "hello world")
        self.assertEqual(self.helpers.clean_text(""), "")
        self.assertEqual(self.helpers.clean_text("  \n\t  "), "")

    def test_extract_email(self):
        """Test email extraction from text."""
        text = "Contact me at prof@mit.edu for more info."
        self.assertEqual(self.helpers.extract_email(text), "prof@mit.edu")

    def test_extract_email_none(self):
        """Test extract_email returns None when no email found."""
        self.assertIsNone(self.helpers.extract_email("no email here"))
        self.assertIsNone(self.helpers.extract_email(""))

    def test_extract_emails(self):
        """Test extracting multiple emails."""
        text = "Email a@b.com or c@d.org for details"
        result = self.helpers.extract_emails(text)
        self.assertEqual(len(result), 2)
        self.assertIn("a@b.com", result)
        self.assertIn("c@d.org", result)

    def test_extract_urls(self):
        """Test URL extraction from text."""
        text = "Visit https://example.com and http://test.org/page"
        result = self.helpers.extract_urls(text)
        self.assertEqual(len(result), 2)

    def test_extract_urls_empty(self):
        """Test extract_urls with no URLs."""
        self.assertEqual(self.helpers.extract_urls("no urls"), [])
        self.assertEqual(self.helpers.extract_urls(""), [])

    def test_normalize_university_name(self):
        """Test university name normalization."""
        result = self.helpers.normalize_university_name("  MIT  ")
        self.assertIsInstance(result, str)
        self.assertNotEqual(result, "")

    def test_normalize_professor_name(self):
        """Test professor name normalization."""
        result = self.helpers.normalize_professor_name("  Dr.  John   Smith  ")
        self.assertIsInstance(result, str)
        self.assertNotEqual(result, "")

    def test_setup_logging(self):
        """Test logging setup doesn't raise."""
        logger = self.helpers.setup_logging("test_logger")
        self.assertIsNotNone(logger)


if __name__ == "__main__":
    unittest.main()
