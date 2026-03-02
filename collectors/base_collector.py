"""
Base collector class with built-in rate limiting, caching, and error handling.
All data collectors should inherit from this class.
"""

import logging
from typing import Optional, Any

import requests
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

import config
from utils.rate_limiter import RateLimiterManager
from utils.cache import Cache
from utils.helpers import get_request_headers

logger = logging.getLogger(__name__)


class BaseCollector:
    """
    Base class for all data collectors.
    Provides rate limiting, caching, HTTP session management, and error handling.
    """

    # Subclasses should override this
    SOURCE_NAME = "base"

    def __init__(self):
        """Initialize the base collector with rate limiter and cache."""
        # Set up rate limiter
        rate_config = config.RATE_LIMITS.get(
            self.SOURCE_NAME,
            {
                "min_delay": config.RATE_LIMIT_MIN_DELAY,
                "max_delay": config.RATE_LIMIT_MAX_DELAY,
            },
        )
        manager = RateLimiterManager()
        self.rate_limiter = manager.get_limiter(
            self.SOURCE_NAME,
            min_delay=rate_config["min_delay"],
            max_delay=rate_config["max_delay"],
        )

        # Set up cache
        self.cache = Cache(ttl_hours=config.CACHE_TTL_HOURS)

        # Set up HTTP session
        self.session = requests.Session()

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type((requests.ConnectionError, requests.Timeout)),
        reraise=True,
    )
    def _fetch_url(
        self,
        url: str,
        use_cache: bool = True,
        timeout: int = 30,
        extra_headers: Optional[dict] = None,
    ) -> Optional[str]:
        """
        Fetch a URL with rate limiting, caching, and retry logic.

        Args:
            url: The URL to fetch.
            use_cache: Whether to use cache for this request.
            timeout: Request timeout in seconds.
            extra_headers: Additional HTTP headers.

        Returns:
            The response text, or None if the request failed.
        """
        # Check cache first
        if use_cache:
            cached = self.cache.get(f"url:{url}")
            if cached is not None:
                logger.debug(f"[{self.SOURCE_NAME}] Cache hit: {url[:80]}")
                return cached

        # Rate limit
        self.rate_limiter.wait()

        # Make request
        headers = get_request_headers(extra_headers)
        try:
            response = self.session.get(url, headers=headers, timeout=timeout)
            response.raise_for_status()
            content = response.text

            # Cache the result
            if use_cache and content:
                self.cache.set(f"url:{url}", content)

            logger.info(f"[{self.SOURCE_NAME}] Fetched: {url[:80]}")
            return content

        except requests.HTTPError as e:
            status_code = e.response.status_code if e.response else "N/A"
            if status_code == 429:
                logger.warning(
                    f"[{self.SOURCE_NAME}] Rate limited (429) for: {url[:80]}"
                )
            elif status_code == 403:
                logger.warning(
                    f"[{self.SOURCE_NAME}] Access forbidden (403) for: {url[:80]}"
                )
            else:
                logger.error(
                    f"[{self.SOURCE_NAME}] HTTP {status_code} for: {url[:80]}"
                )
            return None

        except requests.RequestException as e:
            logger.error(f"[{self.SOURCE_NAME}] Request failed for {url[:80]}: {e}")
            raise

    def _fetch_json(
        self,
        url: str,
        use_cache: bool = True,
        timeout: int = 30,
        params: Optional[dict] = None,
        extra_headers: Optional[dict] = None,
    ) -> Optional[dict]:
        """
        Fetch a JSON API endpoint with rate limiting and caching.

        Args:
            url: The API endpoint URL.
            use_cache: Whether to use cache.
            timeout: Request timeout.
            params: Query parameters.
            extra_headers: Additional HTTP headers.

        Returns:
            Parsed JSON response, or None if failed.
        """
        # Build cache key including params
        cache_key = f"json:{url}:{params}" if params else f"json:{url}"

        if use_cache:
            cached = self.cache.get(cache_key)
            if cached is not None:
                logger.debug(f"[{self.SOURCE_NAME}] Cache hit: {url[:80]}")
                return cached

        # Rate limit
        self.rate_limiter.wait()

        headers = get_request_headers(extra_headers)
        headers["Accept"] = "application/json"

        try:
            response = self.session.get(
                url, headers=headers, params=params, timeout=timeout
            )
            response.raise_for_status()
            data = response.json()

            if use_cache and data:
                self.cache.set(cache_key, data)

            logger.info(f"[{self.SOURCE_NAME}] Fetched JSON: {url[:80]}")
            return data

        except requests.HTTPError as e:
            status_code = e.response.status_code if e.response else "N/A"
            logger.error(f"[{self.SOURCE_NAME}] HTTP {status_code} for: {url[:80]}")
            return None

        except (requests.RequestException, ValueError) as e:
            logger.error(
                f"[{self.SOURCE_NAME}] JSON fetch failed for {url[:80]}: {e}"
            )
            return None

    def _empty_professor_record(self) -> dict[str, str]:
        """
        Return an empty professor record with all fields set to 'N/A'.

        Returns:
            A dictionary with all professor fields initialized to 'N/A'.
        """
        record = {field: "N/A" for field in config.PROFESSOR_FIELDS}
        record["status"] = "Pending"
        record["data_confidence"] = "Unverified"
        return record
