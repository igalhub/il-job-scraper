"""
ATS Probe — reusable tool packaging ILS-047's manually-verified methodology (ADR-001 / ILS-050).

Read-only: probes Greenhouse/Lever/Ashby's public APIs for a company's ATS board using multiple
slug-guess variants, with a two-way authenticity check before trusting a hit — cross-check the
response's own company-identifying field (Greenhouse's `company_name`, or the hosted page's
<title> for Lever/Ashby, which don't expose one), and a one-time sanity check per platform that a
deliberately fake slug genuinely fails to resolve as a real board.

Never writes to config/companies.yaml. This module only reports candidates — a human confirms
before any config change (ADR-001's explicit false-positive-risk constraint: company-name-to-slug
matching is not fully deterministic).
"""
import logging
import re
from dataclasses import dataclass

import httpx
from thefuzz import fuzz

logger = logging.getLogger(__name__)

GREENHOUSE_API = "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
LEVER_API = "https://api.lever.co/v0/postings/{slug}?mode=json"
LEVER_PAGE = "https://jobs.lever.co/{slug}"
ASHBY_API = "https://api.ashbyhq.com/posting-api/job-board/{slug}"
ASHBY_PAGE = "https://jobs.ashbyhq.com/{slug}"

# Deliberately fake — used once per probe run to sanity-check that each platform genuinely
# rejects a nonexistent slug, rather than trusting a 200 status blindly (ILS-047's precedent).
FAKE_SLUG = "definitely-not-a-real-company-xyz123"

_NAME_MATCH_THRESHOLD = 60  # fuzz.partial_ratio: company name vs. company_name field / page title

_COMMON_SUFFIXES = {
    "labs", "systems", "technologies", "security", "networks",
    "industries", "inc", "ltd", "software",
}


def generate_slug_variants(company: dict) -> list[str]:
    """Generate slug guesses for a company, most-likely-correct first:
    raw linkedin_slug, hyphen-stripped, lowercase-no-spaces (from company name),
    first-word-only, common-suffix-stripped (e.g. "Redis Labs" -> "redis").
    Pure function — no network calls — so it's independently unit-testable.
    """
    name = company.get("name", "") or ""
    linkedin_slug = company.get("linkedin_slug", "") or ""
    variants: list[str] = []

    def add(v: str) -> None:
        v = v.strip().lower()
        if v and v not in variants:
            variants.append(v)

    add(linkedin_slug)
    add(linkedin_slug.replace("-", ""))

    name_no_space = re.sub(r"[^a-z0-9.]", "", name.lower())
    add(name_no_space)

    words = name.split()
    if words:
        add(words[0])

    if len(words) > 1 and words[-1].lower() in _COMMON_SUFFIXES:
        add("".join(words[:-1]))

    return variants


def _name_matches(company_name: str, candidate_text: str) -> bool:
    if not candidate_text:
        return False
    return fuzz.partial_ratio(company_name.lower(), candidate_text.lower()) >= _NAME_MATCH_THRESHOLD


def _extract_title(html: str) -> str:
    m = re.search(r"<title>([^<]*)</title>", html)
    return m.group(1) if m else ""


@dataclass
class ProbeHit:
    platform: str  # "greenhouse" | "lever" | "ashby"
    slug: str
    confidence: str  # "confirmed" | "unverified" — see module docstring
    note: str = ""


async def sanity_check_fake_slug_rejected() -> dict[str, bool]:
    """One-time-per-run check: confirm a deliberately fake slug is genuinely rejected by each
    platform's *existence* signal (the API, not the hosted page — Ashby's hosted page returns
    200 with a generic fallback shell for any slug, real or fake, so it cannot signal existence
    on its own; see probe_ashby). Returns {platform: True-if-rejected-as-expected}.
    """
    results = {}
    async with httpx.AsyncClient(timeout=10) as client:
        for platform, url in (
            ("greenhouse", GREENHOUSE_API),
            ("lever", LEVER_API),
            ("ashby", ASHBY_API),
        ):
            try:
                resp = await client.get(url.format(slug=FAKE_SLUG), follow_redirects=True)
                results[platform] = resp.status_code == 404
            except httpx.RequestError:
                results[platform] = False
    return results


async def probe_greenhouse(client: httpx.AsyncClient, company_name: str, slug: str) -> ProbeHit | None:
    try:
        resp = await client.get(GREENHOUSE_API.format(slug=slug), follow_redirects=True)
    except httpx.RequestError:
        return None
    if resp.status_code != 200:
        return None
    try:
        data = resp.json()
    except ValueError:
        return None

    jobs = data.get("jobs", [])
    if not jobs:
        return ProbeHit(
            "greenhouse", slug, "unverified",
            "200 OK but 0 current postings — company_name could not be cross-checked",
        )

    reported_name = jobs[0].get("company_name", "")
    if _name_matches(company_name, reported_name):
        return ProbeHit("greenhouse", slug, "confirmed", f"company_name field: {reported_name!r}")
    return None


async def probe_lever(client: httpx.AsyncClient, company_name: str, slug: str) -> ProbeHit | None:
    try:
        resp = await client.get(LEVER_API.format(slug=slug), follow_redirects=True)
    except httpx.RequestError:
        return None
    if resp.status_code != 200:
        return None
    try:
        data = resp.json()
    except ValueError:
        return None
    if not isinstance(data, list) or not data:
        return None

    # Lever's postings payload has no company-identifying field — cross-check via the hosted
    # page's <title>, which is server-rendered per-slug (confirmed live: jobs.lever.co/cloudinary
    # -> "<title>Cloudinary</title>"; a fake slug 404s on this page, unlike Ashby's page).
    try:
        page_resp = await client.get(LEVER_PAGE.format(slug=slug), follow_redirects=True)
    except httpx.RequestError:
        return ProbeHit("lever", slug, "unverified", "API returned postings but page cross-check failed to load")
    if page_resp.status_code != 200:
        return ProbeHit("lever", slug, "unverified", "API returned postings but hosted page didn't resolve")

    title = _extract_title(page_resp.text)
    if _name_matches(company_name, title):
        return ProbeHit("lever", slug, "confirmed", f"hosted page title: {title!r}")
    return ProbeHit("lever", slug, "unverified", f"API returned postings, page title didn't match: {title!r}")


async def probe_ashby(client: httpx.AsyncClient, company_name: str, slug: str) -> ProbeHit | None:
    try:
        resp = await client.get(ASHBY_API.format(slug=slug), follow_redirects=True)
    except httpx.RequestError:
        return None
    if resp.status_code != 200:
        return None

    # Ashby's hosted page (jobs.ashbyhq.com/{slug}) returns 200 with a generic "Jobs" title
    # shell for ANY slug, real or fake — confirmed live, so it cannot signal existence on its
    # own. The API's own 404 (checked above) is the real existence signal; the page title here
    # is only used as a secondary cross-check that this isn't the generic fallback shell.
    try:
        page_resp = await client.get(ASHBY_PAGE.format(slug=slug), follow_redirects=True)
    except httpx.RequestError:
        return ProbeHit("ashby", slug, "unverified", "API resolved but page cross-check failed to load")

    title = _extract_title(page_resp.text)
    if title.strip().lower() == "jobs":
        return ProbeHit("ashby", slug, "unverified", "API resolved but page shows the generic fallback title")
    if _name_matches(company_name, title):
        return ProbeHit("ashby", slug, "confirmed", f"hosted page title: {title!r}")
    return ProbeHit("ashby", slug, "unverified", f"API resolved, page title didn't match: {title!r}")


async def probe_company(client: httpx.AsyncClient, company: dict) -> dict[str, ProbeHit | None]:
    """Probe one company against all 3 platforms across all slug variants.
    Returns the best hit per platform (first "confirmed" wins; else first "unverified"; else None).
    """
    name = company.get("name", "")
    variants = generate_slug_variants(company)
    best: dict[str, ProbeHit | None] = {"greenhouse": None, "lever": None, "ashby": None}

    for slug in variants:
        for platform, probe_fn in (
            ("greenhouse", probe_greenhouse),
            ("lever", probe_lever),
            ("ashby", probe_ashby),
        ):
            if best[platform] is not None and best[platform].confidence == "confirmed":
                continue
            hit = await probe_fn(client, name, slug)
            if hit is None:
                continue
            if best[platform] is None or (hit.confidence == "confirmed" and best[platform].confidence != "confirmed"):
                best[platform] = hit

    return best
