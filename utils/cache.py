"""
Simple file-based cache utility for storing fetched data.
Avoids redundant network requests for the same resource.
"""

import json
import time
import hashlib
import logging
from pathlib import Path
from typing import Optional, Any

import config

logger = logging.getLogger(__name__)


class Cache:
    """
    File-based cache with TTL (time-to-live) support.
    Cached data is stored as JSON files in the cache directory.
    """

    def __init__(self, cache_dir: Optional[Path] = None, ttl_hours: int = 24):
        """
        Initialize the cache.

        Args:
            cache_dir: Directory to store cache files. Defaults to config.CACHE_DIR.
            ttl_hours: Time-to-live for cache entries in hours.
        """
        self.cache_dir = cache_dir or config.CACHE_DIR
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.ttl_seconds = ttl_hours * 3600

    def _get_cache_key(self, key: str) -> str:
        """Generate a safe filename from the cache key."""
        return hashlib.md5(key.encode()).hexdigest()

    def _get_cache_path(self, key: str) -> Path:
        """Get the file path for a cache entry."""
        return self.cache_dir / f"{self._get_cache_key(key)}.json"

    def get(self, key: str) -> Optional[Any]:
        """
        Retrieve a cached value if it exists and hasn't expired.

        Args:
            key: The cache key (e.g., a URL or query string).

        Returns:
            The cached data, or None if not found or expired.
        """
        cache_path = self._get_cache_path(key)

        if not cache_path.exists():
            return None

        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                entry = json.load(f)

            # Check TTL
            if time.time() - entry.get("timestamp", 0) > self.ttl_seconds:
                logger.debug(f"Cache expired for key: {key[:80]}...")
                cache_path.unlink(missing_ok=True)
                return None

            logger.debug(f"Cache hit for key: {key[:80]}...")
            return entry.get("data")

        except (json.JSONDecodeError, KeyError) as e:
            logger.warning(f"Cache read error for key {key[:80]}...: {e}")
            cache_path.unlink(missing_ok=True)
            return None

    def set(self, key: str, data: Any) -> None:
        """
        Store data in the cache.

        Args:
            key: The cache key.
            data: The data to cache (must be JSON-serializable).
        """
        cache_path = self._get_cache_path(key)
        entry = {
            "key": key,
            "timestamp": time.time(),
            "data": data,
        }

        try:
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(entry, f, ensure_ascii=False, indent=2)
            logger.debug(f"Cache set for key: {key[:80]}...")
        except (TypeError, OSError) as e:
            logger.warning(f"Cache write error for key {key[:80]}...: {e}")

    def delete(self, key: str) -> bool:
        """
        Delete a cache entry.

        Args:
            key: The cache key to delete.

        Returns:
            True if the entry was deleted, False if it didn't exist.
        """
        cache_path = self._get_cache_path(key)
        if cache_path.exists():
            cache_path.unlink()
            return True
        return False

    def clear(self) -> int:
        """
        Clear all cache entries.

        Returns:
            Number of entries cleared.
        """
        count = 0
        for cache_file in self.cache_dir.glob("*.json"):
            cache_file.unlink()
            count += 1
        logger.info(f"Cleared {count} cache entries")
        return count

    def cleanup_expired(self) -> int:
        """
        Remove all expired cache entries.

        Returns:
            Number of expired entries removed.
        """
        count = 0
        for cache_file in self.cache_dir.glob("*.json"):
            try:
                with open(cache_file, "r", encoding="utf-8") as f:
                    entry = json.load(f)
                if time.time() - entry.get("timestamp", 0) > self.ttl_seconds:
                    cache_file.unlink()
                    count += 1
            except (json.JSONDecodeError, KeyError, OSError):
                cache_file.unlink()
                count += 1

        if count > 0:
            logger.info(f"Cleaned up {count} expired cache entries")
        return count
