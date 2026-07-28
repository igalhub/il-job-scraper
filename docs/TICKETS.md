# TICKETS — IL Job Scraper

This file tracks completed work and planned improvements.
All tests must pass before any ticket is marked DONE (see `docs/SPEC.md`'s header for the
current count).

Change process: `git checkout -b feature/<name>` → implement + tests →
`pytest tests/ -v --tb=short` → merge to main → update CLAUDE.md if needed.

---

## Completed work

### ILS-001 — Foundation: scraper pipeline, DB, systemd

**Status:** DONE

Core pipeline: LinkedIn via Apify, careers pages via Playwright + httpx,
AllJobs and Drushim via scrapers, Greenhouse and Lever via APIs.
SQLite DB with idempotent writes. systemd timer (Sun/Tue/Thu 08:00).
Telegram digest notification on run completion.

### ILS-002 — Claude-based relevance scoring

**Status:** DONE

Batch scoring of new jobs via Claude API (claude-sonnet-4-6). Prompt
caching on system prompt. Score threshold filtering before digest.
Config-driven (model, max_tokens, batch_size in config/settings.yaml).

**Fixed (ILS-014):** Only new jobs are scored. `get_existing_relevance_scores()`
filters out DB-existing jobs before `score_jobs()` is called; existing scores are
retained as-is. The ~80% cost reduction on repeat runs is active.

### ILS-003 — CV Tailor (Analyser Agent)

**Status:** DONE

On-demand job fit analysis and CV tailoring. Generates tailored DOCX
resumes. DOCX is built from scratch using `Document()` (python-docx blank
document). Three template names (devops, nvidia, infosystems) select column
width dimensions only — no .docx file content is loaded. Files in
`config/cv_templates/*.docx` are required as presence sentinels (startup
exits if absent) but their content is never read. Telegram completion
notification with --open flag.

### ILS-004 — Enrichment Agent

**Status:** DONE

Post-scrape enrichment pipeline. Adds missing fields, resolves seniority,
applies geo scoring (central region boost from config/settings.yaml).
Links jobs to seeded companies via exact `company_name` match
(`get_company_id`); no active normalisation transform is applied to raw
incoming company name strings.

### ILS-005 — Job boards agent (Greenhouse + Lever)

**Status:** DONE

Dedicated agent running Greenhouse and Lever scrapers concurrently.
Greenhouse companies sourced from `config/companies.yaml`
(`greenhouse_slug`); Lever companies from `lever_slug`. One source
failing never stops the other. Source priority enforced in enrichment:
linkedin > careers_page > greenhouse > lever > alljobs > drushim.

**Note:** AllJobs and Drushim scrapers exist (`scrapers/alljobs.py`,
`scrapers/drushim.py`) and helper functions `_run_alljobs`/`_run_drushim`
are defined in `job_boards_agent.py`, but are NOT called from `run()` —
deferred pending selector verification.

### ILS-006 — Systemd fix: paths and User= removal

**Status:** DONE
**Commit:** a658577, 3187f37

Fixed two bugs in systemd/il-job-scraper.service:
1. Wrong WorkingDirectory/EnvironmentFile/ExecStart paths
   (pointed to /home/igalv/il-job-scraper instead of
   /home/igalv/claudecode/projects/il-job-scraper)
2. `User=igalv` in a user unit caused status=216/GROUP error — removed

### ILS-007 — Test suite (214 tests)

**Status:** DONE

Unit and integration tests covering: Apify client, DB CRUD, scoring,
enrichment, Telegram notifications, CV tailor, startup check, scrapers,
utils. All tests offline (no live API calls in CI).

---

### ILS-008 — Apify partial-failure notification

**Status:** DONE
**Priority:** HIGH

**Problem:** When an Apify keyword query fails (credits exhausted, API
error, timeout), `linkedin_agent.py` catches `ApifyError`, logs a
warning, and continues silently. A full pipeline failure does send a
Telegram alert (via `_send_failure_alert` in orchestrator.py), but
partial LinkedIn failures (one or more keywords fail while others
succeed) are invisible — the digest arrives with fewer jobs and no
indication why.

**Acceptance criteria:**
- [x] When one or more Apify keyword queries fail with `ApifyError`,
      a notification is sent via the configured channel (Telegram by
      default, but implementation should be channel-agnostic — route
      through a shared `send_alert()` or similar)
- [x] The notification includes: which keywords failed, the error type
      (ApifyError, timeout, HTTP status), and a count of how many
      keywords succeeded vs failed
- [x] If ALL keywords fail (e.g. credits fully exhausted), the existing
      `_send_failure_alert` path is sufficient — this ticket covers
      partial failures only
- [x] Notification is deduplicated per run — one summary alert, not one
      per failed keyword
- [x] Existing 214 tests still pass; new tests cover the partial-failure
      notification path (mocked)
- [x] No new external dependencies — use existing Telegram notification
      infrastructure

**Implementation note:** accumulate failures in a list during the
keyword loop, then send one alert after the loop if `failures` is
non-empty. Don't send per-keyword alerts.

---

### ILS-009 — Notification channel abstraction

**Status:** DONE
**Priority:** MEDIUM

**Problem:** All notifications go through `notifications/telegram.py`
directly. Adding a second channel (email, Slack, webhook) requires
touching every call site. The Apify failure alert (ILS-008) is a good
trigger to introduce a thin abstraction now rather than after more
call sites accumulate.

**Acceptance criteria:**
- [x] `notifications/` gets a unified `send_alert(message, level)` and
      `send_digest(summary)` interface
- [x] Telegram remains the default and only implementation
- [x] All existing call sites updated to use the interface
- [x] Channel selection driven by config/settings.yaml
      (e.g. `notifications: channels: [telegram]`)
- [x] Adding a second channel (e.g. email) in future requires only:
      a new implementation file + one config line — no call site changes
- [x] All 214 tests still pass; interface is tested with mocks

---

### ILS-010 — Startup check: Apify credit balance warning

**Status:** DONE
**Priority:** MEDIUM

**Problem:** `startup_check.py` verifies env vars and DB connectivity
before a run. It does not check Apify credit balance. A run that starts
with insufficient credits will silently produce zero LinkedIn results
(or trigger ILS-008 alerts mid-run if that ticket is implemented).

**Acceptance criteria:**
- [x] Startup check queries the Apify account balance API before the
      run starts
- [x] If balance is below a configurable threshold
      (config/settings.yaml: `apify: min_balance_usd: 1.0`), the run
      is aborted with a clear error and a Telegram alert
- [x] If the Apify API is unreachable, startup check logs a warning
      but does not abort (degraded mode — careers/boards scraping
      can still run)
- [x] Balance check is fast (< 2s timeout) and does not count against
      Apify usage costs
- [x] New tests cover: balance OK, balance below threshold, API
      unreachable

---

### ILS-011 — Missed-run detection

**Status:** DONE
**Priority:** MEDIUM

**Problem:** If the systemd timer fails to fire (machine off, timer
not installed, service crash on startup), there is no detection or
alert. The `expiry: missed_runs_threshold` config key exists but is
not implemented.

**Acceptance criteria:**
- [x] On each run, compare the current run timestamp to the previous
      run timestamp stored in the DB
- [x] If the gap exceeds `missed_runs_threshold` expected intervals
      (currently 3, configurable), send a Telegram alert noting how
      many runs were missed and when the last successful run was
- [x] The check runs at the start of each successful run, not as a
      separate process
- [x] Tests cover: gap within threshold (no alert), gap exceeding
      threshold (alert), no previous run in DB (first run, no alert)

---

### ILS-012 — Dashboard improvements

**Status:** DONE
**Priority:** LOW

**Problem:** The `--dashboard` flag produces output, but the exact
content and format have not been reviewed since the CV Tailor addition.
Specific known gaps:
- No per-source breakdown (how many jobs from LinkedIn vs careers vs
  boards)
- No cost summary (Apify spend + Claude API spend per run)
- No trend line (jobs found per run over time)

**Acceptance criteria:**
- [x] Dashboard shows per-source job counts for the current run
- [x] Dashboard shows estimated cost breakdown:
      Apify (N runs × $0.006) + Claude API (N tokens × rate)
- [x] Dashboard shows last 5 run totals as a simple trend
- [x] All existing dashboard tests updated; new tests cover new sections

---

### ILS-013 — Config validation on startup

**Status:** DONE
**Priority:** LOW

**Problem:** Invalid or missing keys in config/settings.yaml cause
cryptic KeyError failures deep in the pipeline rather than a clear
startup error.

**Acceptance criteria:**
- [x] On startup, validate config/settings.yaml against a schema
      (required keys, correct types, value ranges)
- [x] Missing required key → clear error message + abort before any
      API calls
- [x] Unknown key → warning (not abort — forward compatibility)
- [x] Validation runs as part of startup_check.py
- [x] Tests cover: valid config, missing required key, wrong type,
      unknown key

---

### ILS-014 — Score only new jobs

**Status:** DONE
**Priority:** HIGH

**Problem:** `enrichment_agent.run()` scores all jobs that pass the
seniority filter on every run, including jobs already in the DB. The
`new_jobs` variable (line 347) is computed but unused; `score_jobs()`
receives the full `seniority_jobs` list. The promised ~80% cost reduction
on repeat runs (ILS-002) does not happen.

**Acceptance criteria:**
- [x] Before calling `score_jobs()`, query the DB for each job's `job_url`
- [x] Pass only jobs with no existing DB row to `score_jobs()`
- [x] Jobs already in DB skip scoring and retain their stored `relevance_score`
- [x] Cost reduction is observable: second run on same data makes 0 API calls
- [x] Existing 214 tests still pass; new tests cover the skip-scoring path

---

### ILS-015 — README

**Status:** DONE

**Problem:** The project has no README. A public-facing entry point is needed
before the repo goes public.

**Acceptance criteria:**
- [x] What the project is and what it does (one short paragraph)
- [x] Prerequisites (Python version, uv, Playwright, Apify account, Anthropic
      API key, Telegram bot)
- [x] Setup: clone, create venv with uv, install deps, copy .env.example → .env,
      fill keys, copy config/profile.yaml.example → config/profile.yaml
- [x] How to run: manual (`python main.py run --dry-run`), scheduled (systemd
      user unit install steps)
- [x] Config reference: key sections of settings.yaml (scoring, ranking,
      expiry, apify) explained in a table
- [x] Agent summary: one line each for linkedin_agent, careers_agent,
      job_boards_agent (Greenhouse + Lever), enrichment_agent, analyser_agent
- [x] Honest scope note: what's tested (unit + integration), what's not
      (AllJobs/Drushim selectors, live Apify runs)

---

### ILS-016 — LICENSE

**Status:** DONE

**Problem:** No LICENSE file. Required before the repo goes public.

**Acceptance criteria:**
- [x] MIT license file added at repo root
- [x] Copyright line: "Copyright (c) 2026 the user"
- [x] No other files changed

---

### ILS-017 — Pre-publish security audit (user-only, not delegatable)

**Status:** DONE
**Priority:** HIGH

**Problem:** Before the repo goes public, a manual security audit is required.
This ticket is not delegatable — the same process that could have introduced a
leak is poorly positioned to catch it.

**Checklist (performed by the user, not Claude):**
- [x] `git log --all --full-history -- .env` returns nothing
- [x] `git log --all --full-history -- "data/*.db"` returns nothing
- [x] `git log --all --full-history -- "analyses/"` returns nothing
- [x] `git log --all --full-history -- "config/profile.yaml"` returns nothing
- [x] Full blob scan: `git cat-file --batch-all-objects --batch-check` piped
      through a grep for known secret patterns (API key prefixes, token lengths)
- [x] Fresh clone to a temp dir, `uv sync`, `python main.py run --dry-run`
      completes without errors
- [x] CI badge green before flipping repo to public

---

### ILS-018 — .gitignore review

**Status:** DONE

**Problem:** Before going public, verify all sensitive and generated files are
covered by .gitignore.

**Acceptance criteria:**
- [x] `uv.lock` is NOT gitignored (should be committed for reproducibility)
- [x] `analyses/` is gitignored (generated DOCX outputs)
- [x] `new_companies.log` is gitignored
- [x] `config/profile.yaml` is gitignored (contains personal CV data)
- [x] `data/` (SQLite DB) is gitignored
- [x] `.env` is gitignored
- [x] `exports/` is gitignored if it exists
- [x] Run `git status` on a clean tree after confirming — no untracked sensitive
      files visible

---

### ILS-019 — CI pipeline

**Status:** DONE
**Priority:** HIGH

**Problem:** There is no automated CI. Every merge to main is unverified by an
independent runner — the only safety net is a local `pytest` run before commit.

**Acceptance criteria:**
- [x] GitHub Actions workflow at `.github/workflows/ci.yml`
- [x] Triggers on push and pull request to `main`
- [x] Runs `pytest tests/ -v --tb=short` — all 219 tests must pass
- [x] No credentials in the workflow file (all tests are offline)
- [x] CI badge added to `README.md`

---

### ILS-020 — Production bug fixes (June 17th logs)

**Status:** DONE
**Priority:** P0/P1

**Bugs fixed:**

**P0 — LinkedIn URL dedup** (`agents/linkedin_agent.py`)
The Apify actor appends tracking parameters (`position=`, `refId=`, `trackingId=`) that differ
across queries. The same job arrived with different URLs, bypassing `INSERT OR IGNORE` dedup and
firing duplicate Telegram alerts. Fix: `_normalize_linkedin_url()` strips all query params before
dedup and DB write.

**P0 — Seniority filter not working** (`agents/enrichment_agent.py`)
`apply_seniority` had `if job.role_category and not seniority_passes(...)`. Since `role_category`
defaults to `""` and was never set in the pipeline, the guard was always falsy and seniority
filtering never ran. Senior DevOps/SRE jobs passed through and scored ≥0.7. Fix: added
`classify_role()` which matches job titles against keywords from `roles.yaml`; `apply_seniority`
calls it to populate `role_category` when empty.

**P0 — Careers page title extraction** (`agents/careers_agent.py`)
In the anchor-fallback scraping path, `title_el = item` (the whole anchor), so `get_text()`
concatenated all child elements including location and department. "Learn More" nav anchors also
passed through. Fix: `_anchor_title()` prefers a heading child, then falls back to first child
element; added `_NAV_PHRASES` blocklist and `_MAX_TITLE_LEN = 120` filter.

**P1 — Datetime timezone crash** (`agents/orchestrator.py`)
`_check_missed_runs` could crash with `TypeError: can't subtract offset-naive and offset-aware
datetimes` if `last_run_at` was stored as a naive ISO string. The code already had the guard
(`if last_dt.tzinfo is None: last_dt = last_dt.replace(tzinfo=timezone.utc)`) — added regression
tests to prevent re-introduction.

**P1 — Work mode Unknown for LinkedIn jobs** (`agents/linkedin_agent.py`)
`LINKEDIN_WORK_MODE_MAP` was defined but never used. The Apify actor returns `workplaceType`
("1"=On-site, "2"=Remote, "3"=Hybrid). Fix: `_parse_linkedin_item` now reads `workplaceType` and
maps it through `LINKEDIN_WORK_MODE_MAP`.

**P2 — Triple runs June 17** (systemd/il-job-scraper.timer)
Root cause: `Persistent=true` in the systemd timer causes catch-up runs when the machine comes
back online after downtime during a scheduled window. The three runs on June 17 (09:51, 10:12,
11:01) were likely: one catch-up for a missed Sunday run + one or two manual reruns. No code
change — documented here. If catch-up runs are unwanted, remove `Persistent=true`; if they're
acceptable, the application-level missed-run detection (ILS-011) already alerts on gaps.

**Test delta:** 255 → 279 (24 new tests)

---

### ILS-021 — LinkedIn precision-targeting: Sr/Sr. NOT-keyword gap → real bug was unquoted NOT terms

**Status:** DONE
**Priority:** P2

**Original problem:** A prior live verification pass found "Sr. DevOps Engineer" (Zadara) still
slipping through the `[junior, mid]` roles' NOT-keyword filter (`NOT Senior NOT Principal NOT
Staff`) — "Sr"/"Sr." is a standard abbreviation for Senior but wasn't excluded.

**First fix attempt (superseded):** Added a 4th NOT term (`NOT Sr`, unquoted). `verify-linkedin`
confirmed the URLs were reachable, but result-quality wasn't eyeballed (no live browser access
that session) — so this ships uncommitted-equivalent, since the next round found the real bug.

**Real bug discovered on live verification:** with Chrome access, a control-query comparison
showed the devops_engineer query with `NOT Senior NOT Principal NOT Staff NOT Sr` returned the
**identical 42-result count** as the exact same query with no NOT clause at all — and the same
literal "Senior DevOps Engineer" postings (NVIDIA, Similarweb) present in both. **LinkedIn's job
search silently ignores unquoted NOT terms.** The original v6.30 design's whole NOT-keyword
premise was broken from the start, not just missing a 4th term.

**Actual fix:** quoting each term restores real exclusion — `NOT "Senior"` alone dropped results
42→27 and removed the "Senior" posting. Chaining all four quoted terms
(`NOT "Senior" NOT "Principal" NOT "Staff" NOT "Sr."`) verified to behave consistently (27
results, same as the single-term test; all inspected titles in the result set clean of the
excluded words). Applied to the 3 `[junior, mid]` role URLs only (devops_engineer,
junior_platform_engineer, sre) — not the 4 `[any]`/`[senior]` URLs. `config/linkedin_urls.yaml`
header comment rewritten to document this as a load-bearing gotcha; same rule promoted into
`CLAUDE.md`'s Critical Implementation Rules so no future session rediscovers it the hard way.

**Downstream safety net (why this was a cost problem, not a leakage problem):** ran
`detect_seniority()` directly against both live "Senior" postings found during investigation —
both correctly classified `"senior"`. Confirmed `enrichment_agent.run()` applies
`apply_seniority()` unconditionally to every job regardless of source (no LinkedIn exemption).
The hard downstream filter was protecting the digest the entire time this query-time layer was
inert — this was Apify billing for scraped-then-discarded results, not bad postings reaching a
digest. Relevant to ILS-027/ILS-029: once the fix is confirmed working at scale, real LinkedIn
result volume for these 3 queries may land closer to the original ~82%-reduction figure
(151→27, from the live-verified sample) than the pessimistic "NOT is fully inert" scenario would
suggest — worth having on hand whenever ILS-029 is scoped, not recalculated here (that's
ILS-027's job once its cost-estimate fix can be checked against real data).

**Known empirical gap, not resolved:** quoted `NOT "Sr."` specifically could not be verified —
no live "Sr"/"Sr."-titled posting existed in the current week's result set to test against (the
original Zadara example had rotated out of the 7-day search window). Assumed to behave like the
verified `"Senior"` case; unconfirmed for this specific short/punctuated term.

**Verification performed:** `python main.py verify-linkedin` (8/8 reachable); live Chrome
verification of result content (control-query comparison, quoting variant, multi-term chain,
`f_E`-isolation, downstream-filter sanity check, Apify actor schema check for a native exclude
param — none of the 3 actors checked have one).

**Test delta:** 318→321 (3 new tests in `tests/unit/test_config.py` guarding the quoted-NOT-term
URL construction for the 3 junior/mid roles and the absence of NOT terms on the other 4 URLs).

---

### ILS-022 — Seniority detection: wider scan window + regex years-of-experience

**Status:** DONE
**Priority:** P1

**Problem:** `detect_seniority()` only scanned title + first 300 chars of description, missing
experience requirements that real JDs commonly place in a "Requirements" section further down.
Year-related signals were ~6 hardcoded exact strings ("5+ years", "7+ years", "2-5 years",
"3-5 years") that missed common real phrasings ("5 years", "minimum 5 years", "at least 5 years",
"5-7 years", "5 year's hands-on experience"). Net effect: a plain-titled "DevOps Engineer" posting
requiring "5 years of hands-on Kubernetes" three paragraphs down returned `seniority: "unknown"`,
which `seniority_passes()`'s fallback treats as `"mid"` — letting it through the HARD seniority
filter into the DB and possibly a Telegram alert.

**Fix:**
- Scan window widened from `description[:300]` to `description[:2000]` — the actual scrape-time
  hard ceiling (`agents/linkedin_agent.py`), not an arbitrary number. Justified against real local
  DB data: experience-requirement phrases were found as late as character offset ~1960 in capped
  (2000-char) descriptions.
- Hardcoded year-strings replaced by a regex requiring proximity to "experience"/"exp" (to avoid
  matching unrelated year mentions), bucketed by the **lower bound** of a range (the actual
  minimum-years bar — consistent with the old "3-5 years" → mid intent), with an implausibility
  cap (>20 years discarded) that specifically excludes company-tenure boilerplate found in real
  data (e.g. "Backed by nearly 30 years of experience, Radware...").
- **Known accepted limitations** (not fixed, out of scope): word-form numbers ("five years") are
  not detected; "years" mentions without "experience"/"exp" nearby (e.g. "5 years leading platform
  teams") are not detected. Documented in `docs/SPEC.md` §1.5.
- **Two-sources-of-truth fix:** `config/roles.yaml`'s `seniority_signals` block was dead config
  (never read by any code — confirmed via grep) while `enrichment_agent.py` hardcoded its own copy.
  Now `detect_seniority()` reads word-based signals from `load_roles()["seniority_signals"]`; the
  numeric year-strings were removed from that YAML block (superseded by the regex).
- 11 new regression tests in `tests/unit/test_enrichment.py` covering all required phrasings and
  three false-positive cases (including the real "30 years" company-tenure example).

**Test delta:** 297 → 308 (11 new tests)

---

### ILS-023 — Seniority word-boundary matching (fix substring-within-word false positives)

**Status:** DONE
**Priority:** P1

**Problem:** `detect_seniority()`'s non-numeric signal matching (post-ILS-022) used bare
substring containment (`signal in text`), not word-boundary matching. Verified against all 422
local DB jobs: `"lead"` matched inside `leader`/`leading`/`leadership`/`leaders` — 66
false-positive hits vs. only 19 true positives, the dominant real risk. `"mid"` matched inside
`"middle"` (1 real hit; the hypothesized `"middleware"` risk was checked and found to NOT occur
in real data — reported plainly rather than assumed).

**Fix:** non-numeric signals matched with `\bword\b` regex instead of substring containment.
`"sr."` uses `\bsr\.?\b` (optional trailing period), which also fixes a pre-existing false
negative (bare `"Sr"` without a period previously didn't match) as an unverified-by-data side
benefit. `config/roles.yaml`'s signal word lists themselves unchanged — only the matching
mechanism changed.

**Real-DB impact (before/after diff, all 422 jobs, verified identical pre- and
post-implementation — 25/422, same job IDs both times):** 25 jobs (5.9%) change classification,
including `"DevOps Engineer"` (job 347) flipping from wrongly-discarded-as-senior to correctly
mid/unknown.

**Known accepted limitation (deferred to Phase 3):** word boundaries only stop a signal matching
*inside* another word; they do not disambiguate a standalone word used as an ordinary verb from
its use as a job-title word. `"you will lead the team"` still matches `\blead\b` and is still
misclassified senior — a semantic disambiguation problem for the future Claude-based JD
assessment ticket (Phase 3, not started), not this one.

**Known accepted regression (tracked in ILS-024):** 4 of the 25 reclassified jobs (IDs 119, 127,
128, 282 — Aqua Security postings with concatenated titles, e.g.
`"Ramat-Gan, IsraelEngineeringSenior Software Engineer"`) lose a previously-accidental correct
match, since word-boundary matching can't find "Senior" with no boundary between "Engineering"
and "Senior". These jobs flip from correctly-senior to "unknown" → treated as "mid", now passing
the hard filter for junior/mid-target roles instead of being correctly discarded. Small (4/422)
and net-positive against the 21 real fixes, but a real trade-off — see ILS-024.

**Test delta:** 308 → 318 (10 new tests)

---

### ILS-024 — Investigate Aqua Security title-concatenation (scraping data quality)

**Status:** DONE (investigation only, as originally scoped — no code changes)
**Priority:** P2

Surfaced by ILS-023's real-DB QA pass. Some Aqua Security job titles in the local DB are scraped
with no whitespace between location/department/title, e.g.
`"Ramat-Gan, IsraelEngineeringSenior Software Engineer (Platform)"`. This masked a real seniority
misclassification under the old substring-matching code (see ILS-023) and will likely cause other
silent data-quality issues (role classification, dashboard display, dedup fuzzy-matching).

**Investigated (2026-07-22):** stale-data hypothesis rejected — this is a genuine, ongoing gap,
still reproducible today, not something a fresh scrape would fix. Verified via three independent
checks: (1) all 5 affected DB records pulled directly via `sqlite3`; jobs 119/127/128
(`scraped_at` 2026-06-17) and 282 (`scraped_at` 2026-06-25) all predate ILS-020's merge
(`f815b45`/`8e9f3a4`, 2026-06-28) and show the full-blob pattern (location + department + title +
entire company blurb, ending "…More info") consistent with pre-ILS-020 code, which had no
`_anchor_title()` decision tree — just raw `anchor.get_text()`. But job 423 (`scraped_at`
2026-07-16 — 18 days *after* ILS-020, and after ILS-023 too) shows a *different* bad title
("Ramat-Gan, Israel" only, for a posting whose own URL says `lead-software-architect`) — the bug
changed shape, it didn't disappear. (2) A live `WebFetch` of
`https://www.aquasec.com/about/careers` (2026-07-22) confirms the page structure driving this is
unchanged today: every current listing's rendered text still runs
Location→Department→Title→"About Aqua Security"→full blurb→"More info" concatenated with no
separating whitespace in the source. (3) Root cause located precisely: `_anchor_title()`'s own
docstring (`agents/careers_agent.py:60-61`) documents its second branch — "first non-nav child
element with text > 3 chars" — as reliable "on pages where [title is] listed *before*
department/location." Aqua Security's page puts location first. The heuristic is working exactly
as designed; its ordering assumption just doesn't hold for this site.

**Known limitation of this investigation, flagged for the fix ticket:** the DOM-structure
inference above (location as the anchor's first child) comes from `WebFetch`'s markdown-flattened
text, which strips real HTML and can't fully confirm element boundaries — strong circumstantial
evidence, not a substitute for inspecting the actual DOM. The fix ticket (ILS-031) must confirm
this with real HTML access (Playwright, matching what the live scraper actually uses) before
changing any code.

See ILS-031 for the fix — not implemented here, per this ticket's investigation-only charter.

---

### ILS-025 — Design and document PM/Dev/QA role separation

**Status:** DONE
**Priority:** P3

**Background:** `CLAUDE.md`'s change-process section carried an uncommitted placeholder edit
through ILS-021–024, deliberately deferred to its own ticket rather than bundled into any of
those. This ticket produces the actual design, not just a pointer to one.

**Decision: supplement, not replace.** The existing Change Process section (branch →
implement+test → pytest → merge) stays completely intact — it describes HOW work happens. A new
"PM/Developer/QA Role Separation" section is inserted immediately after it, describing WHO does
each part and where sign-off checkpoints sit.

**Design summary** (full text in `CLAUDE.md`):
- **PM** owns `docs/TICKETS.md`/`docs/SPEC.md`, breaks work into tickets with acceptance
  criteria, accepts/rejects based on QA's report, never writes code.
- **Developer** implements one ticket at a time, restates acceptance criteria before starting,
  writes tests alongside code, never self-approves.
- **QA** verifies independently (doesn't accept Developer's reported pass count), actively tries
  to break the implementation, and — the domain-specific addition for this project — proves a
  fix actually changes behavior via a before/after comparison (the pattern already used in
  ILS-021's control-query A/B test) and mutation-tests safety-critical new tests (the pattern
  already used in ILS-021 and ILS-027), using real data where feasible.
- **Scoped QA-pass requirement**: a real, explicit `/qa-gate` phase is required for DB writes,
  idempotency/dedup logic, batch/migration operations, and CV Tailor file-generation changes.
  Config-only, docs-only, and clean pure-function changes can rely on Developer's rigorous
  self-verification instead — but held to the same mutation-testing bar, not just "tests pass."
- **Composes with Cowork's outer-loop role** (additive, not redundant): Cowork scopes tickets
  and performs the final plan-gate/ship-gate confirmation across sessions; the PM/Dev/QA cycle
  runs inside each session/ticket underneath that.
- **Never-delegate rule** restated explicitly: the final pre-publish security audit stays the
  human's alone (already established practice per ILS-017).

Design verified against `project-template/CLAUDE.md` (canonical base) and three sibling projects
already using this pattern (docker-sentinel, expiry-watcher, kube-sentinel — kube-sentinel
completed 12 tickets this way), plus `claude-config`'s `/dev` and `/qa-gate` command
definitions — not invented from scratch.

**Stale test-count references fixed in the same pass** (found while implementing this ticket,
same failure mode already seen elsewhere in this project's docs): `CLAUDE.md`'s Change Process
step 3 hardcoded "280 tests" (actual: 325) — fixed at the root by removing the hardcoded number
entirely and pointing at `docs/SPEC.md`'s header instead, so there's only one place left to keep
in sync. `docs/SPEC.md`'s own Section 12 header was last accurate at "297 tests... as of v6.29"
and had drifted as later versions (v6.31 through v6.34) each raised the real count to 325 without
the header being updated — corrected to the current figure. `docs/TICKETS.md`'s own file header
("All 318 tests must pass...") was also stale and is fixed the same way, pointing at SPEC.md's
header rather than carrying its own number.

**Test delta:** none (docs-only ticket; no code or test changes).

---

### ILS-026 — Multi-user / seniority parametrization (V2 scope)

**Status:** DEFERRED (V2)
**Priority:** —

**Background:** Owner asked whether seniority/role targeting could become a per-user parameter
now that the repo is public (2026-07-16). Investigation found the project is partially prepared:
`config/roles.yaml` already treats seniority as data (`seniority_signals`, per-role `seniority`
targets consumed by `detect_seniority()` and `config/linkedin_urls.yaml`'s `f_E`/NOT-keyword
generation). It is not prepared for multi-tenancy: `SCORING_SYSTEM_PROMPT` in
`agents/enrichment_agent.py` is a hardcoded prose string describing the owner's specific profile
verbatim with no templating; `storage/db.py`'s `jobs` table has no `user_id` or any multi-tenancy
column; `notifications/telegram.py` routes to a single hardcoded `TELEGRAM_CHAT_ID`. Turning this
into a real per-user or self-hosted-per-profile feature would mean templating the scoring prompt,
adding a profile/user concept to the schema, and parametrizing notification routing — a genuine
V2-sized feature, not a config tweak.

**Decision:** Explicitly deferred by the owner — "put parametrization aside, add it as V2 of the
project, for the broader spectrum of positions and seniority." No design or implementation work
proceeds on this now. Logged here so the investigation isn't lost and V2 planning has a starting
point.

---

### ILS-027 — Cost-estimate accuracy: Apify billed per-result, not per-query

**Status:** DONE
**Priority:** P1

**Problem:** `agents/orchestrator.py::_estimate_cost()` (lines 65-72) computes Apify cost as
`linkedin_queries × settings["apify"]["cost_per_run"]` (flat 0.006/query) — ignoring actual
result volume entirely. Confirmed via web search against Apify's own listing
(apify.com/curious_coder/linkedin-jobs-scraper): this actor bills $1 per 1,000 results
(~$0.001/result), usage-based, not a flat per-query rate.

Worse, the call site (lines 198-199) computes `linkedin_queries` as
`len(load_settings().get("roles", {}) or {}) or 8` — `settings.yaml` has no top-level `roles`
key, so this expression **always** evaluates to the literal `8`, regardless of config and
regardless of whether LinkedIn is even enabled. This is why every digest — including every run
since `sources.linkedin: false` — has shown "Est. cost: ~$0.05" no matter what actually
happened, confirmed against real Telegram history across 3 separate runs. The estimate could
never have warned anyone the Apify balance was running low, and won't going forward, unless
fixed properly.

**Already resolved, no new plumbing needed:** `orchestrator.py:146` sets
`sources["linkedin"] = len(linkedin_jobs)` on every run where LinkedIn actually executes — the
real per-run LinkedIn result count is already captured in the `sources` dict (and persisted via
`sources_summary` in the `runs` table). `sources["linkedin"]` is only set inside the
`linkedin_enabled` block (line 141), so it's absent (not zero) when disabled —
`sources.get("linkedin", 0)` at the cost-estimate call site handles this correctly, including
`--agent careers`/`--agent boards` single-agent runs where LinkedIn was never attempted.

**Fix:** rework `_estimate_cost()` to charge `sources.get("linkedin", 0) × apify.cost_per_result`
instead of the broken query-count expression. Rename `config/settings.yaml`'s
`apify.cost_per_run: 0.006` → `apify.cost_per_result: 0.001` (comment citing the Apify listing).
Update `startup_check.py`'s `_REQUIRED` schema (line 36), `README.md`'s config table (line 88),
and `tests/unit/test_startup.py`'s mock fixture (line 132) in the same commit — `validate_settings()`
aborts every run, including `--dry-run`, if a required config key goes missing, and renaming the
YAML key without updating the schema would trigger exactly that failure mode.

**Acceptance criteria:**
- [x] `_estimate_cost()` takes actual LinkedIn result count via `sources.get("linkedin", 0)`, not
      a query count
- [x] Call site (lines 198-199) no longer computes the broken `len(load_settings().get("roles",
      {}) or {}) or 8` expression
- [x] `config/settings.yaml`: `cost_per_run` → `cost_per_result: 0.001`
- [x] `startup_check.py`, `README.md`, `tests/unit/test_startup.py` updated in the same commit
- [x] New/updated tests: cost scales with result volume; cost is 0 when LinkedIn disabled or not
      attempted this run
- [x] `python main.py run --dry-run` completes without a config-validation abort — confirmed
      (exit 0, "Run complete... status=success")
- [x] docs/SPEC.md changelog entry

**Implementation note:** `_estimate_cost()`'s `linkedin_queries` param renamed to
`linkedin_results` to match what it now actually represents. New `tests/unit/test_orchestrator.py`
(no prior unit-level test file existed for this module) adds 4 direct tests against
`_estimate_cost()`; mutation-tested (hardcoded `apify_cost` to a constant, confirmed all 4 fail
with clear messages, reverted, confirmed green again).

**Test delta:** 321→325 (4 new tests).

**Context for later (ILS-029 relevance):** if the ILS-021 quoting fix holds up at scale, real
LinkedIn cost under this corrected model may land closer to the original ~82%-reduction figure
than a "NOT was inert" pessimistic scenario — worth checking against real data once this ships
and LinkedIn is eventually re-enabled (ILS-029), not calculated here.

---

### ILS-028 — Audit 13 companies stuck failing careers-page scraping; correct a false premise along the way

**Status:** DONE
**Priority:** P1

**Original premise (INCORRECT — corrected during this ticket, see below):** this ticket started
from the assumption that `storage/db.py::increment_company_failures()`'s auto-flip of a
company's DB `scraper` column to `linkedin_only` after 3 consecutive failures was actually
causing 13 companies (Allot, Armis, Cellebrite, Datorama, Fiverr, Innovid, Outbrain, Perion,
Radware, SentinelOne, Sisense, Taboola, WalkMe) to be silently skipped by the careers agent,
with no automatic recovery path. That framing is **wrong** and is being corrected here rather
than carried forward.

**What's actually true, traced through the real code path:** `orchestrator.run()` calls
`get_active_companies()` (`config/loader.py:27-28`), which reads `load_companies()` —
**straight from `config/companies.yaml`**, never touching the DB. `careers_agent.run()`'s
eligibility filter (`c.get("scraper", "full") != "linkedin_only"`) operates on that
YAML-sourced list. `python main.py list-companies` also reads straight from YAML
(`main.py:264`). Checked all 13 companies' actual YAML entries directly: **every one already
said `scraper: full`** — none were ever `linkedin_only` in the seed file. The DB's
`scraper`/`consecutive_failures` columns that `increment_company_failures()` writes to are
**never read back** by any eligibility check or by `list-companies`. The DB flag some of these
companies accumulated was inert bookkeeping, not a functioning skip mechanism — it created a
misleading impression (to anyone inspecting the DB directly, including this session's own
earlier "give me full status" pass) that these companies were being protected from repeated
failed attempts, when in fact the orchestrator kept attempting every one of them on every real
run for ~12 consecutive runs straight, genuinely failing each time.

**What this ticket's real deliverable turned out to be:** diagnosis and a documentation/data
correction, not "recovery" — there was nothing to recover, since nothing was actually being
skipped. That's a smaller, more modest outcome than originally scoped, and that's fine; it
replaces a false belief (13 companies protected-but-stuck) with an accurate one (13 companies
failing for real, now individually diagnosed) plus a DB hygiene cleanup so the misleading state
doesn't persist for the next person who inspects it directly.

**Per-company outcome (all 13 tested via `python main.py run --company "X" --dry-run --agent
careers`):**

| Company | Result | Cause |
|---|---|---|
| Allot | Fails | HTTP 200, but scraper extracted zero jobs — page structure/selector mismatch |
| Datorama | Fails | HTTP 200, zero jobs extracted — same class of selector mismatch |
| Sisense | Fails | HTTP 200 (both Playwright and httpx), zero jobs extracted — same class |
| Armis | Fails | HTTP 403 Forbidden — bot-blocking. Not pursuing a workaround for a personal job-search tool; accepted limitation |
| Cellebrite | Fails | HTTP 403 Forbidden — bot-blocking, same accepted-limitation call |
| Fiverr | Fails | HTTP 404 on `careers_url`. Tried `/jobs` (returns 200 via curl with a browser UA) as a quick fix — but the real scraper pipeline (Playwright + httpx) still gets 403/zero jobs against it, so this isn't a clean fix; reverted, documented unresolved |
| SentinelOne | Fails | HTTP 404 on `careers_url`; tried 2 redirect-following variants including a Greenhouse board guess, all dead-end in 404. No quick fix found; documented unresolved |
| Innovid, Outbrain, Perion, Radware, Taboola, WalkMe | **Inconclusive** | This sandbox's network signal is untrustworthy for these 6 specifically — `www.radware.com` resolves and returns HTTP 302 via `curl`/`getent`, yet Playwright reported `ERR_NAME_NOT_RESOLVED` for it; the other 5 (all ad-tech/content-recommendation-adjacent domains) fail DNS resolution at the shell level entirely, a pattern consistent with a category-based DNS blocklist in this sandbox rather than 5 major companies' sites being simultaneously down. Whether these 6 genuinely fail in the real production environment is still open — cannot be resolved from this sandbox |

**DB hygiene (not the architectural fix — see ILS-030):** since the `scraper`/
`consecutive_failures` columns are confirmed non-functional but still visible to anyone
inspecting the DB directly, reset to a non-misleading state for all 13: `scraper: full`,
`consecutive_failures: 0`. `config/companies.yaml` left untouched (no working URL fix was found
for either Fiverr or SentinelOne).

**Acceptance criteria:**
- [x] Corrected the ticket's own framing rather than carrying forward the incorrect premise
- [x] All 13 companies tested individually; 7 confirmed-with-cause, 6 inconclusive
      (sandbox-network-artifact, not real signal)
- [x] DB hygiene reset applied to all 13 (`scraper: full`, `consecutive_failures: 0`)
- [x] No code changes to `get_active_companies()`, `careers_agent.py`, or any eligibility path —
      that's ILS-030's open design question, not resolved here
- [x] CLAUDE.md's Critical Implementation Rules updated with the corrected, accurate rule (not
      the originally-planned inaccurate "no recovery path" framing)
- [x] docs/SPEC.md §1.6 corrected: `companies.yaml`, not the DB, is the sole source of truth for
      scraper eligibility today

**Follow-up:** ILS-030 (new ticket, investigation/design only) tracks the real open question —
whether to wire the DB state into eligibility so repeated real failures eventually and
automatically skip a company, or retire `consecutive_failures` to a pure reporting signal (it's
already surfaced in the ILS-012 dashboard) that a human acts on manually via `set-scraper`. Not
decided here — the user's explicit call needed, same pattern as ILS-025.

---

### ILS-030 — auto-degrade DB state is never read back into scraping eligibility: wire it up or retire it?

**Status:** DONE
**Priority:** P2

**Background:** surfaced during ILS-028's audit. `storage/db.py::increment_company_failures()`
writes to the `companies` table's `scraper` and `consecutive_failures` columns on every
careers-page scrape failure, auto-flipping `scraper` to `linkedin_only` at 3 consecutive
failures. But `get_active_companies()` (`config/loader.py:27-28`) — the function
`orchestrator.run()` actually calls to decide which companies to scrape — reads
`load_companies()`, which parses `config/companies.yaml` directly and never touches the DB.
`careers_agent.run()`'s eligibility filter and `python main.py list-companies` both operate on
that same YAML-sourced list. The DB columns are written but never read back by anything that
gates real behavior — confirmed by direct trace of all three call sites, not assumed.

**Decision (2026-07-23): retire the automatic-wiring path.** `config/companies.yaml` remains the
sole, human-edited source of truth for scraper eligibility — `get_active_companies()` is
unchanged, no code change there, that's the point. Two reasons this direction was chosen over
wiring the DB state into real eligibility:
1. `reset_company_failures()` already resets the counter on any successful scrape (3 call sites
   in `careers_agent.py`, one per strategy tier) — the counter is designed to self-heal if the
   company keeps getting attempted. But if `linkedin_only` companies were auto-flipped and then
   skipped entirely, there'd be no path back to a reset — a company that degrades after a
   transient blip would stay silently disabled forever with no automatic recovery. Wiring this up
   would have introduced a second, unscoped design problem.
2. ILS-028 showed the real failure mode wasn't "the system didn't act automatically" — it was
   that a working dashboard signal (`consecutive_failures`, from ILS-012) sat unnoticed for ~12
   runs. The fix for that is better visibility, not automation.

**Fix implemented:** `consecutive_failures` promoted from dashboard-only to digest-flagged.
`RunSummary` (`storage/models.py`) gets a new `degraded_companies: list[str]` field, populated in
`orchestrator.run()` via a new `storage.db.get_degraded_companies()` helper (a simple `SELECT name
FROM companies WHERE consecutive_failures >= 3`). `notifications/telegram.py`'s `send_digest()`
adds a conditional section — `⚠️ N companies failing repeatedly: X, Y, Z — check python main.py
list-companies` — only when the list is non-empty, matching the existing conditional pattern
(`expired_str`/`cost_str`). Also clarified `python main.py set-scraper`'s docstring/help text
(no behavior change) — it only annotates the DB's `scraper` column for record-keeping and does
not affect real scraping eligibility, which lives solely in `companies.yaml`; this was a
preexisting point of confusion worth closing while already in this area.

**Test coverage:** 2 new tests in `tests/unit/test_telegram.py` — one confirming the digest
includes the flag section with the right company names when `degraded_companies` is populated,
one confirming no section appears at all when empty (regression guard). Self-verification tier
(read-only reporting logic, no DB writes, no idempotency/dedup path touched) — full suite
330→332, all passing.

**Live verification:** nothing currently at `consecutive_failures >= 3` in the real DB (highest is
Armis at 2), so a live dry-run doesn't surface the flag section — not forced, same caveat pattern
as ILS-035. The unit tests are the primary proof here.

**Not in scope for this ticket:** no code changes to `get_active_companies()`, `careers_agent.py`,
or any eligibility path — the whole point of this resolution.

**Post-merge CI fix (2026-07-22, same day):** the initial merge to `main` broke CI — 14 tests in
`tests/integration/test_orchestrator.py` failed with `sqlite3.OperationalError: no such table:
companies`. Root cause: `orchestrator.run()`'s new call to `get_degraded_companies()` was made
with no arguments, so it always queried the default `storage.db.DB_PATH` instead of the `db_path`
parameter actually passed to `run()` (tests use isolated temp DBs). This passed locally because
the local machine's default DB already had a real, seeded `companies` table from prior manual
runs, masking the bug — a fresh CI checkout has no such file at the default path at all. Fixed by
threading the parameter through: `get_degraded_companies(db_path=db_path)`. All 16
`test_orchestrator.py` tests and the full 332-test suite pass after the fix.

---

### ILS-031 — Fix `_anchor_title()` for job cards where location precedes title (Aqua Security)

**Status:** DONE
**Priority:** P2

**Background:** ILS-024 confirmed (not just suspected) that Aqua Security's careers page
produces bad titles two different ways depending on which code version scraped it — pre-ILS-020,
full location+department+title+blurb concatenation; post-ILS-020/ILS-023, location-only titles
(e.g. job 423, `"Ramat-Gan, Israel"` for a `lead-software-architect` posting). Root cause:
`_anchor_title()`'s "first non-nav child with text > 3 chars" heuristic (`agents/careers_agent.py`)
assumes title precedes location/department in DOM order; Aqua Security's page puts location
first, so the heuristic picks the wrong child.

**Investigation (2026-07-22):** confirmed the DOM structure via a live Playwright fetch of
`aquasec.com/about/careers` (matching the production scraper's own path, not just `httpx`) —
real anchor structure is `<a class="careers_pos_item">` containing
`<span class="pos_location">`, `<span class="pos_department">`, `<span class="pos_name">` (the
real title), in that order, with no heading tags at all. This fully confirmed ILS-024's
WebFetch-based inference.

**Scope questions, resolved:**
- **Comeet-specific detection?** Confirmed Aqua's page is a Comeet-embedded widget
  (`meta-application-name: Comeet Jobs`, `comeet-wp-plugin` assets) — but checking the other 37
  non-`linkedin_only` companies in `config/companies.yaml` (out of 42 total; 5 marked
  `linkedin_only`) found only one other Comeet user, eToro, which embeds via a completely
  different mechanism (client-side `COMEET.init({...})` JS widget, no `.pos_name` equivalent).
  Comeet as a product has multiple unrelated embed shapes — **this is not a generalizable
  "Comeet fix,"** it's specific to pages using this exact WordPress plugin, confirmed to be
  Aqua Security only in the current roster.
- **Location-shape regex alternative?** Rejected — weighed against `_is_nav_text()`'s documented
  history (fuzzy substring/prefix matching already broke real titles like "Terraform Apply
  Automation Engineer"); a location-shape regex is the same class of fuzzy heuristic with the
  same regression risk, and strictly worse than the deterministic class-based selector available
  here.
- **Other companies with the same pattern?** Only Aqua Security, per the roster check above —
  a genuine one-company special case, not worth generalizing.

**Fix implemented:** a narrow, deterministic `.pos_name` branch added to `_anchor_title()`
(`agents/careers_agent.py`), checked after the existing heading branch (headings remain the most
reliable signal where present) and before the generic "first non-nav child" fallback (since
`.pos_name` is more specific and reliable than the generic heuristic when present, but must not
override an actual heading). Activates purely on DOM structure (a class check), not a
company-name string match — no threading of `company_name` into the function, and zero blast
radius on the 37 other companies, which have no `.pos_name` class and fall through to the
unchanged generic path exactly as before.

**Test coverage:** 3 new tests in `tests/integration/test_careers_agent.py` — a real-data fixture
using the actual captured Aqua Security anchor HTML (confirms `"Principal Product Manager"` is
extracted, not `"Hyderabad, India"`), a heading-still-wins-over-`.pos_name` edge case, and an
explicit regression guard confirming companies without `.pos_name` are unaffected. Mutation-tested
per this project's safety-critical convention: temporarily broke the `.pos_name` selector,
confirmed the real-data test failed with a clear message (`'Hyderabad, India' ==
'Principal Product Manager'`), restored, confirmed green again. Full suite: 325→328, all passing,
no regressions in any pre-existing test.

**QA-gate:** required and run (this touches title-extraction logic writing to the DB, per
`CLAUDE.md`'s scoped QA-pass requirement) — see the QA-gate findings recorded separately before
this ticket's ship-gate.

---

### ILS-035 — Aqua Security location_raw comes back empty (same root-cause class as ILS-031, different field)

**Status:** DONE
**Priority:** P3

**Background:** Surfaced as a non-blocking finding during ILS-031's QA-gate.
`agents/careers_agent.py`'s `_extract_jobs_from_html()` (around line 144) builds `location_el`
from a fixed selector list — `"span.location, div.location, .job-location, span.city"` — which
doesn't include `.pos_location`, the class Aqua Security's Comeet WP-plugin pages actually use
(confirmed during ILS-031's live Playwright investigation: real anchor structure is
`.pos_location` / `.pos_department` / `.pos_name` siblings). Same root-cause class as ILS-031 (a
generic selector/heuristic not matching this specific plugin's markup) but a different code path
— `_extract_jobs_from_html()`'s location selector, not `_anchor_title()` — and out of ILS-031's
charter, which was title-extraction only.

**Resolution:** unlike ILS-031, no decision tree/ordering question applied here — `location_el`
is a flat OR-list of CSS selectors, not a priority chain, so the fix is purely additive: appended
`.pos_location` to the existing selector string (`"span.location, div.location, .job-location,
span.city"` → `"...span.city, .pos_location"`). `select_one()` already tries alternatives in
order and takes the first match, so this cannot affect any company that doesn't have a
`.pos_location` element — confirmed via an explicit regression test using the existing
`span.location` convention.

**Test coverage:** 2 new tests in `tests/integration/test_careers_agent.py` — one reusing
ILS-031's real captured Aqua anchor fixture (confirms `location_raw` now extracts
`"Hyderabad, India"` instead of coming back empty, via `_extract_jobs_from_html()`, not
`_anchor_title()` — a different function than ILS-031 touched), one confirming the existing
`span.location` convention is unaffected. Mutation-tested: broke the `.pos_location` selector,
confirmed the real-data test failed with a clear message (`'' == 'Hyderabad, India'`), restored,
confirmed green again. Full suite 328→330, all passing, no regressions in any pre-existing test.

**QA-gate:** required and run (this touches extraction logic writing `location_raw` to the DB,
same reasoning as ILS-031) — see the QA-gate findings recorded separately before this ticket's
ship-gate.

**Live end-to-end verification:** not attempted the same way as ILS-031's — ILS-031's fix already
wrote job id 456 ("Senior Security Researcher") to the DB with empty `location_raw`, and
`INSERT OR IGNORE` on `job_url` means re-running against the same still-listed posting would just
no-op, not retroactively fix that row. The fixture-based real-data test is the primary proof here,
same weight ILS-031 gave it.

---

### ILS-032 — backup.path placeholder never configured; scheduled service reports failed despite pipeline success

**Status:** DONE
**Priority:** P1 (masks real service health)

**Background:** Confirmed via the 2026-07-22 functional health check (verified independently
against the live systemd unit and `config/settings.yaml`) that `backup.path` in
`config/settings.yaml` is still the literal placeholder `"/path/to/backup/il-job-scraper"`,
never configured to a real path. Every scheduled run's `ExecStartPost` (`python main.py backup`)
crashes with `PermissionError: [Errno 13] Permission denied: '/path'` trying to `mkdir` under `/`.
The `ExecStart` pipeline step itself succeeds (`status=0/SUCCESS`, real jobs
scraped/scored/stored/notified) — confirmed for both the Sun 2026-07-19 (19 new jobs) and Tue
2026-07-21 (2 new jobs) runs — but `systemctl --user status` shows the whole unit as
`Active: failed` because of the post-hook crash.

**Impact:** masks real service health. A genuine future pipeline failure would look identical to
this cosmetic one at the `systemctl status` level — no way to distinguish "backup step failed
because of an unconfigured path" from "the actual scrape/score/store pipeline broke" without
digging into the journal every time.

**Resolution (2026-07-22):** scoping decision — no dedicated backup drive is actually in use
(the user confirmed), so rather than configuring `backup.path` to point at a real drive, the fix was
to remove the placeholder override entirely and let `main.py`'s `backup()` fall through to its
own existing, already-correct default (`Path.home() / ".il-job-scraper-backup"`, line ~156). The
"real fix" here was deletion, not new config — the code path was fine all along; only the
placeholder override was broken. `docs/SPEC.md` corrected in 5 places (one more than originally
estimated) that described `/path/to/backup/il-job-scraper` as a real, intended target, including
a "900GB free on backup drive" line that was always aspirational and never actually configured.

**Fix (as implemented):** removed the `backup:` block from `config/settings.yaml` (confirmed via
grep that no other code references the `backup` settings key, and `startup_check.py`'s
`_REQUIRED` schema has no `backup` section, so nothing else depends on it being present).
Confirmed `python main.py backup` succeeds standalone, creating a real file at
`~/.il-job-scraper-backup/il-job-scraper_YYYYMMDD.db`. Live `ExecStartPost` confirmation will
happen naturally at the next scheduled run (Thu 2026-07-23 08:00) — check via
`systemctl --user status il-job-scraper.service` after it fires.

**Not in scope:** no other backup-step behavior changes (retention, format, etc.) — just making
the configured path real.

---

### ILS-033 — Firecrawl fallback logging crashes on Unicode under systemd's locale (silently eats real error detail)

**Status:** DONE
**Priority:** P2

**Original hypothesis (wrong):** both real scheduled runs (Sun 2026-07-19, Tue 2026-07-21) were
full of `[firecrawl] Response parse error ... 'ascii' codec can't encode character '—' in
position 34` on nearly every failed-company fallback attempt. Did not reproduce in an interactive
dry-run the same day. Suspected `systemd/il-job-scraper.service`'s missing
`LANG`/`LC_ALL`/`PYTHONIOENCODING` (confirmed absent by direct inspection) as an environmental
cause — the service running under systemd's minimal locale instead of an interactive shell's
UTF-8 one. `Environment=PYTHONIOENCODING=utf-8`/`LANG=en_US.UTF-8`/`LC_ALL=en_US.UTF-8` were added
to the unit on this basis. **This hypothesis was wrong** — a live incident that same evening
(an accidentally-triggered real production run, after the `Environment=` lines were already
applied and `daemon-reload`d) reproduced the identical crash anyway, proving the fix was a no-op
for this specific bug.

**Real root cause (found by direct file inspection, no live repro needed):** `.env`'s
`FIRECRAWL_API_KEY` line was the literal, unedited placeholder copied from `.env.example`,
comment included: `your_key_here   # optional — leave blank to skip Firecrawl`. `is_available()`
(`mcp/firecrawl.py`) only checks truthiness (`bool(os.getenv(...))`), so this garbage string
passed as "configured." The em-dash in `— leave blank` sits at index 27 of that raw value; the
actual request header built is `f"Bearer {api_key}"` (`"Bearer "` = 7 chars), landing the
em-dash at index 34 — an exact match to the crash's reported position. `httpx`'s header-encoding
hardcodes ASCII (`_normalize_header_value()` in `httpx/_models.py`: `value.encode(encoding or
"ascii")` — a literal, not locale-driven), which is what actually throws, while *constructing*
the outgoing request — before any bytes ever reached Firecrawl's servers. Firecrawl had never
been successfully called even once, including during the 2026-07-22 incident run; at the time
this was diagnosed, the user had never actually signed up for Firecrawl.

**Resolution:** the user signed up for Firecrawl's free tier (1,000 credits/month) and configured a
real key in `.env`, restoring the originally-designed third-tier fallback (`docs/SPEC.md`'s
strategy: Playwright → httpx+BS4 → Firecrawl → skip) instead of just disabling it. An initial
"disable Firecrawl rather than configure a real key" decision (clearing `.env`'s
`FIRECRAWL_API_KEY` and relying on the existing `is_available()`/`if not api_key: return ""`
guard in `mcp/firecrawl.py`) was implemented and verified first, before this real-key decision
superseded it — the guard itself needed no code change either way, since it was always correct
once the value was genuinely empty (or genuinely a real key) instead of garbage-truthy.
`.env.example`'s `FIRECRAWL_API_KEY` line fixed so the original placeholder-with-inline-comment
bug can't happen the same way again — the `# optional — leave blank...` comment moved to its own
line above the key instead of an inline trailing comment, since the inline-comment format is
exactly what made a verbatim copy-paste produce a truthy garbage value instead of an obviously-
empty one. This fix is unaffected by the disable-vs-configure decision — it's the right template
either way.

**On the `Environment=` lines from the wrong hypothesis:** kept in `systemd/il-job-scraper.service`
as harmless, reasonable general hygiene for a service that logs arbitrary scraped web content —
but they are **not** what fixed this bug and should not be described as such.

**Impact (corrected):** non-fatal, but every Firecrawl fallback attempt in production was
silently guaranteed to fail before ever reaching the network — not an occasional external-content
edge case, a 100%-of-the-time internal misconfiguration.

**Not in scope:** no other Firecrawl fallback behavior changes; no code changes to `mcp/firecrawl.py`.

---

### ILS-034 — Lever source has zero companies configured: populate or retire?

**Status:** DONE
**Priority:** P3

**Background:** Confirmed via the 2026-07-22 functional health check and independent DB query
(`SELECT source, COUNT(*) FROM jobs GROUP BY source` — `lever`: 0, all-time) and config audit
(`grep -c lever_slug config/companies.yaml` → 0, vs. `greenhouse_slug` → 5) that the Lever source
has never returned a single job. Root cause: no company in `config/companies.yaml` has a
`lever_slug` field, so `get_lever_companies()` always returns empty and `_run_lever()` always
returns `[]`. Not broken — the code path is fully wired, parallel to Greenhouse — just entirely
unused.

**Investigation (2026-07-23):** `docs/SPEC.md` had an existing "Confirmed Lever companies" table
(§5.4) listing 8 candidates, one marked "✓ Confirmed" (AppsFlyer) and the rest "verify at build
time" — but that language was never actually backed by a live check. Verified the check mechanism
itself first against a known-real Lever account (`netflix` → HTTP 200, valid empty postings
array) to rule out a sandbox/connectivity artifact. Then live-verified all 8 candidates via
`verify_slug()`, plus hyphenated variants matching the `linkedin_slug` naming convention already
used elsewhere in `companies.yaml`, in case the original slug guesses were just formatted wrong:

| Company | Slug(s) tried | Result |
|---|---|---|
| AppsFlyer | `appsflyer`, `apps-flyer` | 404 |
| Fiverr | `fiverr` | 404 |
| Cato Networks | `catonetworks`, `cato-networks` | 404 |
| ironSource | `ironsource`, `iron-source`, `is` | 404 |
| AudioCodes | `audiocodes`, `audio-codes` | 404 |
| Allot | `allot`, `allot-communications` | 404 |
| Radware | `radware` | 404 |
| Kaltura | `kaltura` | 404 |

Every result was a genuine `{"ok":false,"error":"Document not found"}` from Lever's own API — not
a network error. The "Confirmed" label on AppsFlyer was never actually true.

**Decision: retire, don't widen the search.** Unlike ILS-031's Comeet investigation (which had a
concrete positive signal to chase — a real meta tag confirming an actual embed), there's no
equivalent lead here to justify checking the remaining ~34 companies in the roster against a P3
ticket with an already-demonstrated 0/8 hit rate. `config/loader.py::get_lever_companies()`,
`scrapers/lever.py`, `job_boards_agent.py::_run_lever()`, and the `verify-lever` CLI command all
remain exactly as they are — harmless, fully-wired infrastructure with nothing currently
configured to use it. `docs/SPEC.md`'s "Confirmed Lever companies" table and a stale
`lever_slug: appsflyer   # confirmed` example elsewhere in the same file were both corrected to
state the real, disproven outcome instead of the original false claim.

**Not in scope:** no code changes — `get_lever_companies()`, `scrapers/lever.py`,
`_run_lever()`, and `verify-lever` are untouched. If a company that genuinely uses Lever is
identified in the future, adding its `lever_slug` to `companies.yaml` is all that's needed.

---

### ILS-036 — Missing regression tests: security-property test-coverage gaps (expanded scope)

**Status:** DONE — items 1/2/3/5 shipped; item 4 split into ILS-038
**Priority:** P2

**Background:** Surfaced during a full-codebase security review (2026-07-23) and a follow-up
Cowork analysis of the same codebase. Neither pass found a live HIGH/MEDIUM-confidence
vulnerability, but several correctness properties the review leaned on rest on static code
reading, not on tests that would catch a future regression. Five items, in scope order:

1. **`_safe_slug()` path traversal (`agents/analyser_agent.py:95`)** — strips all non-alphanumeric
   characters to `_` before the result is used in `analyses/job_{id}_{company}_{role}.docx`,
   which is why a scraped company/title containing `../` can't escape the `analyses/` directory.
   Zero test coverage exists for this function (`grep -rn "_safe_slug" tests/` returns nothing).
2. **SQL injection safety in `storage/db.py`/`storage/exporter.py`** — every query currently uses
   `?` parameterized placeholders, including the one f-string-built query
   (`storage/exporter.py:101`, which only interpolates a hardcoded `WHERE`-clause skeleton, never
   a value). Safety is incidental to "every query happens to use placeholders today," not
   enforced by any test that would fail if a future change reintroduced string-interpolated
   values.
3. **Telegram HTML-escaping regression guard (`notifications/telegram.py`)** — verified directly
   that every place scraped/external content is interpolated into an HTML-`parse_mode` message
   (job titles, company names, URLs, degraded-company names, file paths) is already wrapped in
   `html.escape()` — correct today, but nothing enforces it stays that way as the three
   message-building functions (`send_instant_alert`, `send_digest`, `send_tailor_complete`)
   evolve. Some escaping tests already exist (ILS-022, ILS-030) but don't cover a `<script>`
   payload or an unclosed `<b>` tag specifically, and don't cover all three functions uniformly.
4. **Generalize the ILS-033 placeholder-truthiness pattern beyond Firecrawl** — audited every
   `is_available()`-equivalent check (`bool(os.getenv(...))` with no value inspection) in the
   codebase. **Findings — the pattern is broader than just Firecrawl:**
   - `mcp/firecrawl.py::is_available()` — the original, already-known instance (optional key).
   - `startup_check.py::_check_env_vars()` (line 189, `if value:`) — same truthiness-only shape,
     applied to all 4 **required** env vars (`APIFY_TOKEN`, `ANTHROPIC_API_KEY`,
     `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`). An unedited `.env.example` placeholder
     (`your_token_here`, etc.) would be reported as "present" — startup checks would pass while
     the value is actually unconfigured. Different consequence than Firecrawl's silent
     pre-network crash (these would fail loudly against the real Telegram/Apify APIs with a 401),
     but the same root shape of bug.
   - `agents/enrichment_agent.py:266` (`if not api_key:`) — same truthiness check for
     `ANTHROPIC_API_KEY`; a left-in placeholder would reach `anthropic.AsyncAnthropic()` and fail
     loudly at the first real API call, not silently.
   - **Decision (2026-07-23): defer, don't bundle.** A shared `is_placeholder_value()`-style
     helper is real production code touching startup validation — the gate for every real
     scheduled run — and deserves its own plan-gate rather than riding along inside a
     test-addition ticket. Split out to **ILS-038** (own scope questions, own plan-gate, own
     `/qa-gate` requirement). This item ships in ILS-036 as a hardening test against the one
     instance that already has a known fix path (`mcp/firecrawl.py::is_available()`) only — see
     ILS-038 for the broader design work.
5. **Secret-leakage-in-logs test (`logging_config.py::log_scrape_error()`)** — lower confidence
   than the others, no confirmed live bug, cheap insurance. `log_scrape_error()` logs `str(exc)`
   for every scrape failure. Add a test simulating a failed request carrying a real-looking
   `Authorization: Bearer <fake-key>` header and assert that value never appears in the captured
   `errors.log` output — protects against a future change that logs a full request/response
   object instead of just the exception message.

**Acceptance criteria:**
- [x] New tests for `_safe_slug()` covering: path-traversal sequences (`../`, `..\\`, absolute
      paths), null bytes, and other non-alphanumeric input — confirm output never contains `/`,
      `\`, or `..` (`tests/unit/test_analyser_agent.py`, 9 new tests)
- [x] New regression test(s) in `tests/unit/test_db.py` that pass a value containing a SQL
      metacharacter (e.g. `'; DROP TABLE jobs; --`) through DB-layer functions taking
      user/scraped-derived input (`upsert_job`, `get_company_id`, `update_job_status`,
      `get_existing_relevance_scores`) and assert it is stored/queried literally, never executed
      as SQL (table still exists and is queryable afterward) — 4 new tests
- [x] New tests in `tests/unit/test_telegram.py` for `send_instant_alert`, `send_digest`, and
      `send_tailor_complete`, each constructed with a `<script>alert(1)</script>` payload and an
      unclosed `<b>` tag in a scraped/external field, using the existing `respx`-mock-and-capture
      pattern (see ILS-030's `test_digest_flags_degraded_companies`) to assert the real captured
      outgoing text has the dangerous characters escaped — 3 new tests
- [x] Audit of `is_available()`-equivalent functions completed and documented above (see
      Background item 4) — shared-helper implementation explicitly gated on the user's sign-off, not
      bundled into this ticket's default scope; a hardening test added for the existing
      `mcp/firecrawl.py::is_available()` regardless of that decision (1 new test — pins the
      known-gap behavior explicitly so a future fix is a visible, deliberate diff here)
- [x] New test in `tests/unit/test_logging_config.py` confirming a fake `Authorization: Bearer`
      value never appears in `log_scrape_error()`'s captured log output — 1 new test
- [x] Existing test count (see `docs/SPEC.md`'s header) updated: 332 → 350 (18 new tests)
- [x] Self-verification tier for items 1, 2, 3, 5 (pure test-addition, no production code change)
      — no `/qa-gate` role-switch required per `CLAUDE.md`'s scoped QA-pass rules, but still
      mutation-tested per the same rigor bar: each item's underlying protection (`_safe_slug()`'s
      regex, `update_job_status`'s parameterization, all three `html.escape()` call sites,
      `log_scrape_error()`'s exception-only logging) was temporarily broken, confirmed the
      relevant new test(s) failed with a clear message, restored, confirmed green again — see
      QA-gate findings recorded separately for full evidence
- [x] Item 4's shared-helper design — **split into ILS-038**, per the user's explicit decision
      (defer, don't bundle); only the hardening test against the existing
      `mcp/firecrawl.py::is_available()` instance shipped in this ticket

**Implementation status (2026-07-23, merged to `main`):** items 1, 2, 3, 5 fully implemented,
mutation-tested, and passing (18 new tests, full suite 332→350, all green). Merged via
`--no-ff` from `test/ils-036-security-regression-tests`. Item 4's audit is complete and documented
above; the proposed shared-helper code change is deferred to **ILS-038**, its own ticket with its
own plan-gate, rather than bundled here.

**Not in scope:** no production code changes made for items 1, 2, 3, 5 — the review found the
underlying code already correct in each case; this ticket is purely about closing the
test-coverage gap so that correctness is enforced going forward, not just true today by
inspection. Item 4's helper is entirely out of this ticket's scope — see ILS-038.

---

### ILS-037 — Missing regression tests for four documented Critical Implementation Rules

**Status:** DONE
**Priority:** P2

**Background:** the test suite is generally thorough (dedup/source-priority, seniority filtering,
geo logic, and "only score new jobs" are all well covered), but four specific behaviors that
`CLAUDE.md` documents as hard rules — several phrased in a way that implies they were learned from
a real past bug — have zero direct test coverage confirming they still hold.

- **SQLite lock retry** (`storage/db.py::_retry()`, line 87) — real implementation: 5 attempts,
  500ms backoff, re-raises after exhausting retries, matching `CLAUDE.md`'s documented rule
  exactly. No test simulates a locked DB to confirm the retry count, backoff, or eventual-failure
  behavior.
- **Prompt caching on the scoring call** (`agents/enrichment_agent.py:299`,
  `"cache_control": {"type": "ephemeral"}`) — matches `CLAUDE.md`'s "always set... do not skip"
  rule. No test asserts this is actually present in the constructed API payload.
- **`job_id`-as-array-index scoring mapping** (`agents/enrichment_agent.py:283` sets
  `"job_id": str(idx)`; line 311 maps `score_map` back by that same key) — the documented fix for
  a real past bug (long URLs as `job_id` inflating token count and truncating Claude's response).
  No test constructs a batch and confirms the index-keyed response maps back to the correct job.
- **Apify retry-once-then-skip** (`docs/SPEC.md`'s failure-behavior table: "Apify Actor error →
  Retry once after 30s → skip query") — no test in `test_apify_client.py` confirms this retries
  exactly once (not zero, not indefinitely) and skips cleanly rather than crashing once exhausted.

**Acceptance criteria:**
- [x] Test for `_retry()`: simulate `sqlite3.OperationalError` on first N calls, confirm it
      retries up to 5 times with the documented backoff, and confirm it re-raises (doesn't
      silently swallow) once exhausted — 2 new tests in `tests/unit/test_db.py`
      (`test_retry_succeeds_after_transient_lock`, `test_retry_attempts_exactly_5_then_reraises`)
- [x] Test confirming the scoring API call payload includes `cache_control: {"type": "ephemeral"}`
      on the system prompt block — 1 new test in `tests/unit/test_enrichment.py`
- [x] Test constructing a multi-job batch, mocking a Claude response keyed by array index, and
      confirming `score_map` correctly maps each score back to the right job — including an edge
      case where indices are out of the expected range or missing, to confirm it fails gracefully
      rather than silently misassigning — 1 new test in `tests/unit/test_enrichment.py`
- [x] Test for Apify's retry-once-then-skip: mock a first failure + second failure, confirm
      exactly one retry attempt (not zero, not more) and a clean skip afterward, not a crash —
      1 new test in `tests/unit/test_apify_client.py`
- [x] Existing test count (see `docs/SPEC.md`'s header) updated: 350 → 355 (5 new tests)
- [x] Self-verification tier (pure test-addition, no production code change) — mutation-tested per
      this project's rigor bar: each behavior (the retry-count guard, `_retry()`'s attempt-cap,
      `cache_control`, the index-keyed `score_map` mapping, Apify's retry-loop bound) was
      temporarily broken, the relevant test failed with a clear message every time, then restored
      and reconfirmed green

**Verification note — all four behaviors confirmed correct, no bug found.** Mutation-testing
surfaced no actual bug in any of the four; each test failed only when the underlying protection
was deliberately broken, and passed cleanly once restored. All four Critical Implementation Rules
in `CLAUDE.md` are now enforced by a real regression test, not just documented.

**Implementation status (2026-07-23):** fully implemented, mutation-tested, merged to `main` via
`--no-ff` from `test/ils-037-reliability-regression-tests`.

**Not in scope:** no production code changes made — all four behaviors were confirmed correct by
direct code inspection and mutation-testing; this ticket enforces that correctness going forward,
it doesn't fix anything that was broken.

---

### ILS-038 — Shared placeholder-value detection to harden startup/API-key validation

**Status:** DONE
**Priority:** P2

**Background:** ILS-036's audit (item 4) found the ILS-033 placeholder-truthiness pattern isn't
unique to Firecrawl. Two more instances: `startup_check.py::_check_env_vars()` (line 189,
`if value:`) for all 4 required env vars, and `agents/enrichment_agent.py:266`
(`if not api_key:`) for `ANTHROPIC_API_KEY`. Both currently fail loudly (real 401s) rather than
silently like Firecrawl's case — lower severity than the original incident, but the same root
shape of bug: an unedited `.env.example` placeholder passes a truthiness check as "configured."

**Proposed direction (not decided/built here):** a shared `is_placeholder_value(value: str | None)
-> bool` helper checking against known `.env.example` placeholder strings, used to harden the 2-3
existing truthiness checks.

**Real risk to design around carefully, not the reason to rush this:** `startup_check.py` gates
every real scheduled run. A poorly-designed detection helper risks false-positiving on a
legitimate real value and blocking a real run — worse than today's silent gap, not better. Needs
exact-match-only design (never fuzzy/substring matching against real key formats) and real test
coverage proving it never false-positives on realistic Apify/Anthropic/Telegram key shapes before
it's trusted to gate anything.

**Scope questions for the plan-gate:**
- Exact-match only against a fixed list of known `.env.example` placeholder strings, or a broader
  heuristic (e.g. "starts with `your_`")? Exact-match is safer but only catches placeholders
  matching what's in `.env.example` today.
- New shared module, or alongside existing config-reading logic in `config/loader.py`?
- Harden just the 3 known instances, or make this a systematic pattern applied to all API-key
  reads going forward?

**Hard constraint:** no implementation until an explicit plan-gate with the user — this is a real
production-code change touching startup validation, requires a full `/qa-gate` per `CLAUDE.md`'s
own scoped QA-pass default.

**Plan-gate resolved (2026-07-23, the user's decisions):**
- **Match strategy:** exact-match only, against the fixed list of known `.env.example` placeholder
  strings (`your_token_here`, `your_key_here`, `your_bot_token_here`, `your_chat_id_here`) — no
  substring/prefix heuristic, to eliminate any risk of false-positiving on a real key.
- **Module location:** new shared module (`config/validation.py`), not folded into
  `config/loader.py`.
- **Scope:** harden exactly the 3 known instances found by ILS-036's audit — `mcp/firecrawl.py`'s
  `is_available()`, `startup_check.py::_check_env_vars()`, `agents/enrichment_agent.py`'s
  `ANTHROPIC_API_KEY` read. Not a systematic house-rule rollout to all future key reads.

Ready for implementation.

**Acceptance criteria:**
- [x] `config/validation.py::is_placeholder_value()` added — exact-match only against the 4 known
      `.env.example` placeholder strings; `None`/empty string also return `True`
- [x] All 3 call sites updated to use the helper; each site's "not configured" behavior
      (Firecrawl skips cleanly, `startup_check` fails loudly, `enrichment_agent` fails loudly)
      unchanged — only what counts as "not configured" widened
- [x] Helper unit tests: all 4 known placeholders → `True`; empty/`None` → `True`; realistic real
      key shapes for Apify/Anthropic/Telegram bot token/Telegram chat ID → `False`
- [x] Regression tests at all 3 call sites confirming a placeholder is now caught (previously
      passed the bare truthiness check) — includes updating ILS-036's own
      `test_is_available_true_even_for_known_placeholder_value`, which had deliberately pinned
      the buggy behavior, to assert the fixed behavior instead
- [x] Independent QA-gate pass (mutation-tested, real-key-shape adversarial check) — ACCEPT,
      not self-verification, per this ticket's own hard constraint
- [x] Merged to `main`

**Implementation status (2026-07-23, merged to `main`):** `config/validation.py` added with the exact-match helper (4 known placeholder
strings, `None`/empty also `True`). All 3 call sites updated: `mcp/firecrawl.py::is_available()`,
`startup_check.py::_check_env_vars()`, `agents/enrichment_agent.py`'s `ANTHROPIC_API_KEY` check —
`scrape_url()`'s own separate `FIRECRAWL_API_KEY` check was explicitly left untouched, since it's
not one of the 3 scoped instances. 9 new tests in `tests/unit/test_validation.py`, 1 new
regression test each in `tests/unit/test_startup.py` and `tests/unit/test_enrichment.py`, and
ILS-036's `test_is_available_true_even_for_known_placeholder_value` renamed/flipped to
`test_is_available_false_for_known_placeholder_value` now that the gap it pinned is closed. Full
suite: 347→358, all passing. **Known scope boundary, not a gap to silently assume closed:** the
exact-match design does not catch the literal ILS-033 incident value shape (a placeholder with a
trailing inline comment appended, e.g. `"your_key_here   # optional — leave blank..."`) — pinned
explicitly in `test_placeholder_with_trailing_comment_not_flagged`. This is the deliberate
trade-off of the plan-gate's exact-match-only decision (accepting a narrower catch surface in
exchange for zero false-positive risk on real keys), not an oversight — flagging it so it's not
mistaken for full closure of ILS-033's exact failure mode. **QA-gate (explicit role-switch, ACCEPT):**
independent full-suite run (358 passing); mutation-tested the helper (forced `is_placeholder_value()`
to always return `False`, confirmed 5 directly-dependent tests failed with clear messages, restored,
confirmed green again) — this caught a real test-quality gap in Developer's own
`test_scoring_skipped_for_placeholder_api_key`, which passed even under the mutation because
`enrichment_agent.py`'s existing API-error fallback produces the same final score for a real failed
call as for a properly-skipped one; strengthened to assert `anthropic.AsyncAnthropic` is never
instantiated, now correctly fails under the same mutation. Adversarial check against realistic
Apify/Anthropic/Telegram key shapes plus near-miss placeholder variants (case, whitespace, trailing
comment) — no false positives found. Test count 347→358. Merged to `main` via `--no-ff` from
`fix/ils-038-placeholder-detection` (`a7dacc4`).

---

### ILS-039 — Digest shows raw UTC time instead of local time; degraded-company flag reads too technical

**Status:** DONE
**Priority:** P2

**Background:** Two real usability issues found from an actual production digest (2026-07-23, Thu
05:00 shown): "1 companies failing repeatedly: Armis — check `python main.py list-companies`".

**Issue 1 — timezone bug**, confirmed via direct code trace, not a scheduling problem.
`agents/orchestrator.py:99` sets `started_at = datetime.now(timezone.utc).isoformat()` —
explicitly UTC. `send_digest()`'s `date_str = dt.strftime("%a %d %b %Y · %H:%M")` formats that
same UTC value with no conversion to local time. Israel is UTC+3 (IDT) in July, so a run that
genuinely fired at the scheduled 08:00 local time gets recorded as 05:00 UTC and displayed as
05:00, unconverted — the pipeline runs exactly on schedule, only the displayed clock is wrong.

**Issue 2 — degraded-company flag wording is too technical for a quick phone glance.** Current:
`f"\n⚠️ {len(...)} companies failing repeatedly: {names} — check <code>python main.py
list-companies</code>"`. Two problems: no singular/plural handling ("1 companies" reads wrong),
and the trailing raw CLI command reference is developer-facing noise in a notification meant for
a quick glance, not something actionable from a phone.

**Fix 1:** convert `started_at` to Israel local time before formatting, using
`zoneinfo.ZoneInfo("Asia/Jerusalem")` (stdlib, Python 3.9+, correctly handles the IDT/IST seasonal
transition automatically — not a hardcoded fixed UTC+3 offset, which would break in winter).

**Fix 2:** fix the pluralization ("1 company" vs "N companies") and drop the raw CLI command
reference — reword to read naturally at a glance (e.g. "⚠️ Armis has been failing to scrape
repeatedly" for one, "⚠️ 3 companies have been failing to scrape repeatedly: Armis, X, Y" for
several).

**Acceptance criteria:**
- [x] `send_digest()` converts `started_at` to `Asia/Jerusalem` local time via `zoneinfo` before
      formatting `date_str`
- [x] Degraded-company section correctly pluralizes singular vs. plural (`"{name} has been failing
      to scrape repeatedly"` / `"{N} companies have been failing to scrape repeatedly: {names}"`)
      and drops the raw CLI command reference
- [x] Existing `test_digest_flags_degraded_companies`/`test_digest_omits_degraded_section_when_empty`
      (ILS-030) updated for the new wording
- [x] New test: singular case (`degraded_companies=["Armis"]`) → correct singular phrasing
      (`test_digest_flags_single_degraded_company_singular`)
- [x] New test: `date_str` reflects local Israel time, not raw UTC — `05:00:00Z` (UTC) correctly
      displays as `08:00` (IDT) (`test_digest_shows_local_israel_time_not_utc`)
- [x] Existing test count (see `docs/SPEC.md`'s header) updated: 355 → 357 (2 new tests)
- [x] Self-verification tier (display-only logic reading already-computed values, no DB writes, no
      idempotency/dedup path touched) — mutation-tested: reverted the timezone conversion back to
      raw UTC → the new test failed cleanly (`assert '08:00' in '...05:00'` → false); reverted the
      pluralization fix back to the flat `{N} companies` form → the singular test failed cleanly
      (`assert 'Armis has been...' in '...1 companies have been...'`); both restored, full suite
      green again

**Implementation status (2026-07-23):** fully implemented and mutation-tested, merged to `main`
via `--no-ff` from `fix/ils-039-digest-readability`.

**Not in scope:** no changes to `agents/orchestrator.py`'s UTC-based `started_at` storage (correct
as-is — UTC is the right internal representation; only the digest's *display* needs local-time
conversion) or to any other notification function.

---

### ILS-040 — Retire AllJobs and Drushim entirely (dead code, never wired into a real run)

**Status:** DONE
**Priority:** P2

**Background:** `agents/job_boards_agent.py`'s `run()` never actually calls `_run_alljobs()`/
`_run_drushim()` — they're real, implemented functions that have simply never been invoked
(confirmed: `run()`'s gathered tasks only include `_run_greenhouse()` and `_run_lever()`). Zero
real usage, zero DB rows with `source='alljobs'` or `source='drushim'` ever written.

**Decision (the user, 2026-07-23): fully remove this dead code, rather than leave it as unused
infrastructure.** Different call than ILS-034 made for Lever, which stays as harmless-but-present
infrastructure since it might get a real candidate later — AllJobs/Drushim get no such
benefit-of-the-doubt: implemented, never wired in, no plan to wire them in.

**Scope (21 files referencing AllJobs/Drushim, full sweep, no partial removal):**
- `scrapers/alljobs.py`, `scrapers/drushim.py` — deleted entirely
- `tests/fixtures/sample_alljobs.html`, `tests/fixtures/sample_drushim.html` — deleted
- `agents/job_boards_agent.py` — `_run_alljobs()`/`_run_drushim()` removed, dead imports removed,
  module docstring updated to Greenhouse + Lever only
- `agents/orchestrator.py:159` — per-source counting loop narrowed to
  `("greenhouse", "lever")` (this is also what makes the digest stop showing a 0-count line for
  AllJobs/Drushim — `send_digest()` itself has no hardcoded source list, it just iterates whatever
  keys `RunSummary.sources` actually contains)
- `tests/integration/test_job_boards_scrapers.py` — all AllJobs/Drushim-specific tests removed
- `tests/unit/test_telegram.py`, `test_db.py`, `test_enrichment.py`, `test_models.py`,
  `tests/integration/test_orchestrator.py` — incidental AllJobs/Drushim references (mostly just
  example source-string values in fixtures, not dedicated behavior tests) updated to use a
  still-valid source instead; assertions that specifically checked for now-removed sources'
  presence/absence updated or removed
- `storage/models.py` — `JobPosting.source`'s validator enum narrowed (no existing DB rows use
  these values, confirmed safe)
- `agents/enrichment_agent.py` — `alljobs`/`drushim` dropped from `SOURCE_PRIORITY`
- `CLAUDE.md` — opening line and source-priority rule updated to reflect removal, not "disabled"
- `docs/SPEC.md`, `docs/PRD.md`, `README.md` — swept for stale references (goals list, source
  tables, architecture diagrams, file trees, roadmap/appendix mentions) — corrected to reflect
  real removal, not "deferred to v1.1"
- `main.py` — two `verify-greenhouse`/`verify-lever` CLI echo lines claiming failed slugs "fall
  back to LinkedIn/AllJobs automatically" (never actually true, and now definitely stale) —
  corrected to LinkedIn only

**Acceptance criteria:**
- [x] All 21 files swept, no partial removal
- [x] `python -m pytest tests/ -v --tb=short` — full suite passes, count updated: 357 → 347
      (10 dedicated tests removed, all incidental references updated, no other regressions)
- [x] `python main.py run --dry-run` — completed `status=success`, no AllJobs/Drushim references
      anywhere in output
- [x] Final grep sweep confirms `alljobs`/`drushim` (case-insensitive) appear **only** in
      `docs/SPEC.md`'s historical changelog entries and this ticket's own entry — nowhere in live
      code, active docs sections, or the test suite

**Judgment call flagged for confirmation:** `docs/TICKETS.md`'s own pre-existing historical ticket
entries (ILS-001, ILS-005, ILS-015) also mention AllJobs/Drushim, describing what was accurate
when those tickets closed. Treated the same as `docs/SPEC.md`'s changelog — historical record, not
rewritten — consistent with this project's established convention (e.g. ILS-007's test count was
left as a valid historical snapshot rather than corrected, earlier this session). The instruction
named only `docs/SPEC.md`'s changelog as the explicit exemption, so flagging this extension of the
same principle rather than deciding it silently.

**Found but out of scope, flagged not fixed:** `scrapers/utils.py::parse_relative_date()` now has
no live caller either — its only real callers were the two retired scrapers. It wasn't among the
21 files originally scoped here, and removing it would be scope creep beyond what was authorized.
Left in place with its existing test coverage intact; a decision on whether to also retire it (or
keep it for a future HTML-based source) is for its own ticket, not bundled into this one.

**Verification tier:** self-verification — not a DB-write or idempotency-logic change itself, but
given the breadth of the sweep, careful final-grep verification was performed before reporting
done (see above).

**Not in scope:** Lever (`ILS-034` left it exactly as-is — still runs, still a harmless no-op, no
code change here). `docs/SPEC.md`'s historical changelog entries are a historical record and are
not rewritten.

### ILS-041 — Expand company roster: add 8 Israeli unicorns not currently tracked

**Status:** DONE
**Priority:** P2

**Background:** roster was fixed at 42 companies. The user asked to enlarge it with real, current,
valuable Israeli hi-tech companies ("most valuable / scrappable"). Researched via web search
(2026-07-23) and cross-checked against the existing 42-name list in `config/companies.yaml` to
exclude duplicates (Cato Networks, Transmit Security, and Lightricks were already present and are
excluded from this batch).

**Candidates (user-approved set — the "8 unicorns" option, multinationals with harder-to-scrape
global career portals were explicitly declined):**
StarkWare Industries, Moon Active, DriveNets, Hibob, Earnix, Next Silicon, StoreDot, Decart.

**Why this set over the multinational alternative:** these are Israeli-native scale-ups, which —
based on this roster's existing pattern — are more likely to run a dedicated, simpler careers page
or a known ATS (Greenhouse/Lever/Comeet) that this pipeline's existing scrapers already handle,
rather than a large generic global Workday-style portal with heavy location filtering.

**Scope:**
1. For each of the 8 companies, live-verify (not assume) the real careers page URL and LinkedIn
   company slug — same live-verification discipline as ILS-034's Lever check and ILS-031/ILS-035's
   Aqua Security DOM checks. Do not fabricate a `linkedin_slug` from a guessed naming convention;
   confirm it resolves to the real company page.
2. If a company's careers page is backed by Greenhouse or Lever, add the matching
   `greenhouse_slug`/`lever_slug` field (per the existing pattern already used by 5 companies) and
   verify it live the same way ILS-034 verified (and disproved) its 8 Lever candidates — do not
   assume a slug guess resolves.
3. Append entries to `config/companies.yaml` following the existing schema (`name`,
   `careers_url`, `linkedin_slug`, `scraper: full` or `linkedin_only` with an inline ATS comment
   per the existing convention, e.g. `# Workday ATS`).
4. For each newly added company, run `python main.py run --company "<name>"` (already
   allow-listed) to confirm it scrapes without error before declaring the entry good — a company
   that can't be verified this way should be flagged back to the user, not silently added anyway.
5. Update `docs/SPEC.md`'s changelog with a new version entry and `docs/TICKETS.md`'s status
   table.

**Not in scope:** the 4-multinational alternative set (NVIDIA/Google/Microsoft/Applied Materials
Israel) — explicitly declined by the user in favor of the unicorn set; scraper-code changes — this
ticket only adds config entries, using the pipeline's existing scraping strategies as-is.

**Verification tier:** self-verification (config-only change, no DB schema/write-path change) —
but held to the same rigor as a declared QA phase per `CLAUDE.md`: every URL/slug live-checked,
every new company smoke-tested via `--company`, not just added on the strength of a web search.

**Acceptance criteria:**
- [x] All 8 `linkedin_slug` values live-verified to resolve to the real company's LinkedIn page
- [x] All 8 `careers_url` values live-verified as the real, current careers page
- [x] All 8 checked directly against Greenhouse's/Lever's public APIs for ATS backing (none found —
      no `greenhouse_slug`/`lever_slug` added)
- [x] All 8 smoke-tested via `python main.py run --company "<name>"`, with actual stored row
      content inspected (not just the summary log line) before declaring any entry good
- [x] Entries that failed verification flagged rather than silently added
- [x] Merged to `main`

**Implementation status (2026-07-23, merged to `main`):**
all 8 companies added to `config/companies.yaml`. **Finding: all 8 failed `scraper: full`
verification** — every one's careers-page scrape returned nav/filter-menu chrome as fake job
titles (`"Careers"`, `"VIEW OPEN POSITIONS"`, `"MORE INFO"`, `"submit your cv"`, and for Earnix,
its own country/department filter-menu text) with `location_raw` empty on every row. This was
missed on the first pass for 3 of the 8 (StarkWare, Moon Active, DriveNets) by trusting the
plausible-looking summary log line ("N new jobs") alone — only caught by going back and
inspecting the actual DB rows for all 8, the same rigor already applied to the other 5. Decart's
Ashby-hosted board returned a clean 0 (not garbage) across all 3 scrape strategies — flagged
rather than trusted anyway, per the ticket's own no-silent-add rule. All 8 corrected to
`scraper: linkedin_only`, matching the existing pattern for Check Point/CyberArk/Amdocs's
unscrapable Workday portals, each with an inline comment recording what was actually observed.
All garbage rows deleted from the local DB before commit. **Not verified this session:** the
`linkedin_only` path's actual output, since LinkedIn scraping is currently disabled in this
environment (Apify limit reached) — only the slugs' existence was confirmed, not that scraping
them surfaces real jobs for these companies — the user's explicit decision was to merge anyway (these
8 sit at zero results until LinkedIn scraping is re-enabled per ILS-029, no risk in the meantime).
Full test suite unaffected (347 passing, no test changes — config-only). Merged to `main` via
`--no-ff` from `feature/ils-041-expand-roster` (`e9aa335`).

---

### ILS-042 — `--company`-scoped runs unconditionally send a full production Telegram digest

**Status:** DONE
**Priority:** P2

**Background:** surfaced 2026-07-23 when the user received 7 near-identical "Run complete" Telegram
digests within a 2-minute window (12:15–12:17), each showing plausible-but-confusing per-run
job/source counts and the recurring degraded-company flag for Armis. Root cause traced directly
(not guessed) to `agents/orchestrator.py:236-237`:

```python
if run_status == "success":
    await send_digest(summary)
```

This fires unconditionally at the end of `run()` regardless of whether `single_company` was set.
The immediate trigger was ILS-041's own prompt, which instructed 8 separate
`python main.py run --company "<name>"` smoke-test invocations — each one is a real pipeline run
that writes to the DB, calls real Apify/Claude APIs, and (per this bug) sends a real Telegram
digest, even though `--company` exists specifically as a scoped, low-stakes dev/QA tool (it's
auto-approved in `.claude/settings.json`, unlike the bare `run` command, which is gated behind
confirmation precisely because it "hits Apify + Claude API, costs money").

**No data-integrity risk from this** — `INSERT OR IGNORE` idempotent writes mean the repeated
scoped runs did not create duplicate DB rows. This is purely a notification-noise / cost-hygiene
issue, not a correctness bug.

**Decision (the user, 2026-07-23):** suppress the Telegram digest specifically when `--company` is
used. Full/scheduled runs (bare `run`, `run --dashboard`) keep sending digests exactly as today —
no change to production notification behavior. Considered and rejected: an opt-out
`--no-notify` flag (same "must remember to use it" failure shape as the ILS-033 placeholder bug
this project has already been burned by) and leaving it as-is (noise would recur on the next
multi-company testing round).

**Fix:** in `agents/orchestrator.py::run()`, keep `write_run(final_run, db_path)` unconditional
(DB run-history bookkeeping is still useful for scoped test runs) but gate only the
`send_digest(summary)` call on `not single_company` in addition to the existing
`run_status == "success"` check.

**Test coverage:** a new test confirming `send_digest` is NOT called when `single_company` is
passed to `run()`, alongside the existing coverage confirming it IS called for a normal full run.
Mutation-tested per this ticket's own tier (see below): temporarily remove the new guard, confirm
the new test fails with a clear message, restore, confirm green again.

**Verification tier:** self-verification — not a DB-write/idempotency/migration/CV-Tailor change
(same tier as ILS-039's digest fix, which this closely resembles), but held to the same
mutation-testing rigor.

**Acceptance criteria:**
- [x] `agents/orchestrator.py`'s digest-send condition gated on `not single_company` in addition
      to `run_status == "success"`; `write_run(...)` left unconditional
- [x] New test `test_single_company_run_does_not_send_digest` confirming no digest is sent for a
      `--company`-scoped run, alongside existing coverage for the unscoped success/failure cases
- [x] Mutation-tested: guard reverted, new test failed with a clear assertion, restored, full
      suite green again
- [x] Full suite passes (358→359)
- [x] Merged to `main`

**Implementation status (2026-07-23, merged to `main`):** one-line condition change in
`agents/orchestrator.py::run()` — `if run_status == "success" and not single_company:`. One new
integration test in `tests/integration/test_orchestrator.py`. Mutation-tested: reverted the guard
to the unconditional version, confirmed the new test failed with a clear message (`digests_sent`
non-empty when it should be `[]`), restored, confirmed 359 passing again. Self-verification tier
per this ticket's own scope (control-flow fix, no DB write-path change), held to full
mutation-testing rigor as required. Merged to `main` via `--no-ff` from
`fix/ils-042-suppress-digest-for-company-runs` (`07dbd9d`).

---

### ILS-043 — Investigate careers_page scraping data quality across the existing roster (nav/UI chrome scraped as fake job titles)

**Status:** DONE (investigation only, as originally scoped — no code changes; see recommended
follow-up fix ticket(s) below, not yet opened)
**Priority:** P1

**Background:** surfaced 2026-07-23 while answering the user's "why don't I see positions" question.
Direct DB inspection (`data/il-job-scraper.db`, 513 total jobs) found this is not isolated to
ILS-041's 8 new companies — it's hitting a real chunk of the existing 42-company roster too, and
in several cases is producing zero usable signal at all.

Of 16 companies with any `careers_page` rows, **10 have zero jobs scoring above 0.3** (i.e. every
row Claude scored is effectively noise): Sisense, Cellebrite, ironSource, Radware, monday.com,
JFrog, Aqua Security (see caveat below), Transmit Security, Perion, Kaltura. Sample titles show
the exact same failure shape ILS-024/ILS-031 diagnosed for Aqua Security — nav/menu/marketing
chrome extracted as a job title, e.g.: Sisense → `"View all open roles"`, `"Career"`,
`"Customer care"`, `"People"`; ironSource → `"See open positions"`, `"Work with us"`, `"Unity
cares"`; Radware → `"@RadwareJobs"`, `"RadwareCareers"`, `"“Radware Innovation Center”
(RIC)"`; Cellebrite → `"Solutions"`, `"Analyst"`, `"Examiners"`; JFrog → `"R&D"`, `"Sales"`,
`"Strategy"`; Transmit Security → `"Back to Careers"`. `location_raw` is empty on every one of
these rows.

**Confirmed live (current code), not just historical debt:** Sisense's and Cellebrite's rows are
both from the most recent run (`scraped_at` 2026-07-23 05:01:25) — this is today's live scraper
output, not stale pre-fix data sitting around. Radware's is from 2026-07-22 19:13:34, also recent.
ironSource/JFrog/Transmit Security's rows are older (07-12, 06-30 respectively) and need a fresh
live re-check before assuming they're still broken today — `INSERT OR IGNORE` dedup means a
company that hasn't produced a *new* garbage URL recently won't show up with a fresh timestamp
even if it's still broken, so "old timestamp" isn't proof of "fixed."

**Aqua Security caveat — checked directly, likely NOT still broken:** its most recent row (id 456,
`scraped_at` 2026-07-22 20:19:24) is `"Senior Security Researcher"` — a correctly-extracted real
title, consistent with ILS-031/ILS-035's fix working. Aqua's zero-scoring/garbage rows in the DB
are older (id 447 from 19:13 the same day, id 423 from 07-16, id 282 from 06-25 — the last one
is literally the pre-ILS-020 full-blurb-concatenation shape ILS-024 first diagnosed). Read as
historical rows never purged, not a live regression — but flagging for confirmation rather than
quietly excluding, since id 447 (19:13, same day as the good extraction at 20:19) is close enough
in time to be worth a second look, not dismissed outright.

**Partial/mixed companies (real signal exists, but diluted by chrome):** SimilarWeb (44 rows, 17
zero-score, only 5 plausible), Wiz (28 rows, 14 zero-score, 2 plausible), eToro (16 rows, 9
zero-score, 3 plausible). Taboola and Outbrain, by contrast, look clean (17/23 and 3/3 plausible
respectively) — worth including as a "what does working look like" reference point during
investigation.

**Why this matters beyond noise:** these zero-score garbage rows still count toward the
`careers_page: N` digest line and `"N new jobs found"` headline, which is part of why the user
perceived "no positions" despite real jobs existing underneath — the signal is real but diluted,
and for the 10 fully-broken companies there's no signal at all currently reaching the digest or
`diff`/`dashboard` output.

**Scope — investigation only, same charter as ILS-024 (no fix implemented here):**
1. For each of the 10 fully-broken companies, live-inspect the real DOM (Playwright, same method
   as ILS-024/031/035) to determine the actual selector/extraction bug — confirm whether it's the
   same root-cause shape across companies (generic extraction strategy grabbing nav/menu anchors)
   or genuinely different per-site issues requiring separate fixes.
2. Re-verify ironSource/JFrog/Transmit Security live (not from stale DB rows) to confirm current
   status before scoping any fix.
3. Re-check Aqua Security's id-447 row specifically — confirm it's explained (e.g. a different job
   card shape on the page, a race/retry artifact) rather than silently assumed historical.
4. For the 3 partial/mixed companies (SimilarWeb, Wiz, eToro), determine whether the garbage rows
   share the same root cause as the fully-broken companies or are a separate, smaller-impact issue.
5. Do NOT fix anything yet — this ticket's output is a diagnosis + a recommended fix approach
   (per-company selector fixes, like ILS-031/035, vs. a generic hardening of the shared extraction
   strategy that would benefit all `scraper: full` companies at once) for the user's decision, same
   pattern as ILS-028/ILS-030's investigation-then-decision structure.

**Not in scope:** the separate, already-understood finding that no `careers_page` job currently
scores ≥ 0.7 (the instant-alert threshold) — that's a scoring-calibration question, not a
scraping-quality bug, and is a candidate for its own ticket if the user wants it addressed. Fixing any
of the diagnosed bugs — that's a follow-up ticket once this investigation's findings are reviewed.

**Investigated (2026-07-23) — live-verified via Playwright/httpx against the real sites, plus
direct re-inspection of `_extract_jobs_from_html()`/`_anchor_title()` in `agents/careers_agent.py`,
same discipline as ILS-024/031/035. Three distinct root-cause clusters found, all tracing back to
the same underlying gap: `_extract_jobs_from_html()`'s three hardcoded CSS-selector lists
(`job_containers`, `title_el`, `location_el`) were written for a small set of common career-page
shapes and don't match the DOM structure most of these companies' actual (often React/Vue SPA)
pages use.**

**Cluster A — real job anchors present, but caught alongside nav/social chrome, and the extracted
"title" is a malformed title+department+location concatenation (Wiz, eToro, Kaltura, SimilarWeb,
Aqua Security, JFrog-partial):** confirmed live for all of these — real, well-formed job anchors
*are* present in the fetched HTML (e.g. Kaltura's `DevOps Engineer`, Wiz's `Backend Engineer`),
but `_extract_jobs_from_html`'s job-container selector doesn't match these sites' real listing
containers, so it falls through to the loose fallback (`any <a href> whose href or text contains
"job"/"position"/"career"/"opening"/"role"`) — which also catches "Careers", "Pricing", "Get a
demo", and department/country nav anchors. For the real job anchors it does catch,
`_anchor_title()` finds no heading tag or `.pos_name`-equivalent on these sites (ILS-031/035's fix
was narrowly scoped to Aqua's specific Comeet markup), so it falls through to its own last-resort
"full anchor text" branch — concatenating title+department+location with no separator, e.g. Wiz's
`"Account Executive, Federal CivilianSales/Field SalesWashington, D.C."`. This also explains why
`location_raw` is empty on literally every row across every company investigated: the
`location_el` selector (`span.location, div.location, .job-location, span.city, .pos_location`)
never matches any of these sites either, so whatever location text exists gets absorbed into the
garbled title instead of being extracted separately. This is the same root-cause *shape* ILS-031
fixed for Aqua, recurring on every other site because the fix was necessarily narrow (Aqua-specific
markup), not because a new bug was introduced.

**Cluster B — no real job anchors present in the DOM at fetch time at all (ironSource, Radware,
Transmit Security, monday.com; Perion/Cellebrite likely the same, see below):** confirmed live for
ironSource (reproduced its exact 40 garbage titles — "See open positions", "Work with us",
"Unity cares", etc. — via a live httpx fetch through the real `_extract_jobs_from_html()`) and
Radware (reproduced its exact 11 garbage titles — "@RadwareJobs", "RadwareCareers", "CAREERS" —
the same way). Transmit Security and monday.com's fetched HTML contained only 2-4 total
job-related anchors, all nav links ("Careers", "Back to Careers") — no real listings anywhere in
the page at all. This is a different problem than Cluster A: it's not that the selectors miss the
right elements, it's that the real job data genuinely isn't in the DOM yet when we look — most
likely loaded via a client-side XHR/API call or a third-party embed (Greenhouse/Lever iframe-style
widget) that neither the fixed 3-second Playwright wait nor a raw httpx fetch ever triggers.
ironSource is confirmed **still broken today**, not stale historical debt (ticket's original
concern #2) — same for Radware.

**Sisense — a third, distinct bug, plus a likely render-timing factor:** live inspection found
Sisense's page *does* have real listings matching the hardcoded selector exactly
(`<div class="position">Manager, Information Technology</div>`, `Sr. Director, Field
Effectiveness`, `Director, Technical Solutions Engineering` — clean, correct text, confirmed 3/3
consistent across repeated fetches just now). But `_extract_jobs_from_html`'s title-extraction
logic only handles two cases — a nested heading-like child, or the container itself being an
anchor tag — and neither applies to `div.position` (the title is the container's own direct text,
no nesting needed). `title_el` ends up `None` and the loop silently `continue`s, dropping a
perfectly good, correctly-matched job. This is a clean, standalone bug distinct from Clusters A/B.
However, this doesn't fully explain the DB: today's actual production rows for Sisense (all
`scraped_at` 05:01:25) are 100% nav-garbage ("View all open roles", "Career", "People"), meaning
`job_containers` must have found *zero* matches at that specific run time, falling to the anchor
fallback instead — the opposite of what I found just now. The likely explanation is a render-timing
race: Playwright's fixed 3-second wait may not always be enough for Sisense's page to populate
`div.position` elements, so behavior can vary by page-load speed at fetch time. I could not
reproduce the failure directly (3/3 of my own attempts succeeded), so I'm flagging this as the
most consistent explanation rather than a proven one.

**Aqua Security id-447 — re-checked, not silently dismissed:** confirmed live that Aqua's page
produces clean, correctly-extracted titles today (matching id 456's `"Senior Security
Researcher"`), consistent with ILS-031/035's fix holding up. The older same-day id-447 row
(`"Ramat-Gan, Israel"` as the title, ~1hr earlier) is most consistent with the same render-timing
fragility documented above for Sisense — a job card that, on that specific fetch, didn't fully
render before the extraction ran, landing on a location-only fragment instead of the real title.
I don't have a way to directly reproduce the exact historical page state to prove this with
certainty; presenting it as the best-supported explanation given everything else observed, not a
confirmed root cause.

**Partial/mixed companies (SimilarWeb, Wiz, eToro) — same root cause as Cluster A, confirmed
directly:** live re-extraction on real fetched HTML for all three reproduced the exact mixed
pattern in the DB — genuine real job titles (concatenated with department/location, per Cluster A)
interleaved with the same handful of nav-anchor garbage. Not a separate, smaller issue — same bug,
just less severe on these sites because more real job anchors happen to satisfy the loose fallback
match than on the fully-broken companies.

**Blocked / could not verify live from this environment:** Cellebrite returned `403 Forbidden` via
both Playwright and direct httpx from this sandbox — but production's own scheduled run got real
(garbage) content earlier today, meaning production's origin isn't blocked the same way; I could
not directly verify Cellebrite's live extraction behavior here. Perion, Taboola, and Outbrain all
failed with DNS resolution errors (`Name or service not known`) from this sandbox, intermittently
even for Radware which did resolve on other attempts — this reads as an environment-specific
network restriction, not a real site issue. None of these four could be reliably live-verified;
recommend re-checking from the actual production host before scoping any fix for them.

**Correction to this ticket's own framing — Taboola and Outbrain are NOT a clean reference point:**
direct DB inspection found **100% of both companies' rows are nav/UI chrome** (image alt-text like
`"![career_page_positions-service_support"`, `"Skip to Main Content"`, `"Skip to footer"`,
department category names, `"MORE..."`, `"Find Jobs"`) — not real jobs, contradicting this
ticket's original "17/23 and 3/3 plausible" claim. Root cause: several garbage rows scored exactly
`0.50` (Outbrain's 3/3 "plausible" rows are all `0.50`; several of Taboola's "plausible" rows are
too) — consistent with a default/fallback score rather than a genuine Claude judgment (see
ILS-037's documented `job_id`-mapping fallback-to-0.5 behavior). This means the `>0.3` threshold
used throughout this ticket's own diagnosis is **not a reliable signal of "real job" vs.
"garbage title"** — it should not be used alone to judge whether a company's extraction is healthy
without also checking title content directly, as done throughout this investigation. Worth its own
follow-up (see recommendation 4 below).

**Recommended fix-approach split, for the user's decision:**
1. **Cluster A (Wiz, eToro, Kaltura, SimilarWeb, Aqua Security, JFrog-partial) + Sisense's dropped-job
   bug + the universally-empty `location_raw`:** recommend hardening the **shared generic
   extraction strategy** (`_extract_jobs_from_html`'s selector sets and `_anchor_title()`'s
   fallback cases), not per-company fixes — this is the same architectural gap recurring across
   every company on this list, and a per-company approach (ILS-031/035's pattern) doesn't scale;
   ILS-041 already demonstrated new companies hit it immediately.
2. **Cluster B (ironSource, Radware, Transmit Security, monday.com):** a fundamentally different
   problem (job data isn't in the DOM at fetch time) — likely needs per-company `wait_selector`
   values, longer waits, or iframe/embed detection. Recommend per-company investigation here, since
   the right wait strategy is inherently site-specific; prioritize by which companies matter most.
3. **Blocked/unverified (Cellebrite, Perion, Taboola, Outbrain):** re-verify live from the actual
   production host before scoping anything — this sandbox's network behavior (WAF blocks, DNS
   failures) isn't a reliable signal about these sites' real status.
4. **Scoring-threshold reliability (new finding, adjacent to this ticket's original scope):**
   candidate for its own ticket — investigate how often nav-chrome titles receive a default
   `~0.5` fallback score rather than a genuine low score, and whether "is this a real job" should
   ever be judged by `relevance_score` alone rather than also checking title shape.

No fix implemented here, per this ticket's investigation-only charter — see whichever follow-up
ticket(s) the user opens for the actual fix.

---

### ILS-044 — Harden shared careers_page extraction strategy (Cluster A + Sisense + empty location_raw)

**Status:** DONE
**Priority:** P1

**Background:** ILS-043's investigation (live-verified) found one shared root cause hitting Wiz,
eToro, Kaltura, SimilarWeb, Aqua Security, JFrog (partial), plus a related-but-distinct bug in
Sisense, in the shared extraction logic (`_extract_jobs_from_html()` / `_anchor_title()` — confirm
exact file path yourself, don't assume). Two concrete defects:
1. `_anchor_title()`'s no-separator fallback: when no clean heading/`.pos_name`-style element is
   found, it concatenates title+department+location with no separator (e.g. `"Account
   ExecutiveConsulting (Sales)London, UK"`), and `location_raw` ends up empty on every one of
   these rows because the location text got smashed into the title field instead.
2. Sisense's dropped-job bug: title-extraction only handles two shapes (nested heading-like
   child, or the container itself being an anchor) — doesn't handle a container whose own direct
   text IS the title with no nesting (`<div class="position">Manager, Information
   Technology</div>`), so the job is silently dropped and a nav-anchor fallback fires instead.

**Decision (the user, 2026-07-23):** fix as one shared hardening pass, not per-company patches — one
architectural gap recurring on every company (ILS-041 hit it immediately on 8 new ones), so a
generic fix has far more leverage than repeating ILS-031/035's per-company pattern here.

**Scope:**
1. Fix `_anchor_title()`'s fallback to properly separate title from department/location instead
   of concatenating — use the real DOM structure already captured live during ILS-043's
   investigation for the 6 Cluster-A companies (reuse it, don't re-fetch from scratch unless
   something's changed).
2. Add handling for the "container's own direct text is the title, no nesting" shape to fix
   Sisense's dropped-job bug.
3. Regression baseline required first: ILS-043 found the assumed-clean references (Taboola,
   Outbrain) were wrong — both are actually 100% nav chrome scoring a misleading ~0.5 fallback.
   Before changing shared logic, identify and confirm at least 2-3 genuinely correctly-extracting
   `scraper: full` companies (check ones outside the 16 already audited if needed) as a real
   regression guard.
4. Real-data regression tests: capture real HTML fixtures (reuse ILS-043's live fetches, or
   fetch fresh ones) for each of the 6 Cluster-A companies + Sisense + the baseline companies from
   #3. Assert correct title/location_raw extraction for the broken ones, unchanged correct
   extraction for the baseline ones.
5. After the code fix, live-verify via `python main.py run --company "<name>"` for every company
   touched, inspecting actual stored rows (not just the summary log line) before declaring any
   company fixed.
6. Sisense's render-timing theory (the fixed 3-second Playwright wait may be insufficient) is
   flagged but explicitly NOT in scope to fix here — if the `div.position` handling fix alone
   doesn't resolve Sisense in live testing, that becomes its own follow-up, not silently bundled
   into this ticket.

**Not in scope:** Cluster B (ironSource, Radware, Transmit Security, monday.com) — different root
cause (data not in DOM at fetch time), needs separate per-company investigation. Blocked/
unverified sites (Cellebrite, Perion, Taboola, Outbrain) — need production-host re-verification
first. Scoring-fallback reliability (the `~0.5` default-score finding) — separate ticket.

**Verification tier:** requires a full `/qa-gate` role-switch (not self-verification) — real
production-code change to shared scraping logic affecting every `scraper: full` company.

**Acceptance criteria:**
- [x] `_anchor_title()`'s no-separator fallback fixed for Wiz's shape
- [x] Sisense's dropped-job bug — **correctly identified as not a real bug, no fix needed** (see
      correction below); a fix was written, confirmed to be a no-op against real HTML, and
      reverted rather than kept as unproven dead code
- [x] Regression baseline identified and confirmed (4 companies, exceeding the required 2-3)
- [x] Real-data regression tests using captured HTML fixtures
- [x] Live-verified via `python main.py run --company "<name>"` for every company touched,
      inspecting actual stored rows
- [x] Independent QA-gate pass — ACCEPT (independent mutation test, adversarial ordering check)
- [x] Merged to `main`

**Implementation status (2026-07-23, merged to `main`) — two significant corrections to this
ticket's own scope, found during
implementation, not silently absorbed:**

**Correction 1 — the concatenation bug is real only for Wiz, not the other 5 "Cluster A"
companies.** Before writing the fix, re-verified all 6 companies via the *actual*
`_extract_jobs_from_html()` function (not raw anchor `get_text()`, which is what ILS-043's
diagnosis had used for its characterization). Result: eToro, Kaltura, Aqua Security, and JFrog
**already extract clean, correctly-separated titles today** — their zero-plausible relevance
scores in the DB reflect genuinely low-relevance job categories for this user's DevOps-focused
search (Sales, Marketing, Customer Success roles), not an extraction bug. Only **Wiz** showed
real concatenation (47 of 50 titles). This changes the actual fix surface from "6 companies" to
"1 company, `Wiz`" — the other 4 became this ticket's regression baseline instead (exceeding the
required 2-3), verified via real captured HTML fixtures, not database relevance scores (which
ILS-043 already showed are an unreliable signal).

**Correction 2 — Sisense's "dropped-job bug" is not a bug at all.** Live inspection found the
`div.position` elements that match the hardcoded selector on Sisense's page are **employee
testimonial bio cards** (e.g. `<div class="position">Manager, Information Technology</div>` is
"Dennis Ong"'s current job title in a "meet our team" showcase section, not an open position) —
confirmed by inspecting the parent DOM (`div.aside` containing a `name-wrap` with `<h4>Dennis
Ong</h4>` and a full employee-bio blurb). These have no application link at all, so the existing
code's behavior — discarding entries with no `href` — is **correct**, not a bug. I initially wrote
a fix for this (a new "leaf container's own text is the title" branch) before discovering this,
confirmed it was a no-op against real Sisense HTML (0 jobs before and after), and reverted it
rather than keep unproven, purpose-built-for-nothing code. Sisense's actual zero-signal problem is
still real (its genuine job listings, wherever they live on the page, aren't being found) but the
root cause ILS-043/044 assumed is wrong — this needs fresh investigation, not this ticket's fix.

**What was actually implemented:** `_anchor_title()` gained a new step (between the existing
`.pos_name` check and the "first non-nav child" fallback): scan for the first `<p>` tag anywhere
in the anchor's subtree via `anchor.find("p")` (depth-first, document order). This catches Wiz's
shape — the real title lives in a bare `<p>` several levels deep inside a single wrapper div that
is the anchor's only direct child, so the existing "first non-nav *direct* child" step was
grabbing that whole wrapper's concatenated `get_text()`. Placed *after* `.pos_name` deliberately:
Aqua Security's Comeet markup uses `<p>` tags for `.pos_location`/`.pos_department`/`.pos_name` in
that DOM order, so scanning for a bare `<p>` before the `.pos_name` check would grab the wrong
element there — verified this ordering with a dedicated regression test.

**Tests:** 8 new tests in `tests/integration/test_careers_agent.py`. Real HTML fixtures captured
via live Playwright fetches (`tests/fixtures/careers_html/{wiz,etoro,kaltura,aqua_security,
jfrog}.html` — first 15 job-related anchors per company, same mix of real jobs and nav chrome
production sees). `test_wiz_title_no_longer_concatenated_with_department_and_location` and
`test_regression_baseline_companies_still_extract_cleanly` (parametrized over the 4 baseline
companies) use the real fixtures directly. `test_anchor_title_p_tag_scan_catches_wiz_style_nesting`,
`test_anchor_title_p_tag_scan_does_not_override_pos_name`, and
`test_anchor_title_p_tag_scan_skips_nav_text` unit-test the new `_anchor_title()` branch in
isolation with synthetic HTML mirroring Wiz's/Aqua's real structure. Mutation-tested: removed the
new `<p>`-scan step, confirmed the two fixture-based tests failed with clear messages (the exact
concatenated garbage reappeared), restored, confirmed all 367 tests green again. Test count
359→367.

**Live verification (`python main.py run --company`, inspecting actual stored rows, not just the
log line):** Wiz — 1 new job, clean title (`"Enablement Content Developer - Multimedia & AI
Production"`), no concatenation. eToro, Aqua Security, JFrog — 0 new jobs this run (already
deduped), no regression signal. Kaltura — 2 new jobs, both clean (`"DevOps Team Leader – Infra
and DevEx"`, `"Global Field Marketing Manager"`). **Known limitation, not a fix regression:**
`INSERT OR IGNORE` means already-stored garbage-titled rows under existing job URLs are not
retroactively cleaned up by this fix — Wiz still has ~29 old concatenated rows in the DB from
before the fix. Improvement rolls in gradually as those URLs' listings close and get replaced by
freshly-scraped (now-clean) postings, or via `expire_stale_jobs`'s existing staleness mechanism —
not something this ticket's scope covers backfilling.

Full suite: 367 passing. **QA-gate (explicit role-switch, ACCEPT):** independent full-suite run
(367 passing); independent mutation test (neutered the `<p>`-scan differently than Dev's own
test — forced `p_el = None` rather than deleting the block — confirmed the same 2 tests failed
clearly, restored, confirmed green); confirmed the regression-baseline companies unaffected;
adversarial check found a real but pre-existing class of risk (a badge/department `<p>` appearing
before the title `<p>` in document order would be mismatched on some future company's markup —
same risk profile the existing "first non-nav child" step already carries, not a new category of
risk, and doesn't affect any of the 5 companies actually verified). No REJECT items. Merged to
`main` via `--no-ff` from `fix/ils-044-harden-shared-extraction` (`8e9a383`).

**Follow-up flagged, not opened here:** Sisense's real zero-signal problem is still unsolved —
its genuine job listings, wherever they live on the page, still aren't being found. Needs its own
fresh investigation now that this ticket ruled out the originally-assumed cause (the `div.position`
matches are employee-testimonial bio cards, not job postings).

---

### ILS-045 — Investigate Sisense's real zero-signal problem (fresh cause unknown)

**Status:** DONE (investigation only, as originally scoped — no code changes; recommended fix
ticket not yet opened)
**Priority:** P2

**Background:** ILS-043 originally diagnosed Sisense's 100%-garbage `careers_page` output as a
title-extraction gap (`div.position` elements with no nested heading being silently dropped).
ILS-044 disproved this during implementation: those `div.position` elements are employee
testimonial bio cards ("meet our team" showcase, e.g. `<div class="position">Manager, Information
Technology</div>` is "Dennis Ong"'s job title in his bio, not an open position) — they have no
application link at all, and the existing code correctly discards entries with no `href`. That
part of the code is not a bug.

This means Sisense's real problem is still open and unexplained: its actual job listings — wherever
they live on the page — are not being found by the current extraction at all. Every stored
`careers_page` row for Sisense to date is nav chrome (`"View all open roles"`, `"Career"`,
`"Customer care"`, `"People"`).

**Scope — investigation only, same charter as ILS-024/043 (no fix here):**
1. Live-inspect Sisense's actual careers page (Playwright) to find where its real job listings
   actually live in the DOM — a different container/selector than `div.position` entirely, a
   client-side-rendered list requiring a longer wait (Cluster-B-style, per ILS-043), an iframe
   embed, pagination, or something not yet considered.
2. Confirm whether `job_containers`' hardcoded selector list matches *anything* real on the page,
   or whether it's matching only the testimonial cards and nothing else — i.e. is this closer to
   Cluster A (real anchors present, wrong ones picked) or Cluster B (real data not in the DOM at
   fetch time)?
3. If a render-timing race is the cause (ILS-043's original theory for the *specific* garbage-only
   run, separate from the testimonial-card question) — test with a longer wait or
   `wait_for_selector` against whatever the real job-listing container turns out to be, and report
   whether that resolves it.
4. Do NOT implement a fix — diagnosis and a recommended approach only, for the user's decision, same
   as every prior investigation ticket this session.

**Verification tier:** N/A — investigation only, no code change.

**Investigated (2026-07-23) — live-verified via Playwright, same discipline as
ILS-024/031/035/043/044. Found the exact real cause, not a render-timing race as ILS-043
originally theorized.**

**Sisense's real job listings are loaded via a Greenhouse embed script, into an empty container
the page ships with no server-rendered content at all.** Direct inspection found:
- A same-page anchor `<a href="#job-positions-table">View all open roles</a>` pointing to
  `<div id="job-positions-table"></div>` — this div is **completely empty** in every HTML fetch,
  confirmed across multiple attempts (not a one-off render-timing miss).
- A `<script src="https://boards.greenhouse.io/embed/job_board/js?for=sisense">` tag populates
  this div client-side. Sisense runs a real Greenhouse board (`for=sisense`), not a custom
  in-house listing system.
- Tested whether a longer wait resolves it (this ticket's scope item 3): waited up to 15 seconds
  (5x production's fixed 3-second wait) with `page.wait_for_selector("#job-positions-table a")` —
  **timed out**, div still empty. This rules out "just wait longer" as a fix — the embed likely
  needs a viewport-visibility trigger, cookie-consent interaction, or something else headless
  Playwright doesn't satisfy by default, not just more elapsed time.
- Confirmed the hardcoded `job_containers` selector (`div.position` among others) matches only
  the 3 employee-testimonial cards ILS-044 already identified — it never matches anything related
  to the real Greenhouse-embedded listings, since those load into a generic empty div with no
  matching class at fetch time. This is **Cluster-B-shaped** per ILS-043's classification (real
  data not in the DOM at fetch time) — not a selector-matching problem like Cluster A, and not
  simply a timing race as originally theorized for the specific garbage-only production run.

**A much more reliable fix exists than waiting for the client-side embed to render:** since
Sisense runs a real Greenhouse board, its jobs are directly queryable via Greenhouse's public API
— confirmed live: `https://boards-api.greenhouse.io/v1/boards/sisense/jobs` returns `200 OK` with
5 clean, well-structured real jobs (e.g. `"Technical Account Manager"` in `"Tel Aviv-Yafo, Gush
Dan, Israel"`, `"Product Marketing Manager"` in `"Tel Aviv-Yafo"`), each with a real
`absolute_url`. This is the exact same mechanism already configured for 5 other companies via
`greenhouse_slug` in `config/companies.yaml` (SimilarWeb, Armis, Transmit Security, Lightricks,
Innovid) — `agents/job_boards_agent.py` already calls `scrapers/greenhouse.py::scrape()` for any
company with this field set, entirely bypassing the fragile client-side-JS-rendering path that
`careers_agent.py`'s generic strategy depends on.

**Recommended fix approach, for the user's decision:** add `greenhouse_slug: sisense` to Sisense's
entry in `config/companies.yaml` — a one-line config change using an already-built, already-tested
mechanism, not new scraping code. This is a fundamentally different (and much simpler) fix than
anything ILS-044 built, since it sidesteps the client-side-rendering problem entirely rather than
trying to solve it. **Checked precedent directly:** all 5 existing `greenhouse_slug` companies
(SimilarWeb, Armis, Transmit Security, Lightricks, Innovid) keep `scraper: full` alongside it, not
`linkedin_only` — the established pattern runs both paths, not one replacing the other. Recommend
following the same precedent for Sisense: add `greenhouse_slug: sisense`, leave `scraper: full`
as-is. The generic careers-page scrape will keep finding 0 real jobs there (same as today, just no
active bug), consistent with how the 5 existing companies already run — a harmless no-op path,
not a new cost.

No fix implemented here, per this ticket's investigation-only charter.

---

### ILS-046 — Add greenhouse_slug: sisense (fix for ILS-045's finding)

**Status:** DONE
**Priority:** P2

**Background:** ILS-045 found Sisense's careers page ships an empty `<div
id="job-positions-table"></div>`, populated client-side by a Greenhouse embed script — confirmed
this isn't a render-timing fix (still empty after a 15-second wait, 5x production's) since the
data isn't in the DOM at fetch time at all. Separately confirmed Sisense runs a real, live
Greenhouse board: `https://boards-api.greenhouse.io/v1/boards/sisense/jobs` returns real jobs
(independently re-verified by Cowork directly, 2026-07-23 — currently 10 jobs including "DevOps
Engineer" and "Senior Full-Stack Engineer (React, Node.js, Angular)", both plausible matches for
this user's search).

**Fix:** add `greenhouse_slug: sisense` to Sisense's entry in `config/companies.yaml`. Keep
`scraper: full` as-is — verified precedent: all 5 existing `greenhouse_slug` companies (SimilarWeb,
Armis, Transmit Security, Lightricks, Innovid) keep `scraper: full` alongside it; the generic
careers-page path and the Greenhouse path run independently, not one replacing the other. The
careers-page scrape will keep finding 0 real jobs (same as today), which is harmless — a known
no-op, not a new cost, consistent with the 5 existing companies.

**Scope:** config-only, one line. No new scraping code.

**Verification tier:** self-verification (config-only, same tier as ILS-041's roster additions) —
but confirm the Greenhouse slug resolves live before committing, same discipline as every config
addition this session, and smoke-test via `python main.py run --company "Sisense"` afterward,
inspecting actual stored rows before declaring done.

**Acceptance criteria:**
- [x] `greenhouse_slug: sisense` added to `config/companies.yaml`, `scraper: full` left as-is
- [x] Slug re-verified live before committing
- [x] Smoke-tested — **see correction below: `--company` cannot exercise this path at all**;
      verified the real mechanism a different way instead
- [x] Full test suite passes, unaffected (config-only)
- [x] Merged to `main`

**Implementation status (2026-07-23, merged to `main`) — one correction to this ticket's own
prescribed verification method, found during implementation:** `greenhouse_slug: sisense` added,
`scraper: full` unchanged. Re-verified live
before committing: the Greenhouse API still resolves (200 OK, 5 current postings).

**This ticket's own smoke-test instruction (`python main.py run --company "Sisense"`) cannot
verify this fix at all.** `agents/orchestrator.py:156`'s `if not single_company: boards_jobs =
await job_boards_agent.run(...)` explicitly skips the only code path that reads `greenhouse_slug`
whenever `--company` is used — confirmed by running it anyway (the "1 new job" it produced was
still `careers_page`-sourced nav garbage, `"Skip to Main Content"`, not a Greenhouse job). Also
confirmed empirically, not just by reading the code: SimilarWeb (an existing company with
`greenhouse_slug` configured since ILS-034) has **zero** `greenhouse`-source rows in the DB ever,
despite its slug resolving fine (checked live, 200 OK) — meaning this gap in the ILS-041/ILS-046
smoke-test convention predates this ticket and has been silently present since ILS-034.

**Verified the real mechanism instead:** called `scrapers/greenhouse.py::scrape()` directly (the
actual function `job_boards_agent.run()` calls) — returned 0 jobs. Confirmed this is *correct*
filtering, not a bug or config problem: Sisense's board currently has 5 live postings (Community
Manager, two Sales roles, Product Marketing Manager, Technical Account Manager), none of which
match this pipeline's DevOps/SRE-focused role keywords — `scrape()` correctly filters by both
role-keyword match and Israel location. Verified each layer separately against the real live API
response to prove the mechanism itself works, independent of today's specific board content: the
geo-filter (`_is_israel_location`) correctly passes 4/5 postings, and every item parses cleanly
into a `JobPosting` (title/location/URL all correct) when the role filter is bypassed in a scratch
test. This confirms the fetch→parse→geo-filter pipeline is fully functional — the 0-job result is
solely the (correct) role filter rejecting non-matching postings on today's board content, and
real DevOps-relevant postings (like the ones the user's own independent check saw) will flow through
correctly whenever the board has one live.

Full suite: 367 passing, unaffected (config-only, no test changes). Merged to `main` via `--no-ff`
from `fix/ils-046-sisense-greenhouse-slug` (`4326227`). Verification method actually used: direct
`scrapers/greenhouse.py::scrape()` call + layer-by-layer check, not the ticket's originally-
prescribed `--company` smoke test, which doesn't exercise this path (see correction above).

---

### ILS-047 — Investigate real ATS coverage across the roster (strategic: is generic careers-page scraping the right primary source?)

**Status:** DONE (investigation only, as originally scoped — no code/config changes; recommended
fix ticket(s) not yet opened)
**Priority:** P1

**Background:** raised by the user 2026-07-23 after the ILS-043→046 chain: nearly every scraping-
precision bug this session resolved cleanly the moment a company turned out to have a real,
structured ATS board underneath (Sisense just now via Greenhouse; 5 others already configured).
The structured-API sources (LinkedIn, Greenhouse, Lever) have been reliable all session — it's
specifically the generic-DOM-scraping fallback (`careers_agent.py`'s heuristic extraction across
~40 arbitrary, uncontrolled third-party page structures) that keeps producing precision bugs,
because there's no way to know how a given site's DOM will behave until it's actually inspected
live. This raises a real strategic question: should generic careers-page scraping stay a primary
source, or become a lower-priority fallback behind checking for a real ATS board first?

**Quantified the opportunity directly (Cowork, 2026-07-23):** of the 37 `scraper: full` companies
in `config/companies.yaml`, only 6 have a known ATS slug configured (`greenhouse_slug`: SimilarWeb,
Armis, Transmit Security, Lightricks, Innovid, Sisense; 0 companies have `lever_slug` — ILS-034
found Lever specifically empty, but that checked only 8 Lever candidates, not all 31). **31
companies have `scraper: full` with no known ATS slug at all** — nobody has checked whether they
actually run a real Greenhouse, Lever, Ashby, or Comeet board.

**Scope — investigation only, no architecture change here:**
1. For each of the 31 companies without a known ATS slug (full list in this ticket's own
   background — pull fresh from `config/companies.yaml` rather than assuming this list is still
   current), probe live against the public read-only APIs for Greenhouse
   (`boards-api.greenhouse.io/v1/boards/{slug}/jobs`), Lever (`api.lever.co/v0/postings/{slug}`),
   and Ashby (`jobs.ashbyhq.com/{slug}` or its API if one exists) using reasonable slug guesses
   derived from company name / `linkedin_slug` / careers URL — same method as ILS-034's Lever
   check and this session's Sisense/Decart verifications. Note which return real, live results
   vs. 404/empty.
2. For companies confirmed to already use Comeet (Aqua Security is the one known case) or other
   embed-style ATS platforms without a simple public REST API, note them separately — don't force
   them into the Greenhouse/Lever/Ashby probe if the platform doesn't fit that pattern.
3. Produce a clear count: how many of the 31 have a real, live ATS board vs. how many genuinely
   have no structured source and depend entirely on generic scraping working correctly.
4. Do NOT implement anything — no slug backfills, no architecture change. This ticket's output is
   the real numbers, for the user's actual decision: (a) if the number is small, this is just more
   config backfill work, same shape as ILS-046, ticket-by-ticket; (b) if the number is large, it's
   worth a real architecture conversation — e.g. auto-probing for a known ATS at scrape time
   instead of relying on manually-discovered slugs, or reordering source priority so a confirmed
   ATS board is authoritative over the generic scrape rather than running alongside it.

**Not in scope:** any code change, any config change, any priority-order change. Pure investigation.

**Investigated (2026-07-23) — pulled the roster fresh from `config/companies.yaml`, live-probed
every candidate against the real public APIs, and verified every hit's authenticity directly
(not just a 200 status) before counting it.**

**Fresh count confirmed exactly matches the starting quantification:** 37 `scraper: full`
companies, 6 with an already-known `greenhouse_slug` (SimilarWeb, Armis, Transmit Security,
Lightricks, Innovid, Sisense), 0 with a known `lever_slug`. **31 companies had no known ATS slug.**
Of those 31, Aqua Security is the already-established Comeet case (ILS-031/035) — excluded from
the Greenhouse/Lever/Ashby probe since that platform doesn't fit the pattern, per this ticket's
own scope. **30 companies were live-probed.**

**Method:** for each of the 30, generated multiple slug candidates (raw `linkedin_slug`,
hyphen-stripped, lowercase-no-spaces company name, first-word-only, common-suffix-stripped —
e.g. "Redis Labs" → "redis") and checked each against `boards-api.greenhouse.io/v1/boards/{slug}
/jobs`, `api.lever.co/v0/postings/{slug}?mode=json`, and Ashby's public
`api.ashbyhq.com/posting-api/job-board/{slug}`. Verified every hit's authenticity two ways before
counting it: confirmed Ashby's API genuinely 404s on an invalid slug (tested a deliberately fake
one) rather than returning a false 200, and cross-checked each real hit against the board's own
public page title or `company_name` field in the response (e.g. Greenhouse's Payoneer board
literally returns `"company_name": "Payoneer"`; `jobs.ashbyhq.com/snyk`'s page title is
`"Snyk Jobs"`) — ruling out coincidental slug collisions with an unrelated org.

**Result: 12 of the 30 probed companies (40%) have a real, live, confirmed ATS board** — 10 with
current public job listings, 2 with a genuine board but zero current postings:

| Company | Platform | Slug | Current jobs |
|---|---|---|---|
| Payoneer | Greenhouse | `payoneer` | 132 |
| Cato Networks | Greenhouse | `catonetworks` | 126 |
| Taboola | Greenhouse | `taboola` | 86 |
| WalkMe | Lever | `walkme` | 55 |
| AppsFlyer | Greenhouse | `appsflyer` | 58 |
| JFrog | Greenhouse | `jfrog` | 35 |
| Cloudinary | Lever | `cloudinary` | 28 |
| Redis Labs | Ashby | `redis` | 28 |
| LivePerson | Greenhouse | `liveperson` | 17 |
| monday.com | Ashby | `monday.com` | 8 |
| Wiz | Ashby | `wiz` | 0 (real board, no current public postings) |
| Snyk | Ashby | `snyk` | 0 (real board, no current public postings) |

**The remaining 18 of 30 (60%) show no detectable Greenhouse/Lever/Ashby board** with reasonable
slug guessing: Wix, Fiverr, Imperva, SentinelOne, eToro, Varonis, Rapid7, Radware, ironSource,
Outbrain, Datorama, BigPanda, Kaltura, Perion, Allot, Cellebrite, AudioCodes, Synamedia. These
genuinely appear to depend on generic scraping (or use a 4th ATS platform this probe didn't check,
or a fully custom in-house board) — not proof of nothing, but no positive hit either.

**The headline finding, not just the count:** **Taboola** — one of the two companies ILS-043
originally (wrongly) used as a "clean reference" for generic scraping, later corrected to 100%
nav-chrome garbage — has a real Greenhouse board with **86 current, real, well-structured jobs**
sitting completely unused. This is the clearest possible evidence for the strategic question this
ticket was raised to answer: the generic careers-page scrape isn't just occasionally buggy on
individual companies, it can fail completely on a company that has a perfectly good, structured,
already-solved data source available the whole time.

**Combined with the 6 already-configured + Aqua Security's known Comeet case: 19 of 37 (51%) of
the full-scraper roster has *some* form of real structured ATS presence, not generic scraping —
essentially half.** Counting only Greenhouse/Lever/Ashby (excluding Comeet, since it has no simple
public API this pipeline could query the same way): 18 of 37 (49%) have a directly queryable
structured board.

**My read on the two directions, for the user's decision:** the data supports a real architecture
change over continued ticket-by-ticket config backfill. Half the roster having a real board isn't
a handful of stragglers to patch one at a time (ILS-046's shape) — it's close to a coin flip
across the *entire* roster, and the one clear example caught here (Taboola) shows the current
setup can be actively wrong (garbage data) on a company with a perfectly good real source sitting
unused, not just occasionally imprecise. Recommend: (1) an immediate, cheap fix — this
investigation's 12 confirmed slugs could be backfilled into `config/companies.yaml` right now as
a fast win, same shape as ILS-046, since the verification work is already done; (2) separately,
a real architecture conversation about auto-probing for a known ATS board (at company-add time,
or periodically) rather than relying on manual discovery per company, and about whether a
confirmed ATS board should become authoritative over the generic scrape for that company (higher
source priority, or skipping the generic scrape entirely) rather than running both in parallel as
today's precedent does. These two are not mutually exclusive — the backfill is worth doing
regardless of what's decided architecturally, since it's now a known, verified, near-zero-risk
config change.

No fix implemented here, per this ticket's investigation-only charter.

---

### ILS-048 — Backfill 12 confirmed ATS slugs found by ILS-047

**Status:** DONE
**Priority:** P1

**Background:** ILS-047 live-verified (two ways per hit — `company_name` field cross-check plus a
fake-slug-404 sanity check) that these 12 companies have a real, confirmed ATS board:

| Company | Platform | Slug |
|---|---|---|
| Payoneer | Greenhouse | `payoneer` |
| Cato Networks | Greenhouse | `catonetworks` |
| Taboola | Greenhouse | `taboola` |
| WalkMe | Lever | `walkme` |
| AppsFlyer | Greenhouse | `appsflyer` |
| JFrog | Greenhouse | `jfrog` |
| Cloudinary | Lever | `cloudinary` |
| Redis Labs | Ashby | `redis` |
| LivePerson | Greenhouse | `liveperson` |
| monday.com | Ashby | `monday.com` |
| Wiz | Ashby | `wiz` |
| Snyk | Ashby | `snyk` |

**Note:** `job_boards_agent.py` currently only implements Greenhouse and Lever scraping — Ashby is
not yet a supported source. The 4 Ashby hits (Redis Labs, monday.com, Wiz, Snyk) cannot be
backfilled as a working data source the same way the other 8 can; confirm current source support
before implementing (don't assume — verify against `job_boards_agent.py`/`scrapers/` directly).

**Fix:** add the relevant `greenhouse_slug`/`lever_slug` field to each of the 8
Greenhouse/Lever-confirmed companies' entries in `config/companies.yaml`, keeping `scraper: full`
as-is (established precedent from ILS-046 and the 6 pre-existing entries). For the 4 Ashby-only
hits, do not add a slug field that nothing reads — instead flag them explicitly in this ticket's
own completion notes as "confirmed real board, no scraper support yet" so the information isn't
lost, and note it as a candidate for a future Ashby-scraper ticket if the user wants it.

**Scope:** config-only for the 8 Greenhouse/Lever companies. No new scraping code.

**Verification tier:** self-verification (config-only, same tier as ILS-041/046) — but remember
the ILS-046 finding: `python main.py run --company "<name>"` does NOT exercise the Greenhouse/Lever
path (`orchestrator.py`'s boards branch gates on `if not single_company`) — use `scrapers/
greenhouse.py::scrape()` / `scrapers/lever.py::scrape()` directly, or `--agent boards` without
`--company`, to actually verify each addition, per the CLAUDE.md note just added for this exact
gap.

**Completion notes (Developer, 2026-07-23, branch `fix/ils-048-backfill-ats-slugs`):**
Confirmed `job_boards_agent.py` only implements Greenhouse and Lever (`_run_greenhouse`/
`_run_lever`, gated on `get_greenhouse_companies()`/`get_lever_companies()` in `config/loader.py`
filtering on presence of `greenhouse_slug`/`lever_slug`) — no Ashby support, matching the ticket's
assumption exactly. Added the 8 confirmed slugs to `config/companies.yaml` (one line each,
`scraper: full` unchanged): `greenhouse_slug` for Payoneer (`payoneer`), Cato Networks
(`catonetworks`), Taboola (`taboola`), AppsFlyer (`appsflyer`), JFrog (`jfrog`), LivePerson
(`liveperson`); `lever_slug` for WalkMe (`walkme`), Cloudinary (`cloudinary`).

**Live verification (`scrapers/greenhouse.py::scrape()` / `scrapers/lever.py::scrape()` called
directly, not `--company`):**

| Company | Result | Sample title |
|---|---|---|
| Cato Networks | 4 jobs | AI Security - AI Platform Engineer (Tel Aviv) |
| Taboola | 2 jobs | Data Platform Engineering Team Leader (Tel Aviv) |
| AppsFlyer | 1 job | Senior Support Engineer (Herzliya) |
| WalkMe | 2 jobs | DevOps Engineer Cloud Engineering Team (Tel Aviv) |
| Payoneer | 0 jobs | — |
| JFrog | 0 jobs | — |
| LivePerson | 0 jobs | — |
| Cloudinary | 0 jobs | — |

The 4 zero-result companies were investigated rather than accepted at face value: cross-checked
each board's raw API response directly. Payoneer (18 Israel postings), JFrog (8), Cloudinary (9)
all have real Israel-located jobs on their boards, but none match this pipeline's DevOps/SRE/
infra/support role-keyword list (e.g. Payoneer's Israel roles are Backend Developer, Product
Manager, Treasury Operations Analyst, R&D Team Leader — none are DevOps/SRE/support). LivePerson
has 0 Israel-located postings at all on its board right now. All 4 zero-results are confirmed
correct role-filtering, not a bug or a bad slug.

**Ashby (out of scope per ticket):** Redis Labs, monday.com, Wiz, Snyk confirmed real live boards
by ILS-047 but have no scraper support — no config field added for them, since `job_boards_agent.py`
has nothing that would read it. Candidate for a future Ashby-scraper ticket.

Config-only, self-verification tier (per `CLAUDE.md` scoped rules, same tier as ILS-041/046). Full
suite run: 367 passed, unaffected (no test changes — config-only). Merged to `main` via `--no-ff`
from `fix/ils-048-backfill-ats-slugs`.

---

### ILS-049 — Flip source-conflict priority: confirmed ATS board outranks careers_page

**Status:** DONE
**Priority:** P1

**Background:** ADR-001 (Option C, accepted 2026-07-23) — first of two tickets implementing the
decision. Today's dedup-conflict priority order is `linkedin > careers_page > greenhouse > lever`.
ILS-043/044/047 showed this is backwards for any company with a confirmed ATS board:
`careers_page`'s generic scraping is the least reliable source in the whole pipeline (source of
every precision bug this session — ILS-024/031/035/043/044/045), while Greenhouse/Lever have been
reliable all session. Taboola was the clearest case: 100% garbage from `careers_page` while its
real Greenhouse board sat unused.

**Fix:** invert the order specifically for companies with a configured `greenhouse_slug` or
`lever_slug` — for those companies, `greenhouse`/`lever` should win on URL conflict against
`careers_page`, not lose to it. `linkedin` stays highest priority (unaffected — no evidence against
its reliability this session). For companies with NO configured ATS slug, `careers_page` remains
the only real source and this change has no effect.

**This is dedup/idempotency logic — requires a full `/qa-gate` per `CLAUDE.md`'s own scoped rule**
(explicitly listed: "the `job_url` `INSERT OR IGNORE` pattern, source-priority merges"). Do not
self-verify only.

**Scope:**
1. Locate the actual conflict-resolution implementation (`SOURCE_PRIORITY` in
   `agents/enrichment_agent.py`, per ILS-040's earlier reference to it, or wherever it actually
   lives — confirm directly, don't assume from a ticket reference alone) and update the ordering
   logic to be conditional on whether a company has a configured ATS slug, not a flat global order.
2. Real-data regression tests: construct a conflict scenario using real captured data where
   possible (e.g. a Taboola job appearing from both `careers_page` and `greenhouse` with
   different title quality) and assert the ATS-sourced version wins.
3. Confirm no regression for companies with no ATS slug — `careers_page` must remain authoritative
   there (there's nothing else to prefer).
4. Mutation-test: revert the conditional logic, confirm the new test fails with a clear message
   reproducing the old (wrong) outcome, restore, confirm green.

**Verification tier:** full `/qa-gate` required (dedup/idempotency logic).

**Developer completion notes (2026-07-23, branch `fix/ils-049-ats-priority`):** Confirmed
`SOURCE_PRIORITY` lives in `agents/enrichment_agent.py`, used at both `deduplicate()` comparison
sites (exact-URL conflict and fuzzy title+company match) — ILS-040's reference was accurate.
Added `ATS_SOURCE_PRIORITY` (`linkedin > greenhouse > lever > careers_page`) plus
`_ats_configured_companies()` (reads `config/companies.yaml` directly) and `_source_priority()`,
which picks the ATS table per-job only when that job's `company_name` has a configured
`greenhouse_slug`/`lever_slug`, else falls back to the legacy table — so companies with no ATS
slug are structurally unaffected, not just believed to be. 4 new tests in
`tests/unit/test_enrichment.py`: Taboola (`greenhouse_slug`) and Cloudinary (`lever_slug`) — both
real, already-configured companies (ILS-048), so the test exercises the actual config lookup, not
a mock — confirm ATS wins over `careers_page`; a non-ATS company ("Acme") confirms the legacy
order holds; linkedin confirmed still top-priority regardless of ATS config. Mutation-tested:
reverted `_source_priority()` to always use the legacy table, confirmed both new ATS-priority
tests failed reproducing the exact old (wrong) `careers_page`-wins outcome, restored, confirmed
green. Test count 367→371. Full suite: 371 passing.

**QA-gate (explicit role-switch): ACCEPT.** Independent full-suite run (371 passed). Independent
mutation test, different from Dev's own: dropped only the `lever_slug` half of
`_ats_configured_companies()`'s check — confirmed exactly `test_dedup_ats_company_lever_beats_careers_page`
failed reproducing the old wrong outcome while the Taboola/greenhouse test correctly kept passing,
confirming the suite discriminates between the two branches, not just ATS-vs-non-ATS. Confirmed
14 companies now ATS-configured vs 36 not, matching ILS-048's 6 original + 8 backfilled.

Merged to `main` via `--no-ff` from `fix/ils-049-ats-priority`.

---

### ILS-050 — Reusable ATS-probe CLI tool with human-confirmation step

**Status:** DONE
**Priority:** P2 (larger scope than ILS-049, sequenced after it per ADR-001's decision)

**Background:** ADR-001 (Option C, accepted 2026-07-23) — second of two tickets. ILS-047 manually
probed 30 companies against Greenhouse/Lever/Ashby's public APIs, using multiple slug-guess
variants and a two-way authenticity check (response `company_name` cross-check, fake-slug-404
sanity check) before trusting any hit. This was effective but entirely manual — ILS-041 already
showed the same gap reopens immediately whenever new companies are added. This ticket packages
ILS-047's exact methodology into a reusable, repeatable tool.

**Scope:**
1. New CLI command (e.g. `python main.py probe-ats --company "<name>"` and
   `python main.py probe-ats --all-unconfigured`) implementing ILS-047's exact verification method:
   multiple slug-guess variants (raw `linkedin_slug`, hyphen-stripped, lowercase-no-spaces,
   first-word-only, common-suffix-stripped) against Greenhouse/Lever/Ashby's public APIs, with the
   same two-way authenticity check before reporting a hit.
2. Output is a human-readable report of candidate matches — this command must NOT write to
   `config/companies.yaml` automatically. A human confirms before any config change, per ADR-001's
   explicit false-positive-risk constraint (company-name-to-slug matching isn't fully
   deterministic).
3. Ashby is a real, confirmed-live platform per ILS-047/048 (4 hits: Redis Labs, monday.com, Wiz,
   Snyk) but has no scraper implementation yet — this ticket's probe tool CAN detect Ashby boards
   (reuse ILS-047's method), but actually scraping them is out of scope here; report Ashby hits as
   "confirmed, no scraper support" same as ILS-048 did manually.
4. Run the finished tool once against the 18 companies ILS-047 found no board for, to confirm no
   false negatives were introduced by the tool vs. ILS-047's manual process (same candidates should
   come back empty).
5. Document the new command in `CLAUDE.md`'s Key File Locations / approval-rules tables as
   appropriate (read-only network calls to 3rd-party public APIs — decide if this needs an
   allow-list entry in `.claude/settings.json`, don't assume).

**Not in scope:** integrating the probe into `add-company` automatically, or into the scheduled
production run — this is an on-demand tool for now, per ADR-001's Option C (not D).

**Verification tier:** self-verification is likely sufficient (no DB writes, no dedup/idempotency
logic touched — it's a read-only reporting tool) but confirm this holds once the actual
implementation is seen; default to requiring a QA-gate if anything about the final design touches
write paths unexpectedly, per `CLAUDE.md`'s own default-to-caution rule.

**Developer completion notes (2026-07-23, branch `feat/ils-050-ats-probe-tool`):** Confirmed
self-verification tier holds — the final design has no DB writes, no dedup/idempotency logic
touched, config writes are explicitly excluded by design. New `scrapers/ats_probe.py`:
`generate_slug_variants()` (pure, 5 variants per company) + `probe_greenhouse()`/`probe_lever()`/
`probe_ashby()` (each with a two-way authenticity check) + `sanity_check_fake_slug_rejected()`
(one-time-per-run platform sanity check) + `probe_company()` (orchestrates all 3 platforms across
all variants, returns best hit per platform). CLI: `python main.py probe-ats --company "<name>"` /
`--all-unconfigured`, output-only, never writes to `config/companies.yaml`.

**Real discovery during implementation, not caught by ILS-047's manual pass:** Ashby's hosted
page (`jobs.ashbyhq.com/{slug}`) returns HTTP 200 with a generic `<title>Jobs</title>` fallback
shell for ANY slug, real or fake — confirmed live against a deliberately fake slug. ILS-047 only
checked Ashby's *API* against a fake slug (which does correctly 404), so this gap wasn't visible
there. The tool now explicitly detects and rejects this generic-shell response rather than
mistaking it for a real match — `probe_ashby()` checks for the literal fallback title before
trusting a page-title cross-check.

Ashby hits are labeled "confirmed, no scraper support yet" — re-confirmed `job_boards_agent.py`
still has no Ashby scraping (only `_run_greenhouse`/`_run_lever`) before writing that message.

**Re-run against ILS-047's exact 18 no-board companies** (Wix, Fiverr, Imperva, SentinelOne,
eToro, Varonis, Rapid7, Radware, ironSource, Outbrain, Datorama, BigPanda, Kaltura, Perion, Allot,
Cellebrite, AudioCodes, Synamedia): all 18 returned "no board found" — exact match to ILS-047's
manual result, no false negatives introduced by the tool.

28 new tests: `tests/unit/test_ats_probe.py` (slug-variant generation, name-matching, title
extraction — all pure, no network) + `tests/integration/test_ats_probe_network.py` (respx-mocked
authenticity checks for all 3 platforms, plus the fake-slug sanity check). Mutation-tested the
authenticity check itself (the safety-critical logic ADR-001 flags): forced `_name_matches()` to
always return `True`, confirmed 4 tests failed reproducing the exact false-positive outcome a real
bug here would cause (e.g. a Greenhouse hit for a mismatched company wrongly marked "confirmed"),
restored, confirmed green.

Documented in `CLAUDE.md` (Key File Locations table + Approval Rules summary) and added
`Bash(python main.py probe-ats*)` to `.claude/settings.json`'s allow-list — same category as the
existing `verify-greenhouse`/`verify-lever` entries (read-only calls to public 3rd-party APIs, no
config writes). Updated ADR-001's Action Items — all 4 now merged or pending this ticket's review.

Test count 371→399. Full suite: 399 passing. Merged to `main` via `--no-ff` from
`feat/ils-050-ats-probe-tool`. **This closes out ADR-001 entirely** — all 4 action items now
shipped (ILS-049's priority-order fix, this probe tool, and ILS-048's 12-slug backfill that
triggered the whole investigation).

---

### ILS-051 — Investigate scoring-fallback reliability (the `~0.5` default-score finding)

**Status:** DONE (investigation only)
**Priority:** P2

**Background:** ILS-043's investigation found `relevance_score` isn't a reliable signal of "real
job vs. garbage title" on its own — several nav-chrome rows (e.g. Outbrain's, some of Taboola's
pre-ILS-044) scored exactly `0.50`, not a genuine low score, consistent with
`agents/enrichment_agent.py`'s documented fallback behavior (ILS-037 tested and confirmed this by
design): `score_jobs()` defaults a job to `0.5` when its `job_id` is missing from Claude's response
(`score_map.get(str(idx), 0.5)`, line ~312) or when the whole batch's API call/parse fails (line
~317/323). Both cases mean `0.5` can represent "we don't actually know," not "Claude judged this
a partial match" — but nothing downstream (the digest's job counts, `diff`, `dashboard`'s
`--score-min` filter) currently distinguishes the two.

**Why this matters:** this was the direct cause of the user's original "I don't see real positions"
confusion this session — some of what looked like plausible signal in the DB was actually
undifferentiated fallback noise, not real Claude judgment, and this ticket's own predecessor
investigations (ILS-043/047) had to work around it by checking title content directly rather than
trusting scores. Left unaddressed, every future investigation into "is this company's data good"
hits the same confound.

**Scope — investigation first, per this session's established pattern:**
1. Quantify how often the fallback actually fires in practice — check the real DB for jobs sitting
   at exactly `0.5` and cross-reference with log evidence (does `enrichment.log` or equivalent
   record when a `job_id` was missing or a batch failed?) to distinguish genuine fallback events
   from jobs Claude may have coincidentally scored `0.5` on its own.
2. Determine whether the two fallback cases (missing `job_id` vs. full API/parse failure) should
   be handled differently — e.g. a missing single `job_id` within an otherwise-successful batch is
   a different failure mode than a whole batch failing, and may deserve different treatment (retry
   vs. flag vs. accept).
3. Assess options for the user's decision: (a) mark fallback-scored jobs distinctly in the DB (e.g. a
   `score_is_fallback` flag) so downstream consumers (digest, `diff`, `dashboard`) can exclude or
   visually distinguish them rather than silently blending them with genuine scores; (b) retry
   failed/missing jobs once before falling back, rather than accepting `0.5` immediately; (c) leave
   as-is if quantification in step 1 shows this fires rarely enough not to matter in practice.
4. Do NOT implement a fix here — diagnosis and options only, matching this session's investigation-
   then-decision pattern (ILS-024→031, ILS-043→044, ILS-045→046, ILS-047→048/049/050).

**Not in scope:** any change to the scoring model itself (Haiku vs. Sonnet — already tracked
separately via the scheduled 2026-08-22 review) or the scoring prompt/criteria.

**Investigation findings (2026-07-23, branch `investigate/ils-051-scoring-fallback`):**

**The headline 55% number is misleading — it's dominated by one stale legacy batch, not current
pipeline behavior.** Of all 517 jobs in the real production DB (`data/il-job-scraper.db`,
confirmed the correct DB — `data/jobs.db` is empty/dead), 286 (55%) sit at exactly `0.5`. But 238
of those 286 were all scraped on a single day, **2026-06-17**, and every one of them has
`company_id IS NULL` — the exact signature `CLAUDE.md` already documents for the pre-fix
`seed_companies()` bug (jobs written before that call was added to the top of `orchestrator.run()`).
**Excluding that one stale legacy batch, the real current-pipeline rate is 22 of 249 jobs (8.8%)**
scraped since 2026-06-25, all `company_id` populated correctly (0 NULLs) — a dramatically
different picture than the raw headline number.

**Of those 22 real, current 0.5-scored jobs, 20 are unambiguous nav-chrome/category garbage, not
real jobs losing their score** — `"Skip to main content"`, `"Skip to Footer"`, `"See Jobs"`, bare
department-filter labels (`"Engineering & Technology"`, `"Marketing & Growth"`), and literal
markdown image-alt-text fragments (`"![career_page_positions-general"`) — all from Taboola's and
Outbrain's `careers_page` scrapes, live as recently as today (2026-07-23 05:01:24). **Correction
(caught in the user's independent review of this ticket, before merge): the other 2 of the 22 do NOT
fit that description** — `"Integration Engineer"` (SimilarWeb) reads like a real job title, and
`"Data"` (Lightricks) is genuinely ambiguous, not garbage. This doesn't change the underlying
conclusion (20/22 are still clearly garbage, still the same root cause), but the earlier draft's
"every single one" overstated it — corrected here rather than left as an inflated claim in the
permanent record.
This is the same known garbage-scraping problem from ILS-043/044/047 (Taboola's `careers_page`
scrape was already documented as "100% nav-chrome garbage" — still true today, confirmed with
fresh timestamped evidence), not a new scoring-fallback discovery on its own.

**A clean control comparison rules out "Claude just scores everything at 0.5 sometimes":** a
healthy batch of real job titles (SimilarWeb/Lightricks/Aqua/Cato, 2026-06-25 08:40:33, 36 jobs)
shows a smooth, plausible gradient from `0.0` (Junior Dealer, Sales roles) to `0.78` (DevOps
Infrastructure Engineer) — only 2/36 land at exactly `0.5` ("Integration Engineer", "Data"), both
genuinely ambiguous titles sitting naturally in that gradient. Compare to the Taboola garbage batch
at 2026-07-23 05:01:24 (batch_size 20, confirmed in `config/settings.yaml`): **20 of 21 items in
that single batch are identically `0.5`**, with exactly one outlier scored a clean `0.0` — a
completely different signature (a wall of identical values, not a gradient) far more consistent
with a mechanical default than genuine varied per-item judgment.

**Cannot fully distinguish the two fallback cases from current evidence — and this is itself the
real finding.** Checked `errors.log` for the two real timestamps above (2026-07-23 05:01:24 and
2026-06-25 08:40:33): **zero matching `Scoring API error` or `Score parse error` log lines**,
ruling out the whole-batch-failure path for these specific batches (that path does log, clearly,
and nothing fired). But the *other* fallback path — a single `job_id` missing from an otherwise-
successful, otherwise-valid batch response (`score_map.get(str(idx), 0.5)`) — **logs absolutely
nothing when it fires**, by design (it's a bare dict `.get()` default, no `logger` call at all).
Given the batch overall succeeded (no error logged) yet 20/21 items collapsed to one value, the
data is consistent with either: (a) Claude's own judgment, defaulting to a canonical "no signal"
value when asked to score genuinely contentless garbage input (nothing in the scoring prompt tells
it how to handle non-job text at all — the rubric assumes every input is a real job posting), or
(b) the silent per-item fallback firing for most of that batch. **No way to tell which from what's
currently stored or logged** — the raw Claude API response is never persisted anywhere, discarded
immediately after parsing (only logged on the *error* paths, not the success path). This confirms
the ticket's own suspicion: this gap is real, not hypothetical.

**Do the two fallback cases warrant different treatment? Yes.** The whole-batch failure path
(API error / JSON parse error) already logs clearly and is the more classically "retryable" case —
a transient network blip or rate limit is exactly what a single retry is good at recovering from.
The per-item missing-`job_id` case is different in kind: it might not be "failure" at all (Claude
may have legitimately declined to score something with no real title), so blindly retrying could
just reproduce the same result at extra cost; what it actually needs first is visibility (a log
line), not necessarily a retry.

**My read on the options, per this ticket's own request (matching ILS-047's "my read on the
direction" framing):**

The 8.8% current-rate number, and the fact that essentially all of it traces to nav-chrome garbage
from 2 companies' `careers_page` scrapes rather than real jobs losing legitimate signal, points
away from treating this primarily as an **enrichment-code** bug needing (a) a `score_is_fallback`
DB flag or (b) a retry-before-fallback change. Both would help the batch-failure case, but neither
fixes the actual problem visible in the data: garbage non-job titles are reaching the scorer at all
— and notably, ILS-049's ATS-priority fix (confirmed board outranks `careers_page`) **does not
rescue this**, because that fix only resolves *conflicts* when the same `job_url` appears from two
sources; Taboola's fake garbage `job_url`s never collide with its real Greenhouse `job_url`s, so
ILS-049's fix never gets a chance to apply here. The higher-leverage fix is upstream, in
`careers_agent.py`'s title-quality filtering (extending `_is_nav_text()`/the existing title checks
to catch `"Skip to ..."` phrases, bare department-filter labels, and markdown-artifact fragments
like the ones found here) — stopping this garbage from ever reaching the scorer in the first
place, which also saves the (small but nonzero) token cost of scoring it.

Separately, and cheaply: adding a single `logger.debug`/`logger.info` line at the exact point
`score_map.get(str(idx), 0.5)` fires (something the code doesn't do today, unlike its sibling
batch-failure paths) would close the observability gap for good, letting any future audit like
this one answer "was this a real fallback?" definitively instead of doing DB/log archaeology.
This is a small, targeted addition — much smaller in scope than the ticket's original
`score_is_fallback` DB-flag option — and doesn't require deciding anything about retries or
scoring-prompt changes.

No fix implemented here, per this ticket's investigation-only charter. Full suite unaffected —
399 passing (no code changes made).

---

### ILS-052 — Title-quality pre-filter for careers_page + fallback-score log line

**Status:** DONE
**Priority:** P1

**Background:** ILS-051's investigation (live-verified) found the real current fallback-score rate
is 22/249 (8.8%) since 2026-06-25, not the misleading 55% headline (238-264 of those were a single
stale legacy batch from before `seed_companies()` was fixed). Of the 22, the large majority are
nav-chrome garbage from Taboola's and Outbrain's `careers_page` scrapes (`"Skip to main content"`,
category-filter labels, markdown-artifact fragments like `"![career_page_positions-general"`) —
the same documented problem as ILS-043/044/047, not a new scoring bug. Two of the 22 are more
ambiguous (`"Integration Engineer"` at SimilarWeb reads like a real title, not chrome — Cowork's
independent review flagged this; don't assume all 22 are garbage without checking each one).
ILS-049's ATS-priority fix can't rescue Taboola's case here specifically, since these are garbage
`job_url`s that never collide with Taboola's real Greenhouse-sourced URLs — they're a separate row
entirely, not competing for the same slot.

**Decision (the user, 2026-07-23):** both of ILS-051's recommended fixes, together.

**Scope — two parts:**

**Part 1 (the real fix, higher rigor required):** add title-quality pre-filtering to
`careers_agent.py` so obvious nav-chrome patterns (`"Skip to "`-prefixed strings, bare
category/department labels, markdown-artifact fragments like a leading `![`) are discarded before
a job ever reaches the scorer — not after. Use the 20 confirmed-garbage titles from ILS-051's
investigation (and any others found in the current Taboola/Outbrain `careers_page` rows) as the
real-data basis for the filter's test cases; verify the 2 ambiguous titles are NOT caught by
whatever pattern is chosen (a filter broad enough to catch "Skip to main content" but narrow
enough to spare "Integration Engineer" needs real regression tests proving both directions, not
just the garbage side). This touches the same file ILS-044 hardened — same discipline: real HTML
fixtures where possible, not synthetic-only examples.

**Part 2 (cheap, independent):** add a `logger.debug`/`logger.info` line at
`agents/enrichment_agent.py`'s `score_map.get(str(idx), 0.5)` fallback site — the sibling
batch-failure paths already log; this specific path currently doesn't, which is exactly what made
ILS-051's investigation unable to fully separate the two fallback cases post-hoc. Closes that
observability gap for any future audit.

**Verification tier:** Part 1 requires a full `/qa-gate` per `CLAUDE.md`'s own scoped default — a
filter that's too aggressive risks silently dropping real jobs, which is a correctness regression
in the write path, not just a config tweak; default to requiring QA when in doubt, and this
qualifies. Part 2 is self-verification (a log line, no behavior change).

**Developer completion notes (2026-07-23, branch `fix/ils-052-title-filter-and-fallback-log`):**

**Part 1:** extended `careers_agent.py`'s existing `_NAV_EXACT`/`_NAV_PREFIXES` two-list design
(the same exact-match-only pattern already established for `"Learn More"`/`"Apply Now"`, chosen
deliberately over inventing a new heuristic) — added the bare category/department labels, the
`"Skip to "` prefix, and the leading `"!["` markdown-artifact prefix. All additions are exact-match
or safe-prefix-match only, matching the file's own documented rationale for why substring matching
was rejected there.

Real-data tests in `tests/integration/test_careers_agent.py`: `test_is_nav_text_catches_all_confirmed_garbage_titles`
uses the actual 20 confirmed-garbage titles pulled live from `data/il-job-scraper.db` during
ILS-051; `test_is_nav_text_does_not_catch_ambiguous_ils051_titles` asserts the 2 ambiguous titles
("Integration Engineer", "Data") are NOT caught — both directions tested, per this ticket's own
emphasis that over-broad filtering is the real risk; `test_extract_jobs_filters_ils051_garbage_before_it_reaches_the_scorer`
proves the filtering happens end-to-end via `_extract_jobs_from_html()`, not just at the isolated
`_is_nav_text()` function level.

Mutation-tested twice, per the ticket's explicit ask to prove both directions:
1. Removed the new exact-match entries — confirmed the garbage-side tests failed, reproducing the
   exact un-fixed behavior (`"See Jobs"` correctly un-caught, `"Business Strategy"` back in the
   extracted jobs list).
2. Deliberately over-broadened the filter (added a substring check for `"data"`/`"product"`) —
   confirmed the ambiguous-title test and the extraction test both failed (`"Data"` wrongly caught,
   `"Data Platform Engineering Team Leader"` wrongly dropped) — proving the test suite would catch
   an over-aggressive filter, not just a too-weak one.

Both mutations reverted, confirmed clean (`git diff` empty against the committed state), full
suite green after each.

**Part 2:** added a `logger.info` line at `enrichment_agent.py`'s `score_map.get(str(idx), 0.5)`
site — the exact silent path ILS-051 found produces zero log output, unlike its sibling
batch-failure paths. New test `test_score_jobs_logs_when_job_id_missing_from_response` in
`tests/unit/test_enrichment.py` confirms the log fires for the missing job_id and not for the one
that scored successfully. Mutation-tested: removed the log line, confirmed the test failed,
restored, confirmed green.

Test count 399→403. Full suite: 403 passing.

**QA-gate (explicit role-switch): ACCEPT.** Independent full-suite run (403 passed). Adversarially
checked all 452 distinct titles in the real production DB — only the 25 confirmed-garbage ones
caught, zero real titles wrongly filtered; also hand-tried 19 plausible real-title variants
("Product Manager", "General Counsel", "Skip Tracing Specialist", etc.) — all correctly survive.
Independent mutation test, different from Dev's own: introduced a subtle typo in the `"skip to "`
prefix (`"skip too "`) rather than repeating Dev's wholesale-removal/over-broadening mutations —
both garbage-detection tests failed with a clear message, confirming sensitivity to a realistic
single-character regression. Reverted, confirmed clean, full suite green.

Merged to `main` via `--no-ff` from `fix/ils-052-title-filter-and-fallback-log`.

---

### ILS-029 — Re-enable LinkedIn scraping

**Status:** DONE
**Priority:** P1

**Background:** `config/settings.yaml`'s `sources.linkedin` has been `false` since an Apify credit
limit was hit; the inline comment says `# TEMPORARY: Apify limit reached, resets 2026-07-17` — that
date has passed (today is 2026-07-26 per the most recent production digest the user shared). This has
been referenced informally throughout this session (ILS-021, ILS-027, ILS-041, ADR-001) as the one
design fork explicitly reserved for the user's own call, never implemented until now — the user's
decision, 2026-07-26: re-enable.

LinkedIn was this pipeline's highest-quality source before it was disabled — real historical DB
data shows LinkedIn jobs scoring 0.82–0.88 (e.g. "DevOps Engineer", "Senior DevOps Engineer,
Application Services"), well above anything `careers_page` has produced even after ILS-044/052's
fixes (best `careers_page` score seen this session: 0.65). Re-enabling should materially increase
the volume of jobs crossing the 0.7 instant-alert threshold, not just the aggregate digest count.

**Fix:**
1. Flip `sources.linkedin` from `false` to `true` in `config/settings.yaml`. Remove the now-stale
   `TEMPORARY... resets 2026-07-17` comment (past its own predicted date — matches this project's
   established discipline against stale inline comments, e.g. the `.env.example` placeholder
   lessons from ILS-033/036/038).
2. Verify Apify balance/credit status is actually healthy before recommending a real run — don't
   just assume the "resets 2026-07-17" comment was accurate. `startup_check.py::check_apify_balance()`
   already gates every real run against `min_balance_usd` (`config/settings.yaml`'s `apify:` block,
   currently `1.0`) and safely aborts with an alert if insufficient — this is an existing safety
   net, not something to build, but worth confirming it still behaves correctly given how long
   LinkedIn has been off.
3. Test via `python main.py run --agent linkedin` (already auto-approved, scoped to just this
   source — does not touch careers_page/boards, does not cost the full pipeline's worth of API
   calls) to confirm real results come back before considering this done. Inspect actual returned
   job titles/scores, not just a summary count — same discipline as every source-touching change
   this session.
4. Confirm ILS-021's LinkedIn NOT-keyword quoting fix (`config/linkedin_urls.yaml`) still holds —
   it's been many days since it was last live-verified; a quick sanity check is warranted given how
   long this source has been dormant, not a full re-investigation.

**Verification tier:** self-verification (config-only, same tier as ILS-041/046/048) — but this
does touch real Apify spend once live, so the `--agent linkedin` scoped test in step 3 must show
real, correct results before declaring done, not just "the flag is now true."

---

## Ticket status

| Ticket | Title | Status |
|---|---|---|
| ILS-001 | Foundation: scraper pipeline, DB, systemd | DONE |
| ILS-002 | Claude-based relevance scoring | DONE |
| ILS-003 | CV Tailor (Analyser Agent) | DONE |
| ILS-004 | Enrichment Agent | DONE |
| ILS-005 | Job boards agent (Greenhouse + Lever) | DONE |
| ILS-006 | Systemd fix: paths and User= removal | DONE |
| ILS-007 | Test suite (214 tests) | DONE |
| ILS-008 | Apify partial-failure notification | DONE |
| ILS-009 | Notification channel abstraction | DONE |
| ILS-010 | Startup check: Apify credit balance warning | DONE |
| ILS-011 | Missed-run detection | DONE |
| ILS-012 | Dashboard improvements | DONE |
| ILS-013 | Config validation on startup | DONE |
| ILS-014 | Score only new jobs | DONE |
| ILS-015 | README | DONE |
| ILS-016 | LICENSE | DONE |
| ILS-017 | Pre-publish security audit (user-only) | DONE |
| ILS-018 | .gitignore review | DONE |
| ILS-019 | CI pipeline | DONE |
| ILS-020 | Production bug fixes (June 17th logs) | DONE |
| ILS-021 | LinkedIn precision-targeting: Sr/Sr. NOT-keyword gap | DONE |
| ILS-022 | Seniority detection: wider scan window + regex years-of-experience | DONE |
| ILS-023 | Seniority word-boundary matching (fix substring-within-word false positives) | DONE |
| ILS-024 | Investigate Aqua Security title-concatenation (scraping data quality) | DONE |
| ILS-025 | Design and document PM/Dev/QA role separation | DONE |
| ILS-026 | Multi-user / seniority parametrization (V2 scope) | DEFERRED |
| ILS-027 | Cost-estimate accuracy: Apify billed per-result, not per-query | DONE |
| ILS-028 | Audit 13 companies stuck failing careers-page scraping; corrected a false premise | DONE |
| ILS-029 | Re-enable LinkedIn scraping | DONE |
| ILS-030 | auto-degrade DB state never read back into eligibility: wire it up or retire it? | DONE |
| ILS-031 | Fix `_anchor_title()` for job cards where location precedes title (Aqua Security) | DONE |
| ILS-032 | backup.path placeholder never configured; scheduled service reports failed despite pipeline success | DONE |
| ILS-033 | Firecrawl fallback logging crashes on Unicode under systemd's locale | DONE |
| ILS-034 | Lever source has zero companies configured: populate or retire? | DONE |
| ILS-035 | Aqua Security location_raw comes back empty (same root-cause class as ILS-031, different field) | DONE |
| ILS-036 | Security test-coverage gaps: `_safe_slug()`, SQL param., Telegram escaping, placeholder-truthiness audit, log leakage | DONE — items 1/2/3/5 shipped; item 4 split into ILS-038 |
| ILS-037 | Missing regression tests for four documented Critical Implementation Rules | DONE |
| ILS-038 | Shared placeholder-value detection to harden startup/API-key validation | DONE |
| ILS-039 | Digest shows raw UTC time instead of local time; degraded-company flag reads too technical | DONE |
| ILS-040 | Retire AllJobs and Drushim entirely (dead code, never wired into a real run) | DONE |
| ILS-041 | Expand company roster: add 8 Israeli unicorns not currently tracked | DONE |
| ILS-042 | `--company`-scoped runs unconditionally send a full production Telegram digest | DONE |
| ILS-043 | Investigate careers_page scraping data quality across the existing roster | DONE (investigation only) |
| ILS-044 | Harden shared careers_page extraction strategy | DONE |
| ILS-045 | Investigate Sisense's real zero-signal problem (fresh cause unknown) | DONE (investigation only) |
| ILS-046 | Add greenhouse_slug: sisense (fix for ILS-045's finding) | DONE |
| ILS-047 | Investigate real ATS coverage across the roster (strategic sourcing question) | DONE (investigation only) |
| ILS-048 | Backfill 12 confirmed ATS slugs found by ILS-047 | DONE |
| ILS-049 | Flip source-conflict priority: confirmed ATS board outranks careers_page (ADR-001) | DONE |
| ILS-050 | Reusable ATS-probe CLI tool with human-confirmation step (ADR-001) | DONE |
| ILS-051 | Investigate scoring-fallback reliability (the ~0.5 default-score finding) | DONE (investigation only) |
| ILS-052 | Title-quality pre-filter for careers_page + fallback-score log line | DONE |
