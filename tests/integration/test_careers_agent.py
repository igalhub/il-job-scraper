"""
Integration tests for the Careers Agent.
All HTTP and Playwright calls are mocked.
"""
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import respx

from agents.careers_agent import _anchor_title, _extract_jobs_from_html, _is_nav_text, run as careers_run
from storage.models import JobPosting

SAMPLE_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>monday.com Careers</title>
  <meta name="description" content="Join the monday.com team">
</head>
<body>
  <header><h1>Open Positions at monday.com</h1></header>
  <main>
    <section class="positions">
      <div class="job-card">
        <h2>DevOps Engineer</h2>
        <span class="location">Tel Aviv, Israel</span>
        <a href="https://monday.com/jobs/devops-1">Apply Now</a>
      </div>
      <div class="job-card">
        <h2>Platform Engineer</h2>
        <span class="location">Herzliya, Israel</span>
        <a href="https://monday.com/jobs/platform-2">Apply Now</a>
      </div>
      <div class="job-card">
        <h2>Site Reliability Engineer</h2>
        <span class="location">Tel Aviv, Israel</span>
        <a href="https://monday.com/jobs/sre-3">Apply Now</a>
      </div>
    </section>
  </main>
  <footer><p>monday.com Ltd. All rights reserved.</p></footer>
</body>
</html>"""

COMPANIES = [
    {"name": "monday.com", "careers_url": "https://monday.com/careers", "scraper": "full"},
    {"name": "Check Point", "careers_url": "https://checkpoint.com/careers", "scraper": "linkedin_only"},
]


@pytest.mark.asyncio
async def test_linkedin_only_company_skipped() -> None:
    """Companies with scraper='linkedin_only' must not be scraped by careers agent."""
    called = []

    async def mock_playwright(url, **kwargs):
        called.append(url)
        return ""

    with patch("agents.careers_agent.scrape_with_playwright", side_effect=mock_playwright):
        await careers_run(COMPANIES, timeout=5)

    assert not any("checkpoint" in u.lower() for u in called), \
        "linkedin_only company was scraped"


@pytest.mark.asyncio
async def test_playwright_success_returns_jobs() -> None:
    with patch("agents.careers_agent.scrape_with_playwright",
               new_callable=AsyncMock, return_value=SAMPLE_HTML) as mock_pw, \
         patch("agents.careers_agent.reset_company_failures"), \
         patch("agents.careers_agent.increment_company_failures", return_value=0):
        jobs = await careers_run(
            [{"name": "monday.com", "careers_url": "https://monday.com/careers", "scraper": "full"}],
            timeout=5,
        )
    mock_pw.assert_called_once()
    assert len(jobs) >= 1


@pytest.mark.asyncio
@respx.mock
async def test_httpx_fallback_called_when_playwright_empty() -> None:
    respx.get("https://monday.com/careers").mock(
        return_value=httpx.Response(200, text=SAMPLE_HTML)
    )
    with patch("agents.careers_agent.scrape_with_playwright",
               new_callable=AsyncMock, return_value=""), \
         patch("agents.careers_agent.reset_company_failures"), \
         patch("agents.careers_agent.increment_company_failures", return_value=0):
        jobs = await careers_run(
            [{"name": "monday.com", "careers_url": "https://monday.com/careers", "scraper": "full"}],
            timeout=5,
        )
    assert len(jobs) >= 1


@pytest.mark.asyncio
@respx.mock
async def test_firecrawl_called_when_both_fail_and_key_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIRECRAWL_API_KEY", "test-key")
    respx.get("https://monday.com/careers").mock(return_value=httpx.Response(403, text="Forbidden"))

    firecrawl_called = []

    async def mock_firecrawl(url, **kwargs):
        firecrawl_called.append(url)
        return "# Jobs\n[DevOps Engineer](https://monday.com/jobs/devops-fc)"

    with patch("agents.careers_agent.scrape_with_playwright",
               new_callable=AsyncMock, return_value=""), \
         patch("mcp.firecrawl.scrape_url", side_effect=mock_firecrawl), \
         patch("agents.careers_agent.reset_company_failures"), \
         patch("agents.careers_agent.increment_company_failures", return_value=0):
        jobs = await careers_run(
            [{"name": "monday.com", "careers_url": "https://monday.com/careers", "scraper": "full"}],
            timeout=5,
        )
    assert len(firecrawl_called) == 1


@pytest.mark.asyncio
@respx.mock
async def test_both_fail_logs_and_continues(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FIRECRAWL_API_KEY", raising=False)
    respx.get("https://monday.com/careers").mock(return_value=httpx.Response(503, text="error"))

    with patch("agents.careers_agent.scrape_with_playwright",
               new_callable=AsyncMock, return_value=""), \
         patch("agents.careers_agent.increment_company_failures", return_value=1):
        # Should not raise — returns empty list
        jobs = await careers_run(
            [{"name": "monday.com", "careers_url": "https://monday.com/careers", "scraper": "full"}],
            timeout=5,
        )
    assert isinstance(jobs, list)


# ── ILS-020: Bug fixes from June 17th production logs ─────────────────────

from bs4 import BeautifulSoup  # noqa: E402


def test_extract_jobs_filters_learn_more_nav_text() -> None:
    """Anchor with href containing 'job' but text 'Learn More' must be discarded."""
    html = """<html><body>
      <ul>
        <li><a href="https://bigpanda.io/jobs/devops-1">Learn More</a></li>
        <li><a href="https://bigpanda.io/jobs/devops-2">DevOps Engineer</a></li>
      </ul>
    </body></html>"""
    jobs = _extract_jobs_from_html(html, "BigPanda", "https://bigpanda.io")
    titles = [j.title for j in jobs]
    assert "Learn More" not in titles
    assert "DevOps Engineer" in titles


def test_extract_jobs_filters_apply_now_nav_text() -> None:
    """'Apply Now' anchor text must also be filtered."""
    html = """<html><body>
      <a href="https://example.com/career/1">Apply Now</a>
      <a href="https://example.com/career/2">Platform Engineer</a>
    </body></html>"""
    jobs = _extract_jobs_from_html(html, "ExampleCo", "https://example.com")
    titles = [j.title for j in jobs]
    assert "Apply Now" not in titles


def test_extract_jobs_anchor_heading_child_used_for_title() -> None:
    """Anchor with heading child — title is heading text, not all descendant text."""
    html = """<html><body>
      <a href="https://wiz.io/jobs/1">
        <h3>DevOps Engineer</h3>
        <span>Engineering/DevOps</span>
        <span>Tel Aviv</span>
      </a>
    </body></html>"""
    jobs = _extract_jobs_from_html(html, "Wiz", "https://wiz.io")
    assert any(j.title == "DevOps Engineer" for j in jobs), \
        f"Expected 'DevOps Engineer', got: {[j.title for j in jobs]}"


def test_extract_jobs_long_concatenated_title_discarded() -> None:
    """Title longer than 120 chars (metadata concatenation) must be discarded."""
    long_title = "Ramat-Gan, IsraelEngineeringSenior DevOps Engineer and Cloud Infrastructure Lead"
    assert len(long_title) <= 120, "test setup: adjust if needed"
    # Craft one that IS too long
    very_long = "A" * 121
    html = f"""<html><body>
      <a href="https://aquasec.com/jobs/1">{very_long}</a>
    </body></html>"""
    jobs = _extract_jobs_from_html(html, "Aqua", "https://aquasec.com")
    assert all(len(j.title) <= 120 for j in jobs)


def test_anchor_title_prefers_heading_child() -> None:
    """_anchor_title should return heading child text, not full anchor text."""
    soup = BeautifulSoup(
        '<a href="/jobs/1"><h3>Site Reliability Engineer</h3><span>Engineering</span></a>',
        "lxml",
    )
    anchor = soup.find("a")
    assert _anchor_title(anchor) == "Site Reliability Engineer"


def test_anchor_title_falls_back_to_first_child() -> None:
    """No heading — use first child element text."""
    soup = BeautifulSoup(
        '<a href="/jobs/2"><span>Platform Engineer</span><span>R&D</span><span>TLV</span></a>',
        "lxml",
    )
    anchor = soup.find("a")
    assert _anchor_title(anchor) == "Platform Engineer"


# ── Section 6.3(1): nav-phrase two-list filtering ──────────────────────────

def test_is_nav_text_exact_match_true() -> None:
    assert _is_nav_text("learn more") is True
    assert _is_nav_text("Learn More") is True  # case-insensitive


def test_is_nav_text_prefix_match_true() -> None:
    assert _is_nav_text("apply →") is True
    assert _is_nav_text("Apply → Now") is True  # prefix, not exact


def test_is_nav_text_does_not_false_positive_on_real_titles() -> None:
    """Bare 'apply' / 'open role' substring matches were tried and reintroduced
    false positives on real job titles — must not regress."""
    assert _is_nav_text("Terraform Apply Automation Engineer") is False
    assert _is_nav_text("Open Roles Manager") is False


def test_is_nav_text_false_for_unrelated_title() -> None:
    assert _is_nav_text("Senior DevOps Engineer") is False


# ── ILS-052: title-quality pre-filter, real garbage from ILS-051's investigation ───────────
# These 20 titles were confirmed live in data/il-job-scraper.db (Taboola/Outbrain careers_page
# rows, scraped 2026-06-25 through 2026-07-23) all landing at the scorer's 0.5 fallback score
# with zero real signal. "Integration Engineer" and "Data" were the 2 of the original 22 that are
# NOT garbage (a real title and a genuinely ambiguous one, per the user's independent review of
# ILS-051) — excluded from this list deliberately; see the dedicated non-regression test below.

_ILS051_CONFIRMED_GARBAGE_TITLES = [
    "Skip to Main Content",
    "Skip to Footer",
    "Skip to footer",
    "Skip to main content",
    "See Jobs",
    "2 Positions",
    "Business Strategy",
    "Content Policy",
    "Data & Analytics",
    "Engineering & Technology",
    "Finance & Legal",
    "General",
    "Marketing & Growth",
    "Office Operations",
    "People & Recruiting",
    "Product",
    "![career_page_positions-busiiness-strategy",
    "![career_page_positions-content-policy",
    "![career_page_positions-general",
    "![career_page_positions-people-_-recruiting",
]


def test_is_nav_text_catches_all_confirmed_garbage_titles() -> None:
    for title in _ILS051_CONFIRMED_GARBAGE_TITLES:
        assert _is_nav_text(title) is True, f"expected garbage title to be filtered: {title!r}"


def test_is_nav_text_does_not_catch_ambiguous_ils051_titles() -> None:
    """The 2 titles the user's independent review flagged as NOT garbage — a filter that's too
    broad is the real risk here (per ILS-052's own scope), so these must survive untouched."""
    assert _is_nav_text("Integration Engineer") is False
    assert _is_nav_text("Data") is False


def test_extract_jobs_filters_ils051_garbage_before_it_reaches_the_scorer() -> None:
    """End-to-end: these titles must never make it into the extracted jobs list at all — not
    just be flagged by _is_nav_text() in isolation. Real titles mixed in must survive, and the
    real-but-plain "Integration Engineer"/"Data" must not be caught as collateral damage."""
    html = """<html><body>
      <ul>
        <li><a href="https://taboola.com/jobs/1">Skip to Main Content</a></li>
        <li><a href="https://taboola.com/jobs/2">Business Strategy</a></li>
        <li><a href="https://taboola.com/jobs/3">![career_page_positions-general</a></li>
        <li><a href="https://taboola.com/jobs/4">2 Positions</a></li>
        <li><a href="https://taboola.com/jobs/5">Data Platform Engineering Team Leader</a></li>
        <li><a href="https://similarweb.com/jobs/6">Integration Engineer</a></li>
      </ul>
    </body></html>"""
    jobs = _extract_jobs_from_html(html, "Taboola", "https://taboola.com")
    titles = [j.title for j in jobs]
    for garbage in (
        "Skip to Main Content", "Business Strategy",
        "![career_page_positions-general", "2 Positions",
    ):
        assert garbage not in titles
    assert "Data Platform Engineering Team Leader" in titles
    assert "Integration Engineer" in titles


# ── Section 6.3(2): _anchor_title() explicit decision tree ─────────────────

def test_anchor_title_skips_nav_text_child() -> None:
    """First child is nav chrome ('Apply Now') — must be skipped for the next child."""
    soup = BeautifulSoup(
        '<a href="/jobs/3"><span>Apply Now</span><span>Cloud Support Engineer</span></a>',
        "lxml",
    )
    anchor = soup.find("a")
    assert _anchor_title(anchor) == "Cloud Support Engineer"


def test_anchor_title_skips_short_child() -> None:
    """First child text is <= 3 chars (e.g. a location abbreviation) — skipped."""
    soup = BeautifulSoup(
        '<a href="/jobs/4"><span>TLV</span><span>Release Engineer</span></a>',
        "lxml",
    )
    anchor = soup.find("a")
    assert _anchor_title(anchor) == "Release Engineer"


def test_anchor_title_full_text_fallback_when_no_child_qualifies() -> None:
    """No heading, no child text > 3 chars (e.g. short 3-char title like 'CEO') —
    falls back to the full anchor text rather than being dropped entirely."""
    soup = BeautifulSoup(
        '<a href="/jobs/5">CEO</a>',
        "lxml",
    )
    anchor = soup.find("a")
    assert _anchor_title(anchor) == "CEO"


# ── ILS-031: .pos_name branch (Comeet WP-plugin pages, e.g. Aqua Security) ──
# Real anchor structure captured via a live Playwright fetch of
# aquasec.com/about/careers during ILS-031's investigation — location comes
# before title in DOM order on these pages, defeating the generic
# "first non-nav child" heuristic (it would return "Hyderabad, India").

_AQUA_STYLE_ANCHOR = (
    '<a href="//www.aquasec.com/about-us/careers/co/hyderabad-india/23.669/'
    'principal-product-manager/all" class="careers_pos_item">'
    '<span class="pos_location">Hyderabad, India</span>'
    '<span class="pos_department">Engineering</span>'
    '<span class="pos_name">Principal Product Manager</span>'
    '<div class="pos_details">About Aqua Security...</div>'
    '<span class="button arrowlinkbutton">More info</span>'
    "</a>"
)


def test_anchor_title_uses_pos_name_when_present() -> None:
    """Comeet WP-plugin pages put location first in DOM order — .pos_name must be
    checked before the generic first-child fallback, or the title comes back as
    the location ("Hyderabad, India") instead of the real title."""
    soup = BeautifulSoup(_AQUA_STYLE_ANCHOR, "lxml")
    anchor = soup.find("a")
    assert _anchor_title(anchor) == "Principal Product Manager"


def test_anchor_title_heading_still_wins_over_pos_name() -> None:
    """If a page has both a heading and a .pos_name span, the heading (a more
    reliable signal per the decision tree) must still take priority."""
    soup = BeautifulSoup(
        '<a href="/jobs/6"><h3>Real Heading Title</h3>'
        '<span class="pos_location">Tel Aviv</span>'
        '<span class="pos_name">Wrong If Picked</span></a>',
        "lxml",
    )
    anchor = soup.find("a")
    assert _anchor_title(anchor) == "Real Heading Title"


def test_anchor_title_generic_heuristic_unaffected_without_pos_name() -> None:
    """Companies with no .pos_name class (the overwhelming majority) must be
    completely unaffected by this branch — regression guard for ILS-031."""
    soup = BeautifulSoup(
        '<a href="/jobs/7"><span>Platform Engineer</span><span>R&D</span></a>',
        "lxml",
    )
    anchor = soup.find("a")
    assert _anchor_title(anchor) == "Platform Engineer"


# ── ILS-035: .pos_location selector (same root cause as ILS-031, different field) ──

def test_extract_jobs_uses_pos_location_for_location_raw() -> None:
    """Aqua Security's Comeet WP-plugin pages use .pos_location, not any of the
    generic location selectors — location_raw must not come back empty."""
    html = f"<html><body>{_AQUA_STYLE_ANCHOR}</body></html>"
    jobs = _extract_jobs_from_html(html, "Aqua Security", "https://www.aquasec.com")
    assert len(jobs) == 1
    assert jobs[0].location_raw == "Hyderabad, India"


def test_extract_jobs_generic_location_selectors_unaffected() -> None:
    """Companies using the existing span.location/.job-location conventions must be
    completely unaffected — .pos_location is purely additive to the selector OR-list."""
    html = """<html><body>
      <a href="https://example.com/jobs/1">
        <h3>Platform Engineer</h3>
        <span class="location">Tel Aviv, Israel</span>
      </a>
    </body></html>"""
    jobs = _extract_jobs_from_html(html, "ExampleCo", "https://example.com")
    assert len(jobs) == 1
    assert jobs[0].location_raw == "Tel Aviv, Israel"


# ── dry-run guard ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
@respx.mock
async def test_dry_run_skips_increment_company_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    """dry_run=True → increment_company_failures NOT called when all strategies fail."""
    monkeypatch.delenv("FIRECRAWL_API_KEY", raising=False)
    respx.get("https://broken.co/careers").mock(return_value=httpx.Response(503, text="error"))

    with patch("agents.careers_agent.scrape_with_playwright",
               new_callable=AsyncMock, return_value=""), \
         patch("agents.careers_agent.increment_company_failures") as mock_inc:
        jobs = await careers_run(
            [{"name": "BrokenCo", "careers_url": "https://broken.co/careers", "scraper": "full"}],
            timeout=5,
            dry_run=True,
        )
    assert jobs == []
    mock_inc.assert_not_called()


# ── ILS-044: _anchor_title()'s <p>-tag scan (Wiz-style deeply-nested titles) ──
# Real HTML fixtures captured via live Playwright fetches during ILS-043/044's
# investigation (tests/fixtures/careers_html/*.html) — first 15 job-related
# anchors from each company's actual careers page, same mix of real jobs and
# nav chrome production sees.

_CAREERS_FIXTURES = Path(__file__).parent.parent / "fixtures" / "careers_html"


def _load_fixture(slug: str) -> str:
    return (_CAREERS_FIXTURES / f"{slug}.html").read_text()


def test_wiz_title_no_longer_concatenated_with_department_and_location() -> None:
    """ILS-044 regression: before the fix, Wiz's titles came out as
    'Account Executive, Federal CivilianSales/Field SalesWashington, D.C.' —
    title, department, and location smashed together with no separator, because
    the real title <p> tag is nested inside a single wrapper div that is the
    anchor's only direct child (get_text() on that wrapper recurses through
    everything). Confirmed live during ILS-044: the fix must extract just the
    clean title."""
    html = _load_fixture("wiz")
    jobs = _extract_jobs_from_html(html, "Wiz", "https://www.wiz.io/careers")
    titles = [j.title for j in jobs]
    assert "Account Executive, Federal Civilian" in titles
    assert not any("Sales/Field Sales" in t for t in titles), \
        f"found a still-concatenated title: {titles}"
    assert not any(len(t) > 60 for t in titles), \
        f"a title over 60 chars suggests concatenation survived: {titles}"


def test_anchor_title_p_tag_scan_catches_wiz_style_nesting() -> None:
    """Direct unit test of the new <p>-tag branch in _anchor_title(), isolated
    from the full extraction pipeline — mirrors Wiz's real structure (title in
    a bare <p> with no semantic class, nested inside a single wrapper div)."""
    soup = BeautifulSoup(
        """<a href="/careers/job/1">
             <div class="decorative"></div>
             <div class="wrapper">
               <div class="title-col"><p class="text-primary-blue">Backend Engineer</p></div>
               <div class="dept-col"><p>Engineering</p><p>Engineering</p></div>
               <div class="loc-col"><p>Tel Aviv</p></div>
             </div>
           </a>""",
        "lxml",
    )
    anchor = soup.find("a")
    assert _anchor_title(anchor) == "Backend Engineer"


def test_anchor_title_p_tag_scan_does_not_override_pos_name() -> None:
    """Regression guard: Aqua Security's Comeet markup uses <p> tags for
    .pos_location/.pos_department/.pos_name, in that DOM order. If the new
    <p>-tag scan ran before the .pos_name check, it would incorrectly grab
    .pos_location's <p> (location) instead of .pos_name's <p> (title). The
    .pos_name check must still win."""
    soup = BeautifulSoup(
        """<a href="/jobs/1">
             <p class="pos_location">Ramat-Gan, Israel</p>
             <p class="pos_department">Engineering</p>
             <p class="pos_name">Senior Security Researcher</p>
           </a>""",
        "lxml",
    )
    anchor = soup.find("a")
    assert _anchor_title(anchor) == "Senior Security Researcher"


def test_anchor_title_p_tag_scan_skips_nav_text() -> None:
    """A <p> tag containing nav chrome ("Apply Now") must not be returned as
    the title — the new branch respects _is_nav_text() same as the existing
    child-scan branch."""
    soup = BeautifulSoup(
        '<a href="/jobs/1"><p>Apply Now</p><p>Cloud Support Engineer</p></a>',
        "lxml",
    )
    anchor = soup.find("a")
    assert _anchor_title(anchor) == "Cloud Support Engineer"


@pytest.mark.parametrize(
    "slug,base_url,expected_clean_title",
    [
        ("etoro", "https://www.etoro.com/careers", "Account Manager French Desk"),
        ("kaltura", "https://corp.kaltura.com/company/careers", "Account Executive – Media and Telco"),
        ("aqua_security", "https://www.aquasec.com/about/careers", "Principal Product Manager"),
        ("jfrog", "https://jfrog.com/careers", "See Open Positions"),
    ],
)
def test_regression_baseline_companies_still_extract_cleanly(
    slug: str, base_url: str, expected_clean_title: str
) -> None:
    """ILS-044 regression baseline: eToro, Kaltura, and Aqua Security were directly
    verified during ILS-044's investigation to already extract clean, correctly
    separated titles via the *real* extraction function (their zero-plausible
    relevance scores in the DB reflect genuinely low-relevance job categories for
    this user's DevOps-focused search, not a scraping bug) — the new <p>-tag scan
    must not regress them. JFrog's fixture only contains nav/country-category
    anchors in this snippet (its real job listings are further down the page than
    the first 15 anchors captured), so its assertion is intentionally weaker —
    it just confirms extraction still runs without error and returns the expected
    known-good top entry, not that JFrog's whole page is bug-free (see ILS-043's
    Cluster-B classification for JFrog, which is unresolved and out of this
    ticket's scope)."""
    html = _load_fixture(slug)
    jobs = _extract_jobs_from_html(html, slug, base_url)
    titles = [j.title for j in jobs]
    assert expected_clean_title in titles, f"{slug}: {titles}"
    assert not any(len(t) > 80 for t in titles), \
        f"{slug}: a title over 80 chars suggests a concatenation regression: {titles}"
