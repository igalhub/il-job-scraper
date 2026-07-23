# IL Job Scraper — Claude Code Context

Fully built and deployed. Three-times-weekly pipeline (Sun/Tue/Thu 08:00) scraping LinkedIn,
company careers pages, Greenhouse, and Lever for Israeli Hi-Tech jobs. (A pair of scrapers for
two other Israeli job boards were implemented but never wired into a real run — retired entirely
in ILS-040, 2026-07-23; see `docs/SPEC.md` §5.4.)

## Repo

Remote: git@github.com:igalhub/il-job-scraper.git  
Branch: main  
Linux user: igalv  
DB: data/il-job-scraper.db  

## Change Process

1. `git checkout -b feature/<name>` or `fix/<name>`
2. Make changes + write/update tests
3. `pytest tests/ -v --tb=short` — all tests must pass (see `docs/SPEC.md`'s header for current count)
4. `git add -p && git commit`
5. `git checkout main && git merge --no-ff feature/<name>`
6. `git push origin main`
7. Update this file and the external brief if architecture/config/behaviour changed

Planned improvements are tracked in `docs/TICKETS.md` — open a ticket there before starting any new feature.

**.env must never be committed.** Run `git status` before every `git add`.

## PM/Developer/QA Role Separation

Adopted 2026-07-22 (ILS-025). This section describes WHO does each part of the Change
Process above and where sign-off checkpoints sit — it does not change the mechanics
in that section.

**Role: PM** — owns `docs/TICKETS.md` and `docs/SPEC.md` (SPEC.md serves the
PRD-equivalent role for this project already). Breaks work into tickets with
acceptance criteria. Accepts/rejects completed work based on QA's report. Never
writes implementation code.

**Role: Developer** — implements one ticket at a time. Restates acceptance criteria
before starting. Writes tests alongside code, in the same pass. Commits when tests
pass. Never self-approves own work.

**Role: QA** — verifies the ticket is done by running the test suite independently
(not accepting Developer's reported pass count), actively tries to break the
implementation, reports evidence to PM, never self-closes own work. Domain-specific
addition for this project: prove a fix actually changes behavior via a before/after or
working/broken comparison (e.g. the ILS-021 control-query A/B test — same query with
and without the fix, confirming the difference is real), and mutation-test
safety-critical new tests (temporarily break the underlying fix, confirm the relevant
tests fail with a clear message, restore, confirm green again — as done for ILS-021
and ILS-027), using real data where feasible (live JD text, real DB records) rather
than synthetic-only examples.

State the active role explicitly at the start of each response — never blend roles in
a single turn. Finish one role's task, hand off explicitly, then switch.

**Cadence:** one ticket at a time, always — never run straight through the backlog
unsupervised. Ticket review before implementation starts is the highest-leverage
checkpoint, and the one place human judgment is irreplaceable.

**Per-ticket checklist:**
- [ ] Ticket reviewed before implementation starts
- [ ] Actual source read, not just a summary of it
- [ ] Tests run independently, not just reported pass count accepted
- [ ] Safety-critical tests mutation-tested
- [ ] `git status`/`git diff` checked before trusting any state claim
- [ ] No secret-bearing file in the staged commit
- [ ] Committed immediately after approval, before the next ticket starts
- [ ] Test count (`docs/SPEC.md`'s header — this project's established single
      location, do NOT also add a second count to this file) updated after QA signs off

**Scoped QA-pass requirement.** Tickets requiring a real, explicitly-declared QA phase
(role-switch, not blended into Dev's own report) via `/qa-gate` before reporting to
PM/ship-gate:
- Anything writing to the DB (`storage/db.py` changes, schema changes, new write paths)
- Anything touching idempotency/dedup logic (the `job_url` `INSERT OR IGNORE` pattern,
  source-priority merges, the `migrate-linkedin-urls`-style score-merge-via-`max()`
  pattern)
- Any one-shot batch/migration/backfill operation
- Anything affecting the CV Tailor's file-generation output
- Anything the ticket's own author isn't confident falls outside this list — default
  to requiring the QA phase when in doubt, not skipping it

Tickets where Developer's rigorous self-verification stands in for a separate QA phase:
- Config-only changes (e.g. ILS-021's URL quoting)
- Documentation-only changes
- Pure-function changes with clean, direct unit test coverage (e.g. ILS-027's cost
  formula) — but still held to the same rigor bar as a declared QA phase:
  mutation-tested, not just "tests pass"

**How this composes with Cowork's own review** — two distinct layers, not redundant.
For in-scope tickets: Dev implements → explicit QA role-switch inside the same Claude
Code session (adversarial, via `/qa-gate`, reports ACCEPT/REJECT-style findings) → PM
decision → THEN Cowork's outer ship-gate review happens on top, same as every ticket
today. For out-of-scope tickets: Dev's self-verification substitutes for the internal
QA phase, but Cowork's outer ship-gate review still happens unchanged either way.

**Cowork's outer-loop role** (additive, not a replacement for the above). This project
has operated across multiple long-running Cowork↔Claude Code handoff sessions, unlike
simpler single-continuous-session sibling projects. Cowork plays an outer-loop role on
top of everything above — performed on the user's behalf across sessions: scopes/opens
tickets, holds cross-session continuity, performs the final plan-gate/ship-gate
confirmation. The PM/Developer/QA cycle above still runs inside each Claude Code
session/ticket exactly as described — this layer wraps it, does not replace it.

**Never-delegate rule.** The final pre-publish security audit (git history blob scan,
full clean-clone smoke test) is the human's alone — the same process that might have
introduced a problem is poorly positioned to catch it. Already established practice on
this project (ILS-017, marked "performed by the user, not Claude" in `docs/TICKETS.md`) —
stated explicitly here for any future public-facing change.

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

**Source priority** — `linkedin > careers_page > greenhouse > lever` by default; for companies
with a configured `greenhouse_slug`/`lever_slug`, `linkedin > greenhouse > lever > careers_page`
instead (ILS-049 — the confirmed ATS board outranks generic scraping for those companies only).
Apply on dedup conflict. See `agents/enrichment_agent.py`'s `_source_priority()`.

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
read back by `get_active_companies()`, `careers_agent.py`'s eligibility filter, or
`python main.py list-companies` — do not assume writing to them (including via `set-scraper`,
which only annotates the DB for record-keeping) changes what actually gets scraped. This is a
deliberate design decision (ILS-030, 2026-07-23), not an open question — automatic wiring was
rejected because `reset_company_failures()` self-heals the counter on any successful scrape, but
an auto-flipped-and-skipped company would have no path back to a reset. Instead,
`consecutive_failures >= 3` is surfaced directly in the Telegram digest (`RunSummary
.degraded_companies`, `notifications/telegram.py::send_digest()`) so the signal can't sit
unnoticed the way it did before ILS-028 caught it.

**`.env` values must never be left as unedited copies of `.env.example`'s placeholder text** —
a placeholder like `your_key_here` (or worse, one with a trailing inline comment) passes any
`bool()`/truthiness "is this configured" check and fails silently or confusingly downstream,
rather than cleanly signaling "not configured." Concrete incident: ILS-033 (2026-07-22) —
`.env`'s `FIRECRAWL_API_KEY` was left as the literal `your_key_here   # optional — leave
blank...` placeholder; `is_available()`'s truthiness check passed it as configured, and the
em-dash embedded in the trailing comment crashed `httpx`'s ASCII header encoding on every
Firecrawl call, in production, for every scheduled run — never once actually reaching
Firecrawl's servers. **Generalized and closed for 3 known call sites in ILS-038** via
`config/validation.py::is_placeholder_value()` (exact-match only against known `.env.example`
placeholder strings) — `mcp/firecrawl.py::is_available()`, `startup_check.py::_check_env_vars()`,
and `agents/enrichment_agent.py`'s `ANTHROPIC_API_KEY` read now all route through it. Known scope
boundary: exact-match does not catch a placeholder with a trailing comment appended (the literal
shape above) — a deliberate trade-off for zero false-positive risk on real keys, not an oversight.

**`python main.py run --company "<name>"` only exercises the careers_page agent** — it does NOT
touch LinkedIn or Greenhouse/Lever regardless of what's configured for that company.
`agents/orchestrator.py`'s linkedin and boards branches both gate on `if not single_company`, so a
company's `greenhouse_slug`/`lever_slug` is silently never read during a `--company` run. Confirmed
both by code and empirically (ILS-046, 2026-07-23): SimilarWeb has had a working `greenhouse_slug`
since ILS-034 and has zero `greenhouse`-source rows in the DB, ever. To verify a Greenhouse/Lever
config change, call the scraper module directly (e.g. `scrapers/greenhouse.py::scrape()`) or use
`python main.py run --agent boards` without `--company`.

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
| Placeholder-value detection (env var / API key checks) | `config/validation.py` |
| ATS-board probe tool (Greenhouse/Lever/Ashby discovery, read-only) | `scrapers/ats_probe.py`, CLI: `python main.py probe-ats --company "<name>"` / `--all-unconfigured` |
| Systemd units | `systemd/` (username: igalv) |

## Approval Rules (summary — full list in .claude/settings.json)

Auto-approved: `git *`, `uv *`, `pytest *`, `playwright install*`, `python main.py init`,
`python main.py run --dry-run*`, `python main.py run --company *`, `python main.py run --agent *`,
`python main.py verify-*`, `python main.py telegram --test`, `python main.py dashboard*`,
`python main.py stats*`, `python main.py diff`, `python main.py backup`, `python main.py cleanup*`,
`python main.py list-companies`, `python main.py probe-ats*` (read-only 3rd-party API calls, no
config writes — same category as `verify-*`), `npx *`

Pause for confirmation: `python main.py run` (bare — hits Apify + Claude API, costs money),
`python main.py run --dashboard`, `systemctl start*`/`restart*` and `systemctl --user
start*`/`restart*` (this project's real service is a user-level unit, started via
`systemctl --user start il-job-scraper.service` — no `sudo` involved; an incident on
2026-07-22 confirmed the old `sudo systemctl *`-only wording left this non-sudo form
unguarded and let a stray command trigger a real production run)

Hard-denied: `rm -rf *`, `pip install*`, `npm install -g*`, `curl * | *`, `wget * | *`
