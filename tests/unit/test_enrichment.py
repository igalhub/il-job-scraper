"""
Unit tests for the Enrichment Agent: dedup, geo, seniority, rank_score, scoring fallback.
"""
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch, MagicMock

import pytest

from agents.enrichment_agent import (
    apply_seniority,
    classify_role,
    compute_rank_score,
    deduplicate,
    detect_seniority,
    resolve_geo,
    run as enrichment_run,
    score_jobs,
    seniority_passes,
    write_to_db,
)
from storage.db import init_db, seed_companies
from storage.models import JobPosting


def make_job(**kwargs) -> JobPosting:
    defaults = dict(
        company_name="Acme",
        title="DevOps Engineer",
        job_url="https://acme.com/job/1",
        source="careers_page",
        role_category="devops_engineer",
        region="central",
        relevance_score=0.8,
        posted_date=(datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    defaults.update(kwargs)
    return JobPosting(**defaults)


# ── Deduplication ─────────────────────────────────────────────────────────

def test_dedup_exact_url_keeps_higher_priority_source() -> None:
    job_careers = make_job(source="careers_page", job_url="https://acme.com/job/1")
    job_lever = make_job(source="lever", job_url="https://acme.com/job/1")
    result = deduplicate([job_lever, job_careers])
    assert len(result) == 1
    assert result[0].source == "careers_page"


def test_dedup_fuzzy_title_same_company() -> None:
    job1 = make_job(title="DevOps Eng - Senior", source="careers_page", job_url="https://acme.com/1")
    job2 = make_job(title="Senior DevOps Engineer", source="lever", job_url="https://acme.com/2")
    result = deduplicate([job1, job2])
    assert len(result) == 1
    assert result[0].source == "careers_page"


def test_dedup_different_companies_kept() -> None:
    job1 = make_job(company_name="Acme", title="DevOps Engineer", job_url="https://acme.com/1")
    job2 = make_job(company_name="OtherCo", title="DevOps Engineer", job_url="https://other.com/1")
    result = deduplicate([job1, job2])
    assert len(result) == 2


def test_dedup_source_priority_linkedin_over_careers_page() -> None:
    job_li = make_job(source="linkedin", job_url="https://acme.com/job/99")
    job_cp = make_job(source="careers_page", job_url="https://acme.com/job/99")
    result = deduplicate([job_cp, job_li])
    assert result[0].source == "linkedin"


def test_dedup_source_priority_linkedin_over_lever() -> None:
    job_li = make_job(source="linkedin", job_url="https://linkedin.com/job/1")
    job_lv = make_job(source="lever", job_url="https://linkedin.com/job/1")
    result = deduplicate([job_lv, job_li])
    assert result[0].source == "linkedin"


# ── ATS-configured source priority (ILS-049 / ADR-001) ─────────────────────
# Taboola and Cloudinary are real companies with greenhouse_slug/lever_slug configured in
# config/companies.yaml (ILS-048) — used here instead of a synthetic company name so this test
# exercises the actual config lookup, not a mocked one. "Acme" (used above and below) is
# deliberately NOT in config/companies.yaml — it stands in for any company with no configured
# ATS slug, and must keep the legacy priority order.

def test_dedup_ats_company_greenhouse_beats_careers_page() -> None:
    """Real-data regression for ILS-047's headline finding: Taboola's careers_page scrape was
    100% nav-chrome garbage while its Greenhouse board had 86 real jobs. Title text here is
    representative of that documented nav-chrome pattern (ILS-043/044), not a live fetch —
    taboola.com is DNS-blocked in this sandbox (same finding ILS-043 already made)."""
    job_cp = make_job(
        company_name="Taboola", source="careers_page", title="Learn More",
        job_url="https://www.taboola.com/careers/12345",
    )
    job_gh = make_job(
        company_name="Taboola", source="greenhouse",
        title="Data Platform Engineering Team Leader",
        job_url="https://www.taboola.com/careers/12345",
    )
    result = deduplicate([job_cp, job_gh])
    assert len(result) == 1
    assert result[0].source == "greenhouse"
    assert result[0].title == "Data Platform Engineering Team Leader"


def test_dedup_ats_company_lever_beats_careers_page() -> None:
    """Cloudinary has a real, configured lever_slug (ILS-048) — Lever should win here too."""
    job_cp = make_job(
        company_name="Cloudinary", source="careers_page",
        job_url="https://cloudinary.com/careers/999",
    )
    job_lv = make_job(
        company_name="Cloudinary", source="lever",
        title="Staff Backend Engineer - Media Management",
        job_url="https://cloudinary.com/careers/999",
    )
    result = deduplicate([job_lv, job_cp])
    assert len(result) == 1
    assert result[0].source == "lever"


def test_dedup_non_ats_company_careers_page_still_beats_greenhouse() -> None:
    """Regression: a company with NO configured ATS slug keeps the legacy order — careers_page
    remains its only real source, unaffected by ILS-049's change."""
    job_cp = make_job(company_name="Acme", source="careers_page", job_url="https://acme.com/x")
    job_gh = make_job(company_name="Acme", source="greenhouse", job_url="https://acme.com/x")
    result = deduplicate([job_gh, job_cp])
    assert len(result) == 1
    assert result[0].source == "careers_page"


def test_dedup_linkedin_still_wins_over_ats_source() -> None:
    """LinkedIn stays top priority regardless of ATS configuration."""
    job_li = make_job(company_name="Taboola", source="linkedin", job_url="https://x.com/1")
    job_gh = make_job(company_name="Taboola", source="greenhouse", job_url="https://x.com/1")
    result = deduplicate([job_gh, job_li])
    assert result[0].source == "linkedin"


# ── Geo resolution ────────────────────────────────────────────────────────

def test_geo_city_alias_tel_aviv_yafo() -> None:
    job = make_job(location_raw="Tel Aviv-Yafo", city="")
    result = resolve_geo(job)
    assert result is not None
    assert result.city == "Tel Aviv"
    assert result.region == "central"


def test_geo_region_central_herzliya() -> None:
    job = make_job(location_raw="Herzliya", city="")
    result = resolve_geo(job)
    assert result is not None
    assert result.region == "central"


def test_geo_region_north_haifa() -> None:
    job = make_job(location_raw="Haifa", city="", region="other")
    result = resolve_geo(job)
    assert result is not None
    assert result.region == "north"


def test_geo_remote_no_city_kept() -> None:
    job = make_job(location_raw="Remote", city="", work_mode="Unknown",
                   raw_description="fully remote position")
    result = resolve_geo(job)
    assert result is not None
    assert result.work_mode == "Remote"


def test_geo_non_israel_discarded() -> None:
    job = make_job(location_raw="London, UK", city="", work_mode="In Office")
    result = resolve_geo(job)
    assert result is None


def test_geo_work_mode_from_description_hybrid() -> None:
    job = make_job(location_raw="Tel Aviv", work_mode="Unknown",
                   raw_description="hybrid work model, 3 days in office")
    result = resolve_geo(job)
    assert result is not None
    assert result.work_mode == "Hybrid"


def test_geo_work_mode_set_already_preserved() -> None:
    job = make_job(location_raw="Tel Aviv", work_mode="Remote")
    result = resolve_geo(job)
    assert result is not None
    assert result.work_mode == "Remote"


# ── Seniority detection ───────────────────────────────────────────────────

def test_detect_seniority_junior_from_title() -> None:
    assert detect_seniority("Junior DevOps Engineer", "") == "junior"


def test_detect_seniority_senior_from_title() -> None:
    assert detect_seniority("Senior DevOps Engineer", "") == "senior"


def test_detect_seniority_mid_from_description() -> None:
    assert detect_seniority("DevOps Engineer", "2-5 years experience required") == "mid"


def test_detect_seniority_unknown_when_no_signals() -> None:
    assert detect_seniority("DevOps Engineer", "") == "unknown"


def test_detect_seniority_senior_from_years() -> None:
    assert detect_seniority("DevOps Engineer", "7+ years of experience") == "senior"


# ── Seniority detection — years-of-experience phrasings (ILS-022) ──────────

def test_detect_seniority_plain_years() -> None:
    assert detect_seniority("DevOps Engineer", "5 years of experience required") == "senior"


def test_detect_seniority_plus_years() -> None:
    assert detect_seniority("DevOps Engineer", "5+ years of experience") == "senior"


def test_detect_seniority_minimum_years() -> None:
    assert detect_seniority("DevOps Engineer", "minimum 5 years of experience") == "senior"


def test_detect_seniority_at_least_years() -> None:
    assert detect_seniority("DevOps Engineer", "at least 5 years of experience") == "senior"


def test_detect_seniority_range_years_bucketed_by_lower_bound() -> None:
    # Lower bound (3) is the actual bar, consistent with the existing "3-5 years" mid signal.
    assert detect_seniority("DevOps Engineer", "3-5 years of experience") == "mid"


def test_detect_seniority_wide_range_years_senior() -> None:
    # Lower bound (5) clears the senior threshold even though it's a bounded range, not "5+".
    assert detect_seniority("DevOps Engineer", "5-7 years of experience") == "senior"


def test_detect_seniority_apostrophe_years_phrasing() -> None:
    assert detect_seniority("DevOps Engineer", "5 year's hands-on experience required") == "senior"


def test_detect_seniority_years_past_old_300_char_window() -> None:
    padding = "x" * 1600
    description = f"{padding} Requirements: 5+ years of experience in Kubernetes"
    assert detect_seniority("DevOps Engineer", description) == "senior"


def test_detect_seniority_founded_years_ago_not_senior() -> None:
    assert detect_seniority("DevOps Engineer", "the company was founded 5 years ago") == "unknown"


def test_detect_seniority_year_roadmap_not_senior() -> None:
    assert detect_seniority("DevOps Engineer", "check out our 5-year roadmap for the platform") == "unknown"


def test_detect_seniority_company_tenure_boilerplate_not_senior() -> None:
    # Real false positive found in production data: company-age claim, not a job requirement.
    description = "Backed by nearly 30 years of experience, Radware is best known for security."
    assert detect_seniority("DevOps Engineer", description) == "unknown"


# ── Seniority detection — word-boundary matching (ILS-023) ─────────────────

def test_detect_seniority_middleware_not_mid() -> None:
    assert detect_seniority("DevOps Engineer", "Experience with middleware systems required") == "unknown"


def test_detect_seniority_leadership_not_senior() -> None:
    assert detect_seniority("Sales Intern", "Support Sales Leadership with go-to-market activities") == "unknown"


def test_detect_seniority_leading_not_senior() -> None:
    assert detect_seniority("DevOps Engineer", "trusted by leading enterprises across the globe") == "unknown"


def test_detect_seniority_leader_not_senior() -> None:
    assert detect_seniority("Software Engineer", "Aqua is a leader in cloud-native security") == "unknown"


def test_detect_seniority_misleading_not_senior() -> None:
    assert detect_seniority("DevOps Engineer", "the dashboard metric was misleading at times") == "unknown"


def test_detect_seniority_staffing_not_senior() -> None:
    assert detect_seniority("DevOps Engineer", "we partner with a staffing agency for contractors") == "unknown"


def test_detect_seniority_team_lead_title_still_senior() -> None:
    assert detect_seniority("Security Research Team Lead", "") == "senior"


def test_detect_seniority_staff_engineer_title_still_senior() -> None:
    assert detect_seniority("Staff Engineer", "") == "senior"


def test_detect_seniority_sr_with_period_still_senior() -> None:
    assert detect_seniority("Sr. DevOps Engineer", "") == "senior"


def test_detect_seniority_sr_without_period_now_senior() -> None:
    # Pre-existing false negative fixed as a side benefit of the word-boundary
    # pattern (\bsr\.?\b) — bare "Sr" without a trailing period previously
    # didn't match at all. Not verified against any real DB job (none had this
    # exact form) — a correctness improvement for future data, not a measured
    # real-world fix.
    assert detect_seniority("Sr DevOps Engineer", "") == "senior"


def test_jira_admin_senior_passes() -> None:
    assert seniority_passes("jira_admin", "senior") is True


def test_jira_admin_junior_discarded() -> None:
    assert seniority_passes("jira_admin", "junior") is False


def test_jira_admin_mid_discarded() -> None:
    assert seniority_passes("jira_admin", "mid") is False


def test_devops_junior_passes() -> None:
    assert seniority_passes("devops_engineer", "junior") is True


def test_devops_senior_discarded() -> None:
    assert seniority_passes("devops_engineer", "senior") is False


def test_unknown_seniority_treated_as_mid() -> None:
    # devops_engineer allows junior+mid; unknown → mid → passes
    assert seniority_passes("devops_engineer", "unknown") is True


def test_cloud_support_any_seniority_passes() -> None:
    for level in ("junior", "mid", "senior", "unknown"):
        assert seniority_passes("cloud_support", level) is True


def test_apply_seniority_returns_none_for_discarded() -> None:
    job = make_job(title="Senior DevOps Engineer", role_category="devops_engineer")
    assert apply_seniority(job) is None


def test_apply_seniority_sets_seniority_field() -> None:
    job = make_job(title="Junior DevOps Engineer", role_category="devops_engineer")
    result = apply_seniority(job)
    assert result is not None
    assert result.seniority == "junior"


# ── Rank score ────────────────────────────────────────────────────────────

def test_rank_score_central_boost() -> None:
    job = make_job(region="central", relevance_score=1.0,
                   posted_date=(datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    score = compute_rank_score(job)
    assert score > 1.0  # central boost > 1


def test_rank_score_other_region_no_boost() -> None:
    job = make_job(region="other", relevance_score=1.0,
                   posted_date=(datetime.now(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    score = compute_rank_score(job)
    assert score == pytest.approx(1.0, abs=0.01)


def test_rank_score_decays_with_age() -> None:
    # Relative to "now" (not hardcoded absolute dates — those go stale once enough
    # calendar time passes that both ages fall past the recency_floor clamp, which
    # made this test silently start asserting 0.5 > 0.5). Both ages here stay well
    # inside the floor window (floor 0.5 / decay 0.02 per day => ~25 days) so the
    # comparison is always meaningful regardless of when the suite runs.
    fresh = make_job(region="other", relevance_score=1.0,
                     posted_date=(datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    old = make_job(region="other", relevance_score=1.0,
                   posted_date=(datetime.now(timezone.utc) - timedelta(days=11)).strftime("%Y-%m-%dT%H:%M:%SZ"))  # 10 days older
    assert compute_rank_score(fresh) > compute_rank_score(old)


def test_rank_score_floor_at_50_percent() -> None:
    very_old = make_job(region="other", relevance_score=1.0,
                        posted_date="2020-01-01T00:00:00Z")
    score = compute_rank_score(very_old)
    assert score >= 0.5


# ── Scoring fallback ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_scoring_failure_assigns_default() -> None:
    """Claude API failure → score=0.5, pipeline continues."""
    import anthropic

    jobs = [make_job(job_url=f"https://acme.com/job/{i}") for i in range(3)]

    with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-key", "CLAUDE_SCORING_MODEL": "claude-haiku-4-5"}):
        with patch("anthropic.AsyncAnthropic") as mock_cls:
            mock_instance = AsyncMock()
            mock_instance.messages.create = AsyncMock(
                side_effect=anthropic.APIConnectionError(request=MagicMock())
            )
            mock_cls.return_value = mock_instance
            result = await score_jobs(jobs)

    assert len(result) == 3
    assert all(j.relevance_score == 0.5 for j in result)


@pytest.mark.asyncio
async def test_scoring_skipped_when_no_api_key_returns_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    # Job created with default score of 0.5 — skipping scoring returns it unchanged
    job = make_job(relevance_score=0.5)
    result = await score_jobs([job])
    assert result[0].relevance_score == 0.5


@pytest.mark.asyncio
async def test_scoring_skipped_for_placeholder_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """ILS-038: an unedited .env.example placeholder for ANTHROPIC_API_KEY is now treated the
    same as an unset key — scoring is skipped before ever constructing the Anthropic client,
    rather than attempting a real API call that would fail with a 401. Asserting on the final
    relevance_score alone is not sufficient here: the existing API-error fallback already
    produces the same 0.5 score for a real failed call, which would mask a missing guard. The
    real proof is that anthropic.AsyncAnthropic is never even instantiated."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "your_key_here")
    job = make_job(relevance_score=0.5)
    with patch("anthropic.AsyncAnthropic") as mock_cls:
        result = await score_jobs([job])
    mock_cls.assert_not_called()
    assert result[0].relevance_score == 0.5


# ── ILS-014: score-gating (only new jobs scored) ─────────────────────────

@pytest.mark.asyncio
async def test_run_skips_scoring_for_existing_jobs() -> None:
    """Jobs already in DB are not passed to score_jobs(); they retain stored score."""
    new_job = make_job(
        job_url="https://acme.com/job/new",
        title="DevOps Engineer",
        company_name="Acme",
        relevance_score=0.5,
    )
    existing_job = make_job(
        job_url="https://beta.com/job/existing",
        title="Platform Engineer",
        company_name="BetaCo",
        relevance_score=0.5,
    )

    with (
        patch("agents.enrichment_agent.get_existing_relevance_scores",
              return_value={"https://beta.com/job/existing": 0.9}),
        patch("agents.enrichment_agent.score_jobs", new_callable=AsyncMock,
              side_effect=lambda jobs: jobs) as mock_score,
        patch("agents.enrichment_agent.write_to_db", return_value=True),
        patch("agents.enrichment_agent.expire_stale_jobs", return_value=0),
    ):
        enriched, _ = await enrichment_run(
            [new_job, existing_job], run_id=1, db_path=Path("/dev/null")
        )

    scored_urls = [j.job_url for j in mock_score.call_args[0][0]]
    assert scored_urls == ["https://acme.com/job/new"]
    existing_result = next(j for j in enriched if j.job_url == "https://beta.com/job/existing")
    assert existing_result.relevance_score == pytest.approx(0.9)


@pytest.mark.asyncio
async def test_run_zero_api_calls_when_all_jobs_exist() -> None:
    """When all jobs already exist in DB, score_jobs is called with an empty list."""
    job = make_job(job_url="https://acme.com/job/1", relevance_score=0.5)

    with (
        patch("agents.enrichment_agent.get_existing_relevance_scores",
              return_value={"https://acme.com/job/1": 0.8}),
        patch("agents.enrichment_agent.score_jobs", new_callable=AsyncMock,
              return_value=[]) as mock_score,
        patch("agents.enrichment_agent.write_to_db", return_value=False),
        patch("agents.enrichment_agent.expire_stale_jobs", return_value=0),
    ):
        await enrichment_run([job], run_id=1, db_path=Path("/dev/null"))

    assert mock_score.call_args[0][0] == []


# ── ILS-020: Bug fixes from June 17th production logs ─────────────────────

def test_classify_role_devops_engineer() -> None:
    assert classify_role("Senior DevOps Engineer") == "devops_engineer"


def test_classify_role_sre() -> None:
    assert classify_role("Site Reliability Engineer") == "sre"


def test_classify_role_jira_admin() -> None:
    assert classify_role("Senior Jira Administrator") == "jira_admin"


def test_classify_role_returns_empty_for_unrecognized() -> None:
    assert classify_role("Fullstack Developer") == ""


def test_apply_seniority_blocks_senior_devops_without_role_category() -> None:
    """apply_seniority must filter 'Senior DevOps Engineer' even with empty role_category."""
    job = make_job(title="Senior DevOps Engineer", role_category="")
    assert apply_seniority(job) is None


def test_apply_seniority_passes_junior_devops_without_role_category() -> None:
    job = make_job(title="Junior DevOps Engineer", role_category="")
    result = apply_seniority(job)
    assert result is not None
    assert result.seniority == "junior"


def test_apply_seniority_sets_role_category_via_classify() -> None:
    """apply_seniority populates role_category when not pre-set."""
    job = make_job(title="DevOps Engineer", role_category="")
    result = apply_seniority(job)
    assert result is not None
    assert result.role_category == "devops_engineer"


def test_apply_seniority_senior_jira_passes_when_no_role_category() -> None:
    """Senior Jira Admin must pass: jira_admin allows senior."""
    job = make_job(title="Senior Jira Administrator", role_category="")
    result = apply_seniority(job)
    assert result is not None
    assert result.role_category == "jira_admin"
    assert result.seniority == "senior"


# ── ILS-037: scoring reliability regression guards ──────────────────────────

class _FakeAnthropicResponseContent:
    def __init__(self, text: str) -> None:
        self.text = text


class _FakeAnthropicResponse:
    def __init__(self, text: str) -> None:
        self.content = [_FakeAnthropicResponseContent(text)]


@pytest.mark.asyncio
async def test_score_jobs_sets_cache_control_ephemeral_on_system_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CLAUDE.md: prompt caching must always be set on the scoring system prompt —
    confirm the constructed API payload actually includes it."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    captured_kwargs: dict = {}

    class FakeMessages:
        async def create(self, **kwargs):
            captured_kwargs.update(kwargs)
            return _FakeAnthropicResponse(json.dumps([{"job_id": "0", "score": 0.9}]))

    class FakeClient:
        def __init__(self, api_key: str) -> None:
            self.messages = FakeMessages()

    import anthropic
    monkeypatch.setattr(anthropic, "AsyncAnthropic", FakeClient)

    jobs = [make_job(job_url="https://acme.com/job/cache-test")]
    result = await score_jobs(jobs)

    assert result[0].relevance_score == 0.9
    system_block = captured_kwargs["system"][0]
    assert system_block["cache_control"] == {"type": "ephemeral"}


@pytest.mark.asyncio
async def test_score_jobs_maps_scores_back_by_array_index(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CLAUDE.md: job_id must be the array index, not the full job URL (the
    documented fix for a real past truncation bug). Confirm a multi-job batch
    maps each score back to the correct job by index, and that a missing index
    in the response falls back gracefully (0.5) rather than silently
    misassigning another job's score."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    class FakeMessages:
        async def create(self, **kwargs):
            batch = json.loads(kwargs["messages"][0]["content"])
            assert batch[0]["job_id"] == "0"
            assert batch[1]["job_id"] == "1"
            # Response only scores index "1" — index "0" is missing entirely.
            return _FakeAnthropicResponse(json.dumps([{"job_id": "1", "score": 0.95}]))

    class FakeClient:
        def __init__(self, api_key: str) -> None:
            self.messages = FakeMessages()

    import anthropic
    monkeypatch.setattr(anthropic, "AsyncAnthropic", FakeClient)

    jobs = [
        make_job(job_url="https://acme.com/job/A", title="Job A"),
        make_job(job_url="https://acme.com/job/B", title="Job B"),
    ]
    result = await score_jobs(jobs)

    assert result[0].title == "Job A"
    assert result[0].relevance_score == 0.5  # missing index → graceful fallback, not misassigned
    assert result[1].title == "Job B"
    assert result[1].relevance_score == 0.95  # correctly mapped back by its own index


@pytest.mark.asyncio
async def test_score_jobs_logs_when_job_id_missing_from_response(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    """ILS-052: the silent per-item fallback (score_map.get(str(idx), 0.5)) previously logged
    nothing at all, unlike its sibling batch-failure paths — ILS-051's investigation couldn't
    tell post-hoc whether a stored 0.5 was a real fallback or Claude's own judgment. Confirm the
    new log line actually fires for the missing job_id, and does NOT fire for the one that scored
    successfully."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    class FakeMessages:
        async def create(self, **kwargs):
            return _FakeAnthropicResponse(json.dumps([{"job_id": "1", "score": 0.95}]))

    class FakeClient:
        def __init__(self, api_key: str) -> None:
            self.messages = FakeMessages()

    import anthropic
    monkeypatch.setattr(anthropic, "AsyncAnthropic", FakeClient)

    jobs = [
        make_job(job_url="https://acme.com/job/A", title="Job A"),
        make_job(job_url="https://acme.com/job/B", title="Job B"),
    ]
    with caplog.at_level(logging.INFO, logger="agents.enrichment_agent"):
        await score_jobs(jobs)

    fallback_logs = [r for r in caplog.records if "missing from scoring response" in r.message]
    assert len(fallback_logs) == 1
    assert "https://acme.com/job/A" in fallback_logs[0].message
    assert "https://acme.com/job/B" not in fallback_logs[0].message
