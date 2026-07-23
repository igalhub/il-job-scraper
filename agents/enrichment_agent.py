"""
Enrichment Agent — Step 4 of the pipeline.
Steps: dedup → geo-resolve → seniority filter → score (new-only) → rank → DB write → expiry.
"""
import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from thefuzz import fuzz

from config.loader import load_companies, load_roles, load_settings
from config.validation import is_placeholder_value
from storage.db import DB_PATH, expire_stale_jobs, get_company_id, get_existing_relevance_scores, upsert_job
from storage.models import JobPosting

logger = logging.getLogger(__name__)

SOURCE_PRIORITY = {
    "linkedin": 0,
    "careers_page": 1,
    "greenhouse": 2,
    "lever": 3,
}

# For companies with a confirmed ATS board (greenhouse_slug/lever_slug configured), the ATS
# board is more reliable than generic careers_page scraping — ILS-047 quantified this (careers_page
# is the source of every precision bug this session; Taboola's careers_page scrape was 100% garbage
# while its unused Greenhouse board had 86 real jobs). See ADR-001. This table is used instead of
# SOURCE_PRIORITY only for companies with a configured slug; companies without one keep the legacy
# order (careers_page remains their only real source, so this has no practical effect there).
ATS_SOURCE_PRIORITY = {
    "linkedin": 0,
    "greenhouse": 1,
    "lever": 2,
    "careers_page": 3,
}


def _ats_configured_companies() -> set[str]:
    """Names of companies with a configured greenhouse_slug or lever_slug."""
    return {
        c["name"] for c in load_companies()
        if c.get("greenhouse_slug") or c.get("lever_slug")
    }


def _source_priority(source: str, company_name: str, ats_companies: set[str]) -> int:
    table = ATS_SOURCE_PRIORITY if company_name in ats_companies else SOURCE_PRIORITY
    return table.get(source, 99)

SCORING_SYSTEM_PROMPT = """You are a job relevance scorer for a job seeker in Israel with this profile:
- 15+ years experience in QA engineering, Atlassian administration (Jira/Confluence), and DevOps-adjacent work
- Strong: Linux, Git, Docker, CI/CD pipelines, Jira administration, test automation
- Targeting: DevOps Engineer (junior/mid), Platform Engineer (junior/mid), SRE (junior/mid),
  Cloud Support Engineer, IT Operations, Release Engineer, Jira Administrator (senior), Technical Support Engineer
- Location: Israel, prefers central region
- Seeking permanent employment only

Score each job 0.0–1.0 based on fit. Rules:
- 0.9–1.0: near-perfect match to role category AND seniority AND tech stack
- 0.7–0.89: good match, minor gaps (one missing technology, slightly off seniority)
- 0.5–0.69: partial match (right domain but wrong level, or adjacent role)
- 0.3–0.49: weak match (tangentially related)
- 0.0–0.29: poor match or clearly outside target roles

Penalise: roles requiring 5+ years for junior/mid targets, pure management roles, sales engineering, non-Israeli locations.
Boost: roles mentioning Linux, Docker, Kubernetes, CI/CD, Jenkins, GitHub Actions, Jira, Atlassian, Python, Bash, AWS, Azure.

Return ONLY a JSON array, no preamble, no markdown:
[{"job_id": "...", "score": 0.85}, ...]"""


# ── Step 1: Deduplication ─────────────────────────────────────────────────

def deduplicate(jobs: list[JobPosting]) -> list[JobPosting]:
    ats_companies = _ats_configured_companies()
    seen_urls: dict[str, JobPosting] = {}
    result: list[JobPosting] = []

    for job in jobs:
        url = job.job_url
        if url in seen_urls:
            existing = seen_urls[url]
            if (_source_priority(job.source, job.company_name, ats_companies)
                    < _source_priority(existing.source, existing.company_name, ats_companies)):
                seen_urls[url] = job
        else:
            seen_urls[url] = job

    # Fuzzy dedup: title+company similarity > 80% → keep higher-priority source
    # Using token_sort_ratio; threshold 80% catches abbreviations like "DevOps Eng" == "DevOps Engineer"
    unique_jobs = list(seen_urls.values())
    kept: list[JobPosting] = []
    for job in unique_jobs:
        is_dup = False
        job_key = f"{job.title} {job.company_name}".lower()
        for existing in kept:
            existing_key = f"{existing.title} {existing.company_name}".lower()
            if fuzz.token_sort_ratio(job_key, existing_key) > 80:
                if (_source_priority(job.source, job.company_name, ats_companies)
                        < _source_priority(existing.source, existing.company_name, ats_companies)):
                    kept.remove(existing)
                    kept.append(job)
                is_dup = True
                break
        if not is_dup:
            kept.append(job)

    logger.info("[enrichment] Dedup: %d → %d jobs", len(jobs), len(kept))
    return kept


# ── Step 2: Geo resolution ────────────────────────────────────────────────

def resolve_geo(job: JobPosting) -> JobPosting:
    roles_cfg = load_roles()
    geo = roles_cfg.get("geolocation", {})
    aliases: dict[str, str] = geo.get("city_aliases", {})
    central_cities: list[str] = geo.get("central_cities", [])
    work_mode_kw: dict = geo.get("work_mode_keywords", {})

    location = (job.location_raw or "").strip()
    text = f"{location} {job.raw_description[:300]}".lower()

    # Work mode from structured LinkedIn field already set — only infer from text if Unknown
    work_mode = job.work_mode
    if work_mode == "Unknown":
        if any(kw.lower() in text for kw in work_mode_kw.get("remote", [])):
            work_mode = "Remote"
        elif any(kw.lower() in text for kw in work_mode_kw.get("hybrid", [])):
            work_mode = "Hybrid"
        elif any(kw.lower() in text for kw in work_mode_kw.get("in_office", [])):
            work_mode = "In Office"

    # City resolution
    city = job.city
    if not city:
        for alias, canonical in aliases.items():
            if alias.lower() in location.lower():
                city = canonical
                break
        if not city:
            for c in central_cities:
                if c.lower() in location.lower():
                    city = c
                    break

    city = aliases.get(city, city)

    # Region
    if city in central_cities:
        region = "central"
    elif work_mode == "Remote" and not city:
        region = "other"
    elif any(n in location.lower() for n in ("haifa", "nazareth", "acre", "karmiel", "afula")):
        region = "north"
    elif any(n in location.lower() for n in ("beer sheva", "be'er sheva", "eilat", "arad", "dimona")):
        region = "south"
    else:
        region = "other"

    # Discard non-Israel jobs without Remote signal
    country = job.country or "Israel"
    non_israel_signals = ["london", "berlin", "new york", "amsterdam", "toronto", "paris"]
    if any(sig in location.lower() for sig in non_israel_signals) and work_mode != "Remote":
        return None  # type: ignore[return-value]

    return job.model_copy(update={
        "city": city,
        "region": region,
        "work_mode": work_mode,
        "country": country,
        "geo_confirmed": bool(city),
    })


# ── Step 3: Seniority detection & filter ─────────────────────────────────

def classify_role(title: str) -> str:
    """Match a job title against role keyword lists from roles.yaml.

    Returns the matching role_category key (e.g. "devops_engineer") or "" if none
    match. Used to populate role_category before seniority filtering when the field
    was not set by the upstream scraper.
    """
    roles_cfg = load_roles().get("roles", {})
    title_lower = title.lower()
    for role_key, role_data in roles_cfg.items():
        for kw in role_data.get("keywords", []):
            if kw.lower() in title_lower:
                return role_key
    return ""


# Years-of-experience phrasing, e.g. "5+ years", "minimum 5 years", "3-5 years of
# experience", "5 year's hands-on experience". Requires proximity to "experience"/"exp"
# to avoid matching unrelated year mentions (tenure claims, roadmaps, "X years ago").
# Known gaps (accepted, not fixed here — see docs/SPEC.md and TICKETS.md ILS-022):
# word-form numbers ("five years") and "years" without "experience"/"exp" nearby
# (e.g. "5 years leading platform teams") are not detected.
_YEARS_EXPERIENCE_RE = re.compile(
    r"(\d{1,2})(?:\s*[-–]\s*(\d{1,2}))?\+?\s*years?\'?’?s?\s*"
    r"(?:[a-z-]+\s+){0,3}(?:experience|exp\b)",
    re.IGNORECASE,
)

# Requirements rarely ask for more than ~20 years; higher values are almost always
# company-tenure boilerplate (e.g. "Backed by nearly 30 years of experience...").
_MAX_PLAUSIBLE_YEARS = 20


def _years_experience_bucket(text: str) -> str | None:
    best: int | None = None
    for match in _YEARS_EXPERIENCE_RE.finditer(text):
        lo = int(match.group(1))
        if lo > _MAX_PLAUSIBLE_YEARS:
            continue
        if best is None or lo > best:
            best = lo
    if best is None:
        return None
    if best >= 5:
        return "senior"
    if best >= 2:
        return "mid"
    return "junior"


def _signal_pattern(signal: str) -> re.Pattern:
    # "sr." gets an optional trailing period so both "Sr." and "Sr" match;
    # everything else (single words and multi-word phrases like "entry level")
    # gets a plain word-boundary anchor. Word boundaries stop matches *inside*
    # other words (leadership/leading/middleware) but do not disambiguate a
    # standalone word used as an ordinary verb ("you will lead the team") from
    # its use as a job-title word ("Team Lead") — that's a semantic problem,
    # not a string-matching one, and is deliberately not addressed here.
    if signal.endswith("."):
        return re.compile(r"\b" + re.escape(signal.rstrip(".")) + r"\.?\b", re.IGNORECASE)
    return re.compile(r"\b" + re.escape(signal) + r"\b", re.IGNORECASE)


def detect_seniority(title: str, description: str) -> str:
    text = f"{title} {description[:2000]}".lower()
    signals = load_roles().get("seniority_signals", {})
    junior_patterns = [_signal_pattern(s) for s in signals.get("junior", [])]
    mid_patterns = [_signal_pattern(s) for s in signals.get("mid", [])]
    senior_patterns = [_signal_pattern(s) for s in signals.get("senior", [])]
    years_bucket = _years_experience_bucket(text)

    if any(p.search(text) for p in senior_patterns) or years_bucket == "senior":
        return "senior"
    if any(p.search(text) for p in junior_patterns) or years_bucket == "junior":
        return "junior"
    if any(p.search(text) for p in mid_patterns) or years_bucket == "mid":
        return "mid"
    return "unknown"  # treated as mid for filtering


def seniority_passes(role_category: str, seniority: str) -> bool:
    roles_cfg = load_roles().get("roles", {})
    role = roles_cfg.get(role_category, {})
    allowed = role.get("seniority", ["any"])
    if "any" in allowed:
        return True
    effective = seniority if seniority != "unknown" else "mid"
    return effective in allowed


def apply_seniority(job: JobPosting) -> JobPosting | None:
    seniority = detect_seniority(job.title, job.raw_description)
    role_category = job.role_category or classify_role(job.title)
    job = job.model_copy(update={"seniority": seniority, "role_category": role_category})
    if role_category and not seniority_passes(role_category, seniority):
        return None
    return job


# ── Step 4: Relevance scoring (Sonnet) ───────────────────────────────────

async def score_jobs(jobs: list[JobPosting]) -> list[JobPosting]:
    """Score only new jobs in batches of 20. Falls back to 0.5 on any API failure."""
    if not jobs:
        return []
    try:
        import anthropic
    except ImportError:
        logger.warning("[enrichment] anthropic package not available — using default scores")
        return jobs

    api_key = os.getenv("ANTHROPIC_API_KEY")
    if is_placeholder_value(api_key):
        logger.warning("[enrichment] ANTHROPIC_API_KEY not set — using default scores")
        return jobs

    settings_model = load_settings().get("scoring", {}).get("model", "claude-sonnet-4-6")
    model = os.getenv("CLAUDE_SCORING_MODEL", settings_model)
    client = anthropic.AsyncAnthropic(api_key=api_key)
    settings = load_settings()
    scoring_cfg = settings.get("scoring", {})
    batch_size = scoring_cfg.get("batch_size", 20)
    max_tokens = scoring_cfg.get("max_tokens", 1024)

    scored: list[JobPosting] = []
    for i in range(0, len(jobs), batch_size):
        batch = jobs[i: i + batch_size]
        batch_input = [
            {
                "job_id": str(idx),
                "title": j.title,
                "company": j.company_name,
                "location": j.location_raw,
                "description": j.raw_description[:500],
            }
            for idx, j in enumerate(batch)
        ]
        try:
            resp = await client.messages.create(
                model=model,
                max_tokens=max_tokens,
                system=[
                    {
                        "type": "text",
                        "text": SCORING_SYSTEM_PROMPT,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                messages=[{"role": "user", "content": json.dumps(batch_input)}],
            )
            raw = resp.content[0].text.strip()
            # Extract the JSON array robustly — model may add preamble/postamble or code fences
            start = raw.find("[")
            end = raw.rfind("]")
            if start != -1 and end > start:
                raw = raw[start : end + 1]
            scores: list[dict] = json.loads(raw)
            score_map = {s["job_id"]: float(s["score"]) for s in scores}
            for idx, job in enumerate(batch):
                if str(idx) not in score_map:
                    logger.info(
                        "[enrichment] job_id %s missing from scoring response (batch %d) — "
                        "falling back to 0.5 for %r",
                        idx, i // batch_size, job.job_url,
                    )
                score = score_map.get(str(idx), 0.5)
                score = max(0.0, min(1.0, score))
                scored.append(job.model_copy(update={"relevance_score": score}))
        except (anthropic.APIError, anthropic.APIConnectionError, anthropic.RateLimitError) as e:
            logger.error("[enrichment] Scoring API error (batch %d): %s", i // batch_size, e)
            scored.extend(job.model_copy(update={"relevance_score": 0.5}) for job in batch)
        except (json.JSONDecodeError, KeyError, ValueError) as e:
            logger.error(
                "[enrichment] Score parse error (batch %d): %s | raw=%r",
                i // batch_size, e, raw[:200] if "raw" in dir() else "<not set>",
            )
            scored.extend(job.model_copy(update={"relevance_score": 0.5}) for job in batch)

    return scored


# ── Step 5: Rank score composite ─────────────────────────────────────────

def compute_rank_score(job: JobPosting) -> float:
    settings = load_settings().get("ranking", {})
    decay = settings.get("recency_daily_decay", 0.02)
    floor = settings.get("recency_floor", 0.5)
    boost = settings.get("central_region_boost", 1.1)

    days_old = 0
    if job.posted_date:
        try:
            posted = datetime.fromisoformat(job.posted_date.replace("Z", "+00:00"))
            if posted.tzinfo is None:
                posted = posted.replace(tzinfo=timezone.utc)
            days_old = max(0, (datetime.now(timezone.utc) - posted).days)
        except (ValueError, TypeError):
            pass

    recency_factor = max(floor, 1.0 - days_old * decay)
    region_boost = boost if job.region == "central" else 1.0
    return round(job.relevance_score * recency_factor * region_boost, 4)


# ── Step 6: DB write ──────────────────────────────────────────────────────

def write_to_db(job: JobPosting, run_id: int, db_path: Path = DB_PATH) -> bool:
    company_id = get_company_id(job.company_name, db_path)
    rank = compute_rank_score(job)
    row = {
        "company_id": company_id,
        "title": job.title,
        "normalized_title": job.title.lower().strip(),
        "role_category": job.role_category,
        "seniority": job.seniority,
        "location_raw": job.location_raw,
        "city": job.city,
        "region": job.region,
        "country": job.country,
        "work_mode": job.work_mode,
        "geo_confirmed": int(job.geo_confirmed),
        "job_url": job.job_url,
        "source": job.source,
        "posted_date": job.posted_date,
        "last_seen_run_id": run_id,
        "relevance_score": job.relevance_score,
        "rank_score": rank,
        "raw_description": job.raw_description,
    }
    return upsert_job(row, db_path)


# ── Main entry point ──────────────────────────────────────────────────────

async def run(
    jobs: list[JobPosting],
    run_id: int,
    db_path: Path = DB_PATH,
) -> tuple[list[JobPosting], int]:
    """
    Full enrichment pipeline.
    Returns (list_of_enriched_jobs, count_of_new_jobs_written).
    """
    if not jobs:
        return [], 0

    # Step 1: Dedup
    jobs = deduplicate(jobs)

    # Step 2: Geo
    geo_jobs: list[JobPosting] = []
    for job in jobs:
        resolved = resolve_geo(job)
        if resolved is not None:
            geo_jobs.append(resolved)
    logger.info("[enrichment] Geo filter: %d → %d jobs", len(jobs), len(geo_jobs))

    # Step 3: Seniority filter
    seniority_jobs: list[JobPosting] = []
    for job in geo_jobs:
        filtered = apply_seniority(job)
        if filtered is not None:
            seniority_jobs.append(filtered)
    logger.info("[enrichment] Seniority filter: %d → %d jobs", len(geo_jobs), len(seniority_jobs))

    # Step 4: Score only new jobs (not already in DB)
    existing_scores = get_existing_relevance_scores(
        [j.job_url for j in seniority_jobs], db_path
    )
    new_jobs = [j for j in seniority_jobs if j.job_url not in existing_scores]
    existing_jobs = [
        j.model_copy(update={"relevance_score": existing_scores[j.job_url]})
        for j in seniority_jobs if j.job_url in existing_scores
    ]
    logger.info(
        "[enrichment] Scoring: %d new, %d existing (skipped)", len(new_jobs), len(existing_jobs)
    )
    scored_new = await score_jobs(new_jobs)
    scored_jobs = scored_new + existing_jobs

    # Step 5 + 6: Rank + write to DB
    new_count = 0
    for job in scored_jobs:
        is_new = write_to_db(job, run_id, db_path)
        if is_new:
            new_count += 1

    # Step 6b: Expire stale jobs
    settings = load_settings()
    threshold = settings.get("expiry", {}).get("missed_runs_threshold", 3)
    expired = expire_stale_jobs(run_id, threshold=threshold, db_path=db_path)
    logger.info("[enrichment] Expired %d stale jobs", expired)

    return scored_jobs, new_count
