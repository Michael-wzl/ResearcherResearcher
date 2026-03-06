"""
Google Scholar data collector using the scholarly library.
Provides citation data, h-index, and publication information.
Note: Google Scholar may rate-limit or block requests; use with caution.
"""

import logging
import os
import re
from typing import Optional

from collectors.base_collector import BaseCollector

logger = logging.getLogger(__name__)

# Maximum time (seconds) scholarly is allowed to spend on a single HTTP
# request.  The default scholarly timeout starts at 5 s and doubles on each
# retry — after 7 retries that is 5+10+20+40+80+160+320 ≈ 640 s.  We cap
# it at 10 s so a single attempt never blocks for long.
_SCHOLARLY_TIMEOUT = 10

# Maximum number of *internal* retries scholarly performs when it gets a
# timeout or transient error.  With 2 retries the worst-case is
# 10 + 10 + 10 = 30 s instead of the default ~640 s.
_SCHOLARLY_MAX_RETRIES = 2


def _detect_proxy() -> Optional[str]:
    """Return an HTTP(S)-scheme proxy URL from environment variables.

    scholarly's ``SingleProxy`` internally validates the proxy with the
    ``requests`` library which does **not** support SOCKS5.  It also
    forcibly prepends ``http://`` to any URL that doesn't start with
    "http", corrupting ``socks5h://`` addresses.

    Therefore we prefer ``HTTPS_PROXY`` / ``HTTP_PROXY`` (which are
    ``http://…`` URLs) and only fall back to ``ALL_PROXY`` when the
    http-scheme variants are absent.  If ``ALL_PROXY`` is a SOCKS5 URL
    we skip it — scholarly cannot use it via ``SingleProxy`` anyway; in
    that case httpx may still pick it up from the env var automatically
    (provided ``socksio`` is installed).

    Returns *None* if no usable proxy is configured.
    """
    # Prefer http-scheme proxies (compatible with both requests & httpx)
    for key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
        val = os.environ.get(key, "").strip()
        if val and val.lower().startswith("http"):
            return val

    # ALL_PROXY: only use if it's an http-scheme URL
    for key in ("ALL_PROXY", "all_proxy"):
        val = os.environ.get(key, "").strip()
        if val and val.lower().startswith("http"):
            return val

    return None


class GoogleScholarCollector(BaseCollector):
    """
    Collects academic data from Google Scholar using the scholarly library.
    Falls back gracefully if blocked or rate-limited.
    """

    SOURCE_NAME = "google_scholar"

    def __init__(self):
        """Initialize Google Scholar collector."""
        super().__init__()
        self._scholarly = None
        # Flag set when we detect that /citations?view_op=search_authors
        # is redirecting to Google Login (302 → accounts.google.com).
        # Once set, subsequent calls skip search_author() entirely and
        # go straight to the pub-search fallback.
        self._author_search_blocked = False

    def _get_scholarly(self):
        """Lazy-load the scholarly library and configure proxy / timeouts.

        Instead of relying on httpx reading proxy env vars at session
        creation time (which is fragile — the vars may have been cleared by
        another module, e.g. LLMClient), we:

        1. Detect the system proxy ourselves (once, at load time).
        2. If a proxy exists, create a ``ProxyGenerator`` with that proxy
           and call ``scholarly.use_proxy()``.
        3. Set a short timeout and low retry count so that connection
           failures are reported quickly instead of blocking for minutes.
        """
        if self._scholarly is None:
            try:
                from scholarly import scholarly as scholarly_obj
                self._scholarly = scholarly_obj
            except ImportError:
                logger.error(
                    "scholarly library not installed. "
                    "Run: pip install scholarly"
                )
                raise

            # --- Configure timeout & retries BEFORE any request -----------
            self._scholarly.set_timeout(_SCHOLARLY_TIMEOUT)
            self._scholarly.set_retries(_SCHOLARLY_MAX_RETRIES)

            # --- Configure proxy if available -----------------------------
            proxy_url = _detect_proxy()
            if proxy_url:
                try:
                    import httpx as _httpx

                    # scholarly's ProxyGenerator._new_session() passes the
                    # deprecated ``proxies`` kwarg to httpx.Client, which
                    # breaks on httpx ≥ 0.28 (now expects ``proxy``).
                    # We bypass scholarly's proxy setup entirely and patch
                    # the httpx sessions directly.
                    nav = self._scholarly._Scholarly__nav

                    def _make_session() -> _httpx.Client:
                        """Create an httpx.Client using our proxy."""
                        try:
                            from fake_useragent import UserAgent
                            ua = UserAgent().random
                        except Exception:
                            ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                        return _httpx.Client(
                            proxy=proxy_url,
                            follow_redirects=True,
                            headers={
                                "accept-language": "en-US,en",
                                "accept": "text/html,application/xhtml+xml,application/xml",
                                "User-Agent": ua,
                            },
                            timeout=_SCHOLARLY_TIMEOUT,
                        )

                    # Inject sessions into both "premium" (pm1) and
                    # "secondary" (pm2) proxy generators.
                    for pm in (nav.pm1, nav.pm2):
                        pm._proxy_works = True
                        pm._proxies = {
                            "http://": proxy_url,
                            "https://": proxy_url,
                        }
                        pm._session = _make_session()

                    nav._session1 = nav.pm1._session
                    nav._session2 = nav.pm2._session

                    # Monkey-patch _new_session on both ProxyGenerators so
                    # that when scholarly internally creates a new session
                    # (e.g. after a retry), it uses our proxy-aware factory
                    # instead of the broken ``proxies=`` kwarg path.
                    def _patched_new_session(self_pg, **kwargs):
                        if self_pg._session:
                            try:
                                self_pg._session.close()
                            except Exception:
                                pass
                        self_pg.got_403 = False
                        self_pg._session = _make_session()
                        return self_pg._session

                    import types
                    for pm in (nav.pm1, nav.pm2):
                        pm._new_session = types.MethodType(_patched_new_session, pm)

                    logger.info(
                        "scholarly: configured proxy %s (direct session injection), "
                        "timeout=%ss, retries=%s",
                        proxy_url, _SCHOLARLY_TIMEOUT, _SCHOLARLY_MAX_RETRIES,
                    )
                except Exception as exc:
                    logger.warning(
                        "scholarly: failed to configure proxy (%s); "
                        "falling back to env-var based proxy. "
                        "Error: %s", proxy_url, exc,
                    )
            else:
                logger.info(
                    "scholarly: no proxy detected in env vars, "
                    "timeout=%ss, retries=%s",
                    _SCHOLARLY_TIMEOUT, _SCHOLARLY_MAX_RETRIES,
                )

        return self._scholarly

    def search_author(
        self, name: str, affiliation: str = ""
    ) -> Optional[dict]:
        """
        Search for an author on Google Scholar.

        Args:
            name: The author's name.
            affiliation: Optional affiliation for disambiguation.

        Returns:
            Author data dict from scholarly, or None if not found.
        """
        scholarly = self._get_scholarly()

        # Rate limit before search
        self.rate_limiter.wait()

        # Check cache
        cache_key = f"gs_author:{name}:{affiliation}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached

        import time
        import random

        query = f"{name} {affiliation}".strip() if affiliation else name

        # -------------------------------------------------------
        # Primary path: scholarly.search_author (citations API)
        # -------------------------------------------------------
        # If we already know the author-search endpoint is blocked
        # (302 → Google Login), skip directly to the fallback.
        author = None
        if not self._author_search_blocked:
            author = self._try_search_author(scholarly, name, query)

        # -------------------------------------------------------
        # Fallback path: search via /scholar?q= to find scholar_id,
        # then use scholarly.search_author_id() + fill().
        # This works because Google blocks /citations?view_op=search_authors
        # but still allows /scholar?q= and /citations?user=XXX.
        # -------------------------------------------------------
        if author is None:
            author = self._fallback_search_via_pubs(scholarly, name, affiliation)

        if author is None:
            logger.info(f"No Google Scholar results for: {query}")
            return None

        # Convert to a serializable dict
        author_data = self._author_to_dict(author)

        # Cache the result
        self.cache.set(cache_key, author_data)

        logger.info(
            f"Found author on Google Scholar: {author_data.get('name')}"
        )
        return author_data

    def _try_search_author(self, scholarly, name: str, query: str):
        """Try the standard scholarly.search_author() path.

        Returns a filled author object, or None on failure.
        Sets ``self._author_search_blocked = True`` when the result
        indicates a Google Login redirect (0 results after 302).
        """
        import time
        import random

        max_rate_limit_retries = 1
        backoff_base = 3.0

        def _is_rate_limit(exc: Exception) -> bool:
            msg = str(exc).lower()
            return "429" in msg or "too many requests" in msg

        def _is_connection_error(exc: Exception) -> bool:
            msg = str(exc).lower()
            return any(kw in msg for kw in (
                "ssl", "handshake", "eof", "timed out", "timeout",
                "connecttimeout", "connecterror", "cannot send",
                "client has been closed",
                "cannot fetch",
                "max retries exceeded",
            ))

        rate_limit_attempts = 0

        for attempt in range(1, 2 + max_rate_limit_retries):
            try:
                search_query = scholarly.search_author(query)
                author = next(search_query, None)

                if author is None:
                    # scholarly returned 0 results. This happens when
                    # /citations?view_op=search_authors is redirected to
                    # Google Login (302 → accounts.google.com).  scholarly
                    # follows the redirect, parses the login page, finds no
                    # author cards, and returns an empty iterator.
                    # Mark as blocked so future calls skip this path.
                    self._author_search_blocked = True
                    logger.info(
                        "Google Scholar author search returned 0 results for '%s'; "
                        "likely blocked (302→Login). Will use fallback.",
                        name,
                    )
                    return None

                # Respect rate limiter before fill
                self.rate_limiter.wait()
                author = scholarly.fill(author)
                return author

            except StopIteration:
                return None
            except Exception as e:
                if _is_connection_error(e) and not _is_rate_limit(e):
                    logger.warning(
                        "Google Scholar connection error for '%s' (not retrying): %s",
                        name, e,
                    )
                    return None

                rate_limit_attempts += 1
                if rate_limit_attempts > max_rate_limit_retries:
                    logger.error(
                        "Google Scholar search failed for '%s' after %d attempt(s): %s",
                        name, attempt, e,
                    )
                    return None

                sleep_time = backoff_base ** rate_limit_attempts + random.uniform(0, 2.0)
                logger.warning(
                    "Google Scholar rate-limited for '%s' (attempt %d); "
                    "retrying in %.1fs...",
                    name, attempt, sleep_time,
                )
                time.sleep(sleep_time)

        return None

    def _fallback_search_via_pubs(
        self, scholarly_obj, name: str, affiliation: str = ""
    ) -> Optional[dict]:
        """Fallback: find a scholar_id via /scholar?q= then fetch the profile.

        When Google blocks the ``/citations?view_op=search_authors`` endpoint
        (302 → accounts.google.com/Login), the regular paper search endpoint
        ``/scholar?q=`` and profile pages ``/citations?user=XXX`` still work.

        Strategy:
        1. HTTP-GET ``/scholar?q=author:"<name>"`` and extract all
           ``citations?user=<id>`` links from the HTML.
        2. For each unique scholar_id, call ``scholarly.search_author_id(id)``
           to get a lightweight author stub (name + affiliation).
        3. Pick the best match by comparing name/affiliation.
        4. ``scholarly.fill()`` the matched author to get publications etc.

        Returns a filled author object, or ``None`` if nothing matches.
        """
        import httpx as _httpx

        # Build search query — use "author:" operator for precision
        search_name = name.strip()
        # Try variations: "First Last" and "F-L Last" for hyphenated names
        name_variants = {search_name}
        # If name has spaces, also try with hyphens (Ka Ho → Ka-Ho)
        parts = search_name.split()
        if len(parts) >= 2:
            # "Ka Ho Chow" → "Ka-Ho Chow"
            hyphenated = "-".join(parts[:-1]) + " " + parts[-1]
            name_variants.add(hyphenated)

        all_scholar_ids: list[str] = []

        for variant in name_variants:
            scholar_query = f'author:"{variant}"'
            if affiliation:
                scholar_query += f" {affiliation}"

            logger.info(
                "Google Scholar fallback: searching /scholar?q=%s", scholar_query,
            )

            try:
                # Use the same httpx session that scholarly uses (has proxy configured)
                nav = scholarly_obj._Scholarly__nav
                session: _httpx.Client = getattr(nav, "_session1", None)

                if session is None:
                    # No session available — create a temporary one
                    proxy_url = _detect_proxy()
                    try:
                        from fake_useragent import UserAgent
                        ua = UserAgent().random
                    except Exception:
                        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                    session = _httpx.Client(
                        proxy=proxy_url,
                        follow_redirects=True,
                        headers={
                            "User-Agent": ua,
                            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                            "Accept-Language": "en-US,en;q=0.9",
                        },
                        timeout=_SCHOLARLY_TIMEOUT,
                    )

                resp = session.get(
                    "https://scholar.google.com/scholar",
                    params={"q": scholar_query, "hl": "en"},
                )
                if resp.status_code == 200:
                    # Extract scholar IDs from citations?user=XXX links
                    ids = re.findall(
                        r"citations\?user=([a-zA-Z0-9_-]+)", resp.text,
                    )
                    # Deduplicate while preserving order
                    for sid in ids:
                        if sid not in all_scholar_ids:
                            all_scholar_ids.append(sid)
                else:
                    logger.warning(
                        "Google Scholar fallback /scholar?q= returned HTTP %d",
                        resp.status_code,
                    )
            except Exception as exc:
                logger.warning(
                    "Google Scholar fallback search failed: %s", exc,
                )

        if not all_scholar_ids:
            logger.info(
                "Google Scholar fallback: no scholar IDs found for '%s'", name,
            )
            return None

        logger.info(
            "Google Scholar fallback: found %d candidate scholar IDs, "
            "checking first %d...",
            len(all_scholar_ids), min(len(all_scholar_ids), 8),
        )

        # Check each candidate (limit to 8 to avoid hammering Google)
        name_lower = name.lower().strip()
        aff_lower = affiliation.lower().strip() if affiliation else ""
        best_match = None
        best_score = -1

        for sid in all_scholar_ids[:8]:
            try:
                self.rate_limiter.wait()
                candidate = scholarly_obj.search_author_id(sid)
                cand_name = (candidate.get("name") or "").lower().strip()
                cand_aff = (candidate.get("affiliation") or "").lower().strip()

                # Score: name match is most important
                score = 0
                if self._names_match(name_lower, cand_name):
                    score += 10
                elif self._name_partially_matches(name_lower, cand_name):
                    score += 5

                if score == 0:
                    continue  # Name doesn't match at all — skip

                # Affiliation bonus
                if aff_lower and aff_lower in cand_aff:
                    score += 3
                elif aff_lower:
                    # Check partial affiliation match
                    aff_words = [w for w in aff_lower.split() if len(w) > 3]
                    matching_words = sum(1 for w in aff_words if w in cand_aff)
                    if matching_words >= len(aff_words) * 0.5:
                        score += 2

                logger.debug(
                    "  Candidate %s: %s @ %s (score=%d)",
                    sid, candidate.get("name"), candidate.get("affiliation"), score,
                )

                if score > best_score:
                    best_score = score
                    best_match = candidate

            except Exception as exc:
                logger.debug(
                    "  Failed to fetch scholar_id %s: %s", sid, exc,
                )

        if best_match is None:
            logger.info(
                "Google Scholar fallback: no matching author found for '%s'", name,
            )
            return None

        logger.info(
            "Google Scholar fallback: matched '%s' @ '%s' (scholar_id=%s, score=%d)",
            best_match.get("name"),
            best_match.get("affiliation"),
            best_match.get("scholar_id"),
            best_score,
        )

        # Fill the matched author to get publications, h-index, etc.
        try:
            self.rate_limiter.wait()
            filled = scholarly_obj.fill(best_match)
            return filled
        except Exception as exc:
            logger.warning(
                "Google Scholar fallback: fill() failed for %s: %s",
                best_match.get("scholar_id"), exc,
            )
            # Return the unfilled stub — still has basic info
            return best_match

    @staticmethod
    def _names_match(name_a: str, name_b: str) -> bool:
        """Check if two names match, accounting for hyphens and ordering."""
        # Normalize hyphens and spaces
        def _normalize(n: str) -> set[str]:
            n = n.replace("-", " ").replace(".", " ")
            return {p.strip() for p in n.split() if p.strip()}

        parts_a = _normalize(name_a)
        parts_b = _normalize(name_b)
        # All parts of one name should be in the other (handles reordering)
        return parts_a == parts_b or parts_a <= parts_b or parts_b <= parts_a

    @staticmethod
    def _name_partially_matches(name_a: str, name_b: str) -> bool:
        """Check if names share enough tokens (≥ 2) to be the same person."""
        def _tokens(n: str) -> set[str]:
            n = n.replace("-", " ").replace(".", " ")
            return {p.strip().lower() for p in n.split() if len(p.strip()) > 1}

        tokens_a = _tokens(name_a)
        tokens_b = _tokens(name_b)
        common = tokens_a & tokens_b
        return len(common) >= 2 and len(common) >= min(len(tokens_a), len(tokens_b)) * 0.6

    def collect_professor_data(
        self, name: str, university: str = ""
    ) -> dict:
        """
        Collect professor data from Google Scholar.

        Args:
            name: Professor's name.
            university: University/institution name.

        Returns:
            Dictionary with extracted professor data fields.
        """
        result = {}

        author = self.search_author(name, university)
        if not author:
            return result

        # Extract fields
        if author.get("scholar_id"):
            result["google_scholar_url"] = (
                f"https://scholar.google.com/citations?user={author['scholar_id']}"
            )

        if author.get("hindex"):
            result["h_index"] = str(author["hindex"])

        if author.get("citedby"):
            result["total_citations"] = str(author["citedby"])

        if author.get("citedby5y"):
            result["recent_5yr_citations"] = str(author["citedby5y"])

        if author.get("interests"):
            result["research_areas"] = ", ".join(author["interests"])

        if author.get("email_domain"):
            result["_email_domain"] = author["email_domain"]

        if author.get("affiliation"):
            result["_affiliation"] = author["affiliation"]

        if author.get("homepage"):
            result["homepage"] = author["homepage"]

        # Process publications
        publications = author.get("publications", [])
        if publications:
            result.update(self._process_publications(publications, name))

        return result

    def _process_publications(
        self, publications: list[dict], professor_name: str
    ) -> dict:
        """
        Process publication data to extract metrics.

        Args:
            publications: List of publication dicts from scholarly.
            professor_name: The professor's name.

        Returns:
            Dictionary with publication analysis.
        """
        result = {}
        recent_papers = []
        first_author_count = 0
        total = min(len(publications), 20)  # Analyze top 20

        from datetime import datetime
        current_year = datetime.now().year

        for pub in publications[:total]:
            bib = pub.get("bib", {})
            title = bib.get("title", "")
            year = bib.get("pub_year", "")
            venue = bib.get("venue", "") or bib.get("journal", "")
            author_str = bib.get("author", "")

            try:
                year_int = int(year) if year else 0
            except (ValueError, TypeError):
                year_int = 0

            # Recent papers
            if year_int >= current_year - 3:
                venue_str = f" ({venue})" if venue else ""
                recent_papers.append(f"{title}{venue_str}, {year}")

            # Check first author
            if author_str:
                # scholarly returns author as a string, first author is listed first
                first_author = author_str.split(" and ")[0].strip().lower()
                if professor_name.lower() in first_author or \
                   first_author in professor_name.lower():
                    first_author_count += 1

        if recent_papers:
            result["recent_papers"] = "; ".join(recent_papers[:10])

        if total > 0:
            ratio = first_author_count / total
            result["first_author_ratio"] = (
                f"{ratio:.0%} ({first_author_count}/{total})"
            )

        return result

    def _author_to_dict(self, author) -> dict:
        """
        Convert a scholarly author object to a serializable dictionary.

        Args:
            author: Author object from scholarly.

        Returns:
            Serializable dictionary.
        """
        try:
            return {
                "scholar_id": getattr(author, "scholar_id", None)
                or (author.get("scholar_id") if isinstance(author, dict) else None),
                "name": getattr(author, "name", None)
                or (author.get("name") if isinstance(author, dict) else None),
                "affiliation": getattr(author, "affiliation", None)
                or (author.get("affiliation") if isinstance(author, dict) else None),
                "email_domain": getattr(author, "email_domain", None)
                or (author.get("email_domain") if isinstance(author, dict) else None),
                "homepage": getattr(author, "homepage", None)
                or (author.get("homepage") if isinstance(author, dict) else None),
                "citedby": getattr(author, "citedby", None)
                or (author.get("citedby") if isinstance(author, dict) else None),
                "citedby5y": getattr(author, "citedby5y", None)
                or (author.get("citedby5y") if isinstance(author, dict) else None),
                "hindex": getattr(author, "hindex", None)
                or (author.get("hindex") if isinstance(author, dict) else None),
                "interests": getattr(author, "interests", [])
                or (author.get("interests", []) if isinstance(author, dict) else []),
                "publications": self._pubs_to_list(
                    getattr(author, "publications", [])
                    or (author.get("publications", []) if isinstance(author, dict) else [])
                ),
            }
        except Exception as e:
            logger.error(f"Error converting author to dict: {e}")
            return {}

    def _pubs_to_list(self, publications) -> list[dict]:
        """Convert scholarly publication objects to serializable dicts."""
        result = []
        for pub in publications[:20]:  # Limit to 20
            try:
                if isinstance(pub, dict):
                    result.append(pub)
                else:
                    bib = getattr(pub, "bib", {})
                    result.append({
                        "bib": dict(bib) if bib else {},
                        "num_citations": getattr(pub, "num_citations", 0),
                    })
            except Exception:
                continue
        return result
