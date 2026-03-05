"""
University adapter registry.

Provides a pluggable architecture for university-specific page parsing.
Each adapter knows how to scrape listing pages and individual professor
pages for a particular university's website structure.

Usage:
    from collectors.university_adapters import get_adapter
    adapter = get_adapter(url)
    professors = adapter.scrape_listing_page(url)
    prof_data = adapter.scrape_professor_page(url)
"""

import logging
from typing import Optional
from urllib.parse import urlparse

from collectors.university_adapters.base_adapter import BaseUniversityAdapter

logger = logging.getLogger(__name__)

# Global registry of adapter classes (most-specific first).
_ADAPTER_REGISTRY: list[type[BaseUniversityAdapter]] = []


def register(adapter_cls: type[BaseUniversityAdapter]):
    """
    Class decorator that registers an adapter in the global registry.

    Usage:
        @register
        class HkuAdapter(BaseUniversityAdapter):
            DOMAIN_PATTERNS = [".hku.hk"]
            ...
    """
    _ADAPTER_REGISTRY.append(adapter_cls)
    logger.debug(f"Registered university adapter: {adapter_cls.__name__}")
    return adapter_cls


def get_adapter(url: str) -> BaseUniversityAdapter:
    """
    Return the best matching adapter for *url*.

    Iterates through the registry and returns the first adapter whose
    ``can_handle(url)`` returns True.  Falls back to
    :class:`GenericAdapter` (which wraps the existing
    :class:`UniversityScraper`) when no specialized adapter matches.
    """
    for cls in _ADAPTER_REGISTRY:
        adapter = cls()
        if adapter.can_handle(url):
            logger.info(
                f"Using {cls.__name__} adapter for {urlparse(url).hostname}"
            )
            return adapter

    # Lazy import to avoid circular dependency at module load time.
    from collectors.university_adapters.generic_adapter import GenericAdapter
    logger.info(f"No specialized adapter found; using GenericAdapter for {url[:80]}")
    return GenericAdapter()


def get_adapter_for_domain(domain: str) -> Optional[BaseUniversityAdapter]:
    """
    Convenience helper — build a dummy URL from *domain* and look up the
    adapter.  Returns ``None`` when only the generic adapter matches.
    """
    dummy = f"https://{domain}/"
    for cls in _ADAPTER_REGISTRY:
        adapter = cls()
        if adapter.can_handle(dummy):
            return adapter
    return None


# ------------------------------------------------------------------
# Auto-import concrete adapters so their @register decorators execute.
# Add new adapter modules here when they are created.
# ------------------------------------------------------------------
from collectors.university_adapters import generic_adapter  # noqa: F401, E402
from collectors.university_adapters import hku_adapter       # noqa: F401, E402
