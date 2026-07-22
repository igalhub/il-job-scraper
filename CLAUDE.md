# IL Job Scraper — Claude Code Context

Fully built and deployed. Three-times-weekly pipeline (Sun/Tue/Thu 08:00) scraping LinkedIn,
company careers pages, AllJobs, Drushim, Greenhouse, and Lever for Israeli Hi-Tech jobs.

## Repo

Remote: git@github.com:igalhub/il-job-scraper.git  
Branch: main  
Linux user: igalv  
DB: data/il-job-scraper.db  

## Change Process

1. `git checkout -b feature/<name>` or `fix/<name>`
2. Make changes + write/update tests
3. `pytest tests/ -v --tb=short` — all 280 tests must pass
4. `git add -p && git commit`
5. `git checkout main && git merge --no-ff feature/<name>`
6. `git push origin main`
7. Update this file and the external brief if architecture/config/behaviour changed

Planned improvements are tracked in `docs/TICKETS.md` — open a ticket there before starting any new feature.
No PM/Developer/QA role separation; this project uses direct branch-based development.

**.env must never be committed.** Run `git status` before every `git add`.

## Critical Implementation Rules

**Apify actor input** — uses `urls` (plain string array), NOT `searchUrls: [{url: ...}]`.
Wrong schema silently returns 0 results.

**Apify geoid bug (April 2026)** — the actor's geoid location filter is broken; returns global
results. Always use pre-built URLs from `config/linkedin_urls.yaml` with `location=Israel`
encoded directly.

**Scoring payload** — `job_id` must be the array index (e.g. `"0"`, `"1"`), NOT the full job URL.
Long URLs inflate the token count and truncate the response before the closing `]`.

**max_tokens** — read from `config/settings.yaml` under `scoring: max_tokens` (currently 1024).
Never hardcode. 500 is too small for 20-job batches and causes truncation.

**Only score new jobs** — never re-score jobs already in the DB. Check `is_new = 1` before
calling the Claude API. Reduces cost ~80% after the first run.

**Prompt caching** — always set `cache_control: {"type": "ephemeral"}` on the scoring system
prompt. Do not skip.

**seed_companies** — call `seed_companies(load_companies(), db_path)` at the top of
`orchestrator.run()` before any agents run. Without it `company_id` is always NULL.

**Seniority filter is hard** — discard non-matching jobs before DB write; never store them.

**Source priority** — `linkedin > careers_page > greenhouse > lever > alljobs > drushim`.
Apply on dedup conflict.

**Idempotent writes** — `INSERT OR IGNORE` on `job_url`. Re-running never duplicates.

**SQLite lock** — retry 5× with 500 ms backoff before logging and continuing.

**No Hebrew titles** — skip any job whose title is entirely Hebrew characters.

**Never hardcode API keys** — always from `.env` via `python-dotenv`.

**linkedin_only companies** — careers agent must skip them; check `scraper` field in
`config/companies.yaml` before dispatching.

**LinkedIn NOT-keyword exclusions must be quoted** (`NOT "Senior"`, not `NOT Senior`) or they
are silently no-ops. Live-verified (ILS-021, 2026-07-22): a bare `NOT Senior` query returned
the identical result count and the identical "Senior"-titled posting as the same query with no
NOT clause at all — LinkedIn's job search silently ignores unquoted NOT terms. Quoting each
term restores real exclusion. See `config/linkedin_urls.yaml`'s header comment for the full
verification detail.

**`config/companies.yaml`, not the DB, is the sole source of truth for scraper eligibility** —
confirmed by tracing `orchestrator.run()` → `get_active_companies()` → `load_companies()`
(`config/loader.py:27-28`), which reads YAML only. The DB's `scraper`/`consecutive_failures`
columns are recorded by `increment_company_failures()`/`reset_company_failures()` but are NOT
currently read back by `get_active_companies()`, `careers_agent.py`'s eligibility filter, or
`python main.py list-companies` — do not assume writing to them (including via `set-scraper`,
which only updates the DB) changes what actually gets scraped. See ILS-030 (docs/TICKETS.md)
for the open, undecided design question of whether to wire this up or retire it.

## Key File Locations

| What | Where |
|------|-------|
| Scoring config (model, max_tokens, batch_size) | `config/settings.yaml` → `scoring:` block |
| LinkedIn search URLs | `config/linkedin_urls.yaml` |
| Company list + scraper flags | `config/companies.yaml` |
| Role keywords + seniority rules + geo config | `config/roles.yaml` |
| DB schema + CRUD | `storage/db.py` |
| Enrichment pipeline | `agents/enrichment_agent.py` |
| Orchestrator | `agents/orchestrator.py` |
| Systemd units | `systemd/` (username: igalv) |

## Approval Rules (summary — full list in .claude/settings.json)

Auto-approved: `git *`, `uv *`, `pytest *`, `playwright install*`, `python main.py run --dry-run*`,
`python main.py run --company *`, `python main.py run --agent *`, `python main.py verify-*`,
`python main.py telegram --test`, `python main.py dashboard*`, `python main.py stats*`,
`python main.py diff`, `python main.py backup`, `python main.py cleanup*`, `npx *`

Pause for confirmation: `python main.py run` (bare — hits Apify + Claude API, costs money),
`python main.py run --dashboard`, `sudo systemctl *`

Hard-denied: `rm -rf *`, `pip install*`, `npm install -g*`, `curl * | *`
