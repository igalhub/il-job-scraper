"""
Geo resolution tests matching the brief's test spec exactly.
"""
from datetime import datetime, timedelta, timezone

import pytest
from agents.enrichment_agent import compute_rank_score, resolve_geo
from storage.models import JobPosting


def make_job(**kwargs) -> JobPosting:
    defaults = dict(
        company_name="Acme",
        title="DevOps Engineer",
        job_url="https://acme.com/job/1",
        source="careers_page",
        role_category="devops_engineer",
    )
    defaults.update(kwargs)
    return JobPosting(**defaults)


def test_city_alias_tel_aviv_yafo() -> None:
    job = make_job(location_raw="Tel Aviv-Yafo", city="")
    result = resolve_geo(job)
    assert result is not None
    assert result.city == "Tel Aviv"
    assert result.region == "central"


def test_region_central_herzliya() -> None:
    job = make_job(location_raw="Herzliya", city="")
    result = resolve_geo(job)
    assert result is not None
    assert result.region == "central"


def test_region_north_haifa() -> None:
    job = make_job(location_raw="Haifa", city="")
    result = resolve_geo(job)
    assert result is not None
    assert result.region == "north"


def test_non_israel_discarded() -> None:
    job = make_job(location_raw="London, UK", city="", work_mode="In Office")
    result = resolve_geo(job)
    assert result is None


def test_remote_no_city_kept() -> None:
    job = make_job(location_raw="", city="", work_mode="Unknown",
                   raw_description="fully remote position, work from home")
    result = resolve_geo(job)
    assert result is not None
    assert result.work_mode == "Remote"


def test_work_mode_linkedin_field_preserved() -> None:
    """LinkedIn structured work_mode field is preserved as-is."""
    job = make_job(location_raw="Tel Aviv", work_mode="Remote")
    result = resolve_geo(job)
    assert result is not None
    assert result.work_mode == "Remote"


def test_work_mode_keyword_hybrid() -> None:
    job = make_job(location_raw="Tel Aviv", work_mode="Unknown",
                   raw_description="hybrid work model 3 days per week")
    result = resolve_geo(job)
    assert result is not None
    assert result.work_mode == "Hybrid"


def test_region_south_beer_sheva() -> None:
    job = make_job(location_raw="Beer Sheva", city="")
    result = resolve_geo(job)
    assert result is not None
    assert result.region == "south"


def test_geo_confirmed_set_when_city_found() -> None:
    job = make_job(location_raw="Tel Aviv", city="")
    result = resolve_geo(job)
    assert result is not None
    assert result.geo_confirmed is True


def test_raanana_is_central() -> None:
    job = make_job(location_raw="Ra'anana", city="")
    result = resolve_geo(job)
    assert result is not None
    assert result.region == "central"


def test_rank_score_central_boost() -> None:
    today = datetime.now(timezone.utc).isoformat()
    central = make_job(region="central", relevance_score=0.8, posted_date=today,
                       job_url="https://acme.com/job/central")
    other = make_job(region="north", relevance_score=0.8, posted_date=today,
                     job_url="https://acme.com/job/north")
    assert compute_rank_score(central) > compute_rank_score(other)


def test_rank_score_recency_decay() -> None:
    today = datetime.now(timezone.utc).isoformat()
    old = (datetime.now(timezone.utc) - timedelta(days=14)).isoformat()
    fresh = make_job(region="north", relevance_score=0.8, posted_date=today,
                     job_url="https://acme.com/job/fresh")
    stale = make_job(region="north", relevance_score=0.8, posted_date=old,
                     job_url="https://acme.com/job/stale")
    assert compute_rank_score(fresh) > compute_rank_score(stale)
