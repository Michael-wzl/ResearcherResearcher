"""
Rate limiter utility for controlling request frequency to avoid being blocked.
Supports per-source rate limiting with configurable delays and jitter.
"""

import time
import random
import threading
import logging
from typing import Optional

logger = logging.getLogger(__name__)


class RateLimiter:
    """
    Thread-safe rate limiter with configurable delay range and jitter.
    Each source (e.g., google_scholar, semantic_scholar) can have its own limiter.
    """

    def __init__(self, min_delay: float = 3.0, max_delay: float = 8.0):
        """
        Initialize rate limiter.

        Args:
            min_delay: Minimum delay between requests in seconds.
            max_delay: Maximum delay between requests in seconds.
        """
        self.min_delay = min_delay
        self.max_delay = max_delay
        self._last_request_time: float = 0.0
        self._lock = threading.Lock()

    def wait(self) -> float:
        """
        Wait for the appropriate amount of time before making the next request.

        Returns:
            The actual delay in seconds.
        """
        with self._lock:
            now = time.time()
            elapsed = now - self._last_request_time
            delay = random.uniform(self.min_delay, self.max_delay)

            if elapsed < delay:
                sleep_time = delay - elapsed
                logger.debug(f"Rate limiter: sleeping for {sleep_time:.2f}s")
                time.sleep(sleep_time)
            else:
                sleep_time = 0.0

            self._last_request_time = time.time()
            return sleep_time

    def reset(self):
        """Reset the last request time."""
        with self._lock:
            self._last_request_time = 0.0


class RateLimiterManager:
    """
    Manages multiple rate limiters for different data sources.
    """

    _instance: Optional["RateLimiterManager"] = None
    _lock = threading.Lock()
    _limiters: dict[str, RateLimiter]

    def __new__(cls):
        """Singleton pattern to ensure one global manager."""
        with cls._lock:
            if cls._instance is None:
                instance = super().__new__(cls)
                instance._limiters = {}
                cls._instance = instance
            return cls._instance

    def get_limiter(
        self, source: str, min_delay: float = 3.0, max_delay: float = 8.0
    ) -> RateLimiter:
        """
        Get or create a rate limiter for a specific source.

        Args:
            source: The name of the data source (e.g., "google_scholar").
            min_delay: Minimum delay between requests.
            max_delay: Maximum delay between requests.

        Returns:
            A RateLimiter instance for the specified source.
        """
        if source not in self._limiters:
            self._limiters[source] = RateLimiter(min_delay, max_delay)
            logger.info(
                f"Created rate limiter for '{source}': "
                f"delay={min_delay:.1f}-{max_delay:.1f}s"
            )
        return self._limiters[source]

    def reset_all(self):
        """Reset all rate limiters."""
        for limiter in self._limiters.values():
            limiter.reset()
