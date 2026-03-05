import json
from collectors.university_scraper import UniversityScraper


def test_hku_chow_no_paper_as_cv():
    """Regression test: HKU Chow page should not return a conference paper PDF as cv_link.

    This is a lightweight integration test that fetches the live page. It may
    be skipped or retried in CI if network is unavailable.
    """
    url = "https://www.cs.hku.hk/index.php/people/academic-staff/chow"
    us = UniversityScraper()
    res = us.scrape_professor_page(url)

    # cv_link should be absent or falsy when only paper PDFs are present
    cv = res.get("cv_link") if isinstance(res, dict) else None

    assert not cv, f"Expected no CV link, but got: {cv}"
