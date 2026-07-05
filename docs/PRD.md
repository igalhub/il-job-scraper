# PRD — IL Job Scraper

> This is the stable product-requirements framing, split out of
> `docs/SPEC.md` §1 for consistency with the docs/PRD.md +
> docs/SPEC.md + docs/TICKETS.md standard used across the rest of the
> portfolio. **`docs/SPEC.md` is this project's living doc, updated in
> the same commit as any future code change** — if the two ever
> disagree on architecture/schema/agent details, SPEC.md is
> authoritative. This file should stay stable (problem/goals rarely
> change); update both if a change here is significant enough to
> reshape the product, not just extend it.

---

## Problem statement

A job seeker targeting the Israeli Hi-Tech market must manually check
dozens of company career pages, LinkedIn, and local job boards multiple
times a week. This takes 2–3 hours/day and misses opportunities posted
between checks. This system replaces that entirely with a fully
automated, three-times-weekly pipeline.

## Goals

- Scrape **50+ Israeli Hi-Tech companies'** career pages as a
  supplementary source
- Scrape **LinkedIn** as the primary source — broad Israel-wide queries
  by role keyword (not per-company), 50 results per role
- Scrape **AllJobs.co.il**, **Drushim.co.il**, **Greenhouse**, and
  **Lever** for target roles
- Filter by geolocation: **Israel only** — tag each job `In Office`,
  `Hybrid`, or `Remote`
- Prioritize **central Israel** locations in dashboard ranking
- Deduplicate across all sources, score by relevance (Claude), and
  store results
- Track application status per job (New → Applied → Interviewing →
  Offer / Rejected)
- Surface new postings via a **Rich terminal dashboard**
- Send **Telegram notifications** — instant alert for score ≥ 0.7,
  digest at end of each run
- Run **three times a week: Sunday, Tuesday, Thursday at 08:00**

## Non-goals (v1)

Explicitly out of scope for now (see `docs/SPEC.md` §18 for the v2/v3
roadmap where several of these are planned):

- Company auto-discovery — add companies manually via
  `python main.py add-company`
- Outreach agent or LinkedIn contact scraping
- CV/resume parsing or matching
- Telegram inline buttons
- Containerization
- Web UI
- WhatsApp notifications (never — Telegram is sufficient)
- Hebrew job postings (excluded by design)
- Indeed Israel (excluded — too much LinkedIn overlap)
- Automatic job application submission (never)

## Target roles

Eight role categories (DevOps Engineer, Junior Platform Engineer, SRE,
Cloud Support Engineer, IT Operations/Infrastructure Engineer, Release
Engineer, Jira Administrator, Technical Customer Support), each with its
own keyword list and seniority filter. Full keyword lists and the
seniority-detection logic (junior/mid/senior signal words, per-category
keep/discard rules) live in `docs/SPEC.md` §1.4–1.5 since they're
tuning parameters that change more often than the product goals do.

## Job sources (v1 scope)

| Source | Strategy |
|---|---|
| Company careers pages | Playwright → httpx+BS4 → Firecrawl MCP → skip |
| LinkedIn | Apify Actor, 8 role-keyword queries Israel-wide, filtered by company name post-fetch |
| AllJobs.co.il / Drushim.co.il | httpx + BeautifulSoup → Playwright → skip |
| Greenhouse / Lever | httpx + JSON parse (no HTML parsing needed) |

Querying LinkedIn by role keyword across all of Israel (8 queries total)
rather than per-company (~400 queries/day) is a deliberate cost decision
— roughly a 98% reduction in Apify usage for the same coverage.

## Success metrics

- < 5% missed postings vs. manual check (weekly spot-check)
- LinkedIn results constitute the majority of total jobs found per run
- < 5 min full pipeline runtime for 50 companies across all sources
- Zero duplicate jobs shown across sources and runs
- 100% of jobs tagged with `work_mode` and `city`
- Telegram alert delivered within 2 min of a ≥ 0.7 score job being found
- Zero unhandled pipeline crashes — all failures caught and notified via
  Telegram
- Stale jobs (not seen in 3+ consecutive runs) auto-expired within one
  week
