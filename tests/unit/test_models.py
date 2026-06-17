import pytest
from pydantic import ValidationError

from storage.models import JobPosting, RunSummary


def test_job_posting_defaults() -> None:
    job = JobPosting(company_name="Acme", title="DevOps", job_url="https://x.com/1", source="careers_page")
    assert job.region == "other"
    assert job.work_mode == "Unknown"
    assert job.seniority == "unknown"
    assert job.relevance_score == 0.5
    assert job.country == "Israel"


def test_job_posting_invalid_source() -> None:
    with pytest.raises(ValidationError):
        JobPosting(company_name="X", title="T", job_url="https://x.com/1", source="invalid_source")


def test_job_posting_score_out_of_range() -> None:
    with pytest.raises(ValidationError):
        JobPosting(company_name="X", title="T", job_url="https://x.com/1", source="linkedin", relevance_score=1.5)


def test_job_posting_invalid_region_coerced() -> None:
    job = JobPosting(company_name="X", title="T", job_url="https://x.com/1", source="linkedin", region="mars")
    assert job.region == "other"


def test_job_posting_invalid_work_mode_coerced() -> None:
    job = JobPosting(company_name="X", title="T", job_url="https://x.com/1", source="linkedin", work_mode="Nope")
    assert job.work_mode == "Unknown"


def test_job_posting_valid_sources() -> None:
    for source in ("careers_page", "linkedin", "greenhouse", "lever", "alljobs", "drushim"):
        job = JobPosting(company_name="X", title="T", job_url=f"https://x.com/{source}", source=source)
        assert job.source == source


def test_run_summary_basic() -> None:
    rs = RunSummary(
        started_at="2026-06-17T08:00:00Z",
        completed_at="2026-06-17T08:04:00Z",
        jobs_found=100,
        jobs_new=20,
        errors=0,
        status="success",
        sources={"linkedin": 40, "alljobs": 20},
    )
    assert rs.jobs_expired == 0
    assert rs.estimated_cost is None
