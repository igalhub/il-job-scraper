from pydantic import BaseModel, field_validator
from typing import Optional


class JobPosting(BaseModel):
    company_name: str
    title: str
    location_raw: str = ""
    city: str = ""
    region: str = "other"
    country: str = "Israel"
    work_mode: str = "Unknown"
    geo_confirmed: bool = False
    job_url: str
    source: str  # careers_page | linkedin | greenhouse | lever | alljobs | drushim
    posted_date: Optional[str] = None
    seniority: str = "unknown"
    role_category: str = ""
    relevance_score: float = 0.5
    raw_description: str = ""

    @field_validator("source")
    @classmethod
    def validate_source(cls, v: str) -> str:
        valid = {"careers_page", "linkedin", "greenhouse", "lever", "alljobs", "drushim"}
        if v not in valid:
            raise ValueError(f"source must be one of {valid}, got '{v}'")
        return v

    @field_validator("relevance_score")
    @classmethod
    def validate_score(cls, v: float) -> float:
        if not 0.0 <= v <= 1.0:
            raise ValueError(f"relevance_score must be 0.0–1.0, got {v}")
        return v

    @field_validator("region")
    @classmethod
    def validate_region(cls, v: str) -> str:
        valid = {"central", "north", "south", "other"}
        if v not in valid:
            return "other"
        return v

    @field_validator("work_mode")
    @classmethod
    def validate_work_mode(cls, v: str) -> str:
        valid = {"In Office", "Hybrid", "Remote", "Unknown"}
        if v not in valid:
            return "Unknown"
        return v


class RunSummary(BaseModel):
    started_at: str
    completed_at: str
    jobs_found: int
    jobs_new: int
    jobs_expired: int = 0
    errors: int
    status: str  # success | failed | partial
    sources: dict[str, int]
    estimated_cost: Optional[dict] = None
    degraded_companies: list[str] = []
