# IL Job Scraper — Living Spec v6.66
> **Project name: IL Job Scraper** (`il-job-scraper`). Paste everything from the horizontal rule onward directly into Claude Code.
> Living spec — updated in-place as codebase evolves. Previous versions v1–v6.1 are changelog artifacts.
> v6.66 changes (2026-07-29, /cleanup, no ticket — routine housekeeping): **Removed dead weight found by two `/cleanup` passes, both scoped to Confirmed-only findings and verified via the full test suite before commit.** Pass 1 (`26fd72b`, merged `131c538`): dropped 4 `pyproject.toml` dependencies declared but never imported anywhere in tracked code — `pandas`, `apscheduler` (superseded by the systemd timer; a stray `docs/SPEC.md` note about "APScheduler (already in deps)" for a containerized path that was never built is the only remaining trace), `sqlite-utils`, `pytest-mock` (no `mocker` fixture used anywhere). Removing them also purged `git-filter-repo` from the venv as a side effect (`uv remove` re-syncs to the lockfile; it was never a declared dependency, just installed out-of-band for the v6.65 history rewrites — no impact, those passes were already complete). Pass 2 (`0618af4`, merged `997e75e`): removed 15 unused imports across 13 files (`agents/orchestrator.py`, `logging_config.py`, `scrapers/utils.py`, and 10 test files), each individually verified via whole-file grep (single occurrence = just the import line) before removal. Both passes: 403/403 passing, both on a `chore/cleanup` branch merged `--no-ff` per the project's own branch convention. Separately pruned `.claude/settings.local.json` from 148 to 37 entries (local-only, not tracked by git) — dropped ~90 one-off entries (narrow per-company `curl` allowlists, one-time `systemd-run` ILS-033 repro commands, scratchpad-path greps from the v6.65 security scan) and one genuine policy-conflicting grant found in the process: a standing `systemctl --user start ... --property=Type=oneshot` permission that bypassed this project's own "pause for confirmation on service start" rule, left over from a debugging session. No code/behavior change beyond the removals themselves; test count unchanged at 403.
> v6.65 changes (2026-07-29, pre-publish security scrub, no ticket — ad-hoc pass ahead of making the repo public): **Real-name and dependency-vulnerability audit, run directly at the user's request rather than through the ticket flow.** Scan surfaced two things the earlier `1e39c74` redaction pass (2026-07-23) had missed: (1) 3 remaining instances of the real first name reintroduced by later ILS-029 doc updates in `docs/SPEC.md` and `docs/TICKETS.md`, fixed with a plain content commit; (2) the redaction had only ever touched current-tree file content — git author/committer identity, commit message text, and historical file content (older blob versions of `CLAUDE.md`, `docs/SPEC.md`, `docs/TICKETS.md`, `LICENSE`, and a `tests/integration/test_careers_agent.py` docstring) all still carried the real name throughout history. Resolved via three sequential `git filter-repo` passes, each backed up first (`git bundle create --all`, saved outside the repo at `~/il-job-scraper-history-backups/`) and each independently re-verified against a fresh clone of the actual pushed `origin/main` (not local state) before proceeding to the next: **pass 1** — `--mailmap`, rewrote every author/committer name to `igalhub` across all commits, email untouched (already handled in the 2026-07-03 audit); **pass 2** — `--replace-message`, word-boundary regex scrub of the real name from commit message bodies (`%B`, not just `%s` — the earlier 2026-07-29 same-day scan had only checked subjects and wrongly reported this surface clean); **pass 3** — `--replace-text`, same scrub applied to blob content, which retroactively emptied one commit's diff (`chore: use GitHub handle for LICENSE copyright holder` + its merge) and auto-pruned both (commit count 226→224; content at HEAD unaffected, confirmed via matching tree-hash before/after). Each pass force-pushed only after explicit approval, never speculatively. A local-identity leak was caught mid-process: a fresh commit (`pip-audit` addition, below) briefly reintroduced the real name because the machine's *global* `~/.gitconfig` `user.name` had never been updated — fixed with a repo-local `git config --local` override plus (separately, by the user directly, since this assistant's tooling hard-refuses to touch git config) a global `~/.gitconfig` fix; the bad commit was amended (local-only, never pushed, so safe to amend) before landing. Final state re-verified via fresh clone across five surfaces — author/committer, commit subjects, full commit message bodies, working tree, and every blob object in history — all zero matches. Separately, added `pip-audit` as a dev dependency (`pyproject.toml`/`uv.lock`, `uv add --dev pip-audit`) to close the one gap the scan couldn't otherwise fill (no scanner was previously installed, and this repo's own `pip install` rule blocks it without explicit approval): 75 dependencies scanned, zero known vulnerabilities. Per `CLAUDE.md`'s Never-delegate rule, the final pre-publish call (git history blob scan, full clean-clone smoke test) remains the user's own, done independently — this entry documents the assistant-run first pass only. No code/behavior change; test count and suite unaffected.
> v6.64 changes (2026-07-27, fix/ils-029-reenable-linkedin, ILS-029): **Re-enabled LinkedIn scraping** — flipped `sources.linkedin` from `false` to `true` in `config/settings.yaml` (the user's decision, 2026-07-26; the credit-limit outage the flag guarded against had a stale "resets 2026-07-17" comment, long past). Also reworded `agents/orchestrator.py`'s matching disabled-branch log line, which repeated the same stale date. Verified `startup_check.py::check_apify_balance()`'s existing gating logic is intact and unmodified — it aborts the run only when balance is confirmed below `min_balance_usd`, and defaults to proceeding on any connectivity/parsing uncertainty. Spot-checked ILS-021's quoted `NOT "keyword"` LinkedIn exclusion fix (`config/linkedin_urls.yaml`) still holds — no unquoted `NOT` regression found. Live-tested via `python main.py run --agent linkedin`: all 8 role queries succeeded (one transient Apify request error recovered via the existing retry-after-30s path), 44 raw jobs → 18 after dedup → 14 after seniority filter → 12 newly scored, several real LinkedIn results landing well above the 0.7 instant-alert threshold (e.g. Wiz "DevOps Engineer" 0.88, Wiz "Site Reliability Engineer (SRE)" 0.85). Fixed one test broken by the flag flip: `test_sources_summary_includes_greenhouse_and_lever` asserted an exact `sources` key set that didn't yet account for LinkedIn now being attempted (mocked to return `[]`) alongside careers_page/greenhouse/lever — updated the expected set, not the orchestrator logic. Test count unchanged at 403 (no new tests; one existing assertion updated), full suite 403 passing. Self-verification tier (config-only per the ticket's own tier call), but real Apify spend was incurred via the scoped live test as required before declaring done. Independently re-verified by the user (config diff, test fix, and all 6 reported top job titles/scores pulled directly from the live DB) before merge. Merged to `main` via `--no-ff` from `fix/ils-029-reenable-linkedin`.
> v6.63 changes (2026-07-23, fix/ils-052-title-filter-and-fallback-log, ILS-052, both of ILS-051's recommended fixes together): **Part 1 — extended `careers_agent.py`'s existing exact-match `_NAV_EXACT`/`_NAV_PREFIXES` two-list filter (same design already established for "Learn More"/"Apply Now") to catch the real garbage titles ILS-051 confirmed live**: bare category/department labels (`"Product"`, `"General"`, `"Business Strategy"`, etc. — exact match only, since a real title is never *exactly* one of these bare words), `"Skip to "`-prefixed nav chrome, and leading `"!["` markdown-artifact fragments. Deliberately reused the file's existing design rather than inventing a new heuristic — same low-false-positive philosophy already documented there. Real-data regression tests use the actual 20 confirmed-garbage titles from ILS-051's live DB query, plus a dedicated non-regression test for the 2 titles the user's review flagged as NOT garbage (`"Integration Engineer"`, `"Data"`) — both directions tested, not just the garbage side. Mutation-tested twice: (1) removed the new exact-match entries, confirmed the garbage-side tests failed reproducing the un-fixed behavior; (2) deliberately over-broadened the filter (substring match on `"data"`/`"product"`), confirmed the ambiguous-title tests correctly caught it — proving the test suite would catch the filter being too aggressive, not just too weak. **Part 2** — added a `logger.info` line at `enrichment_agent.py`'s silent `score_map.get(str(idx), 0.5)` fallback site (previously logged nothing at all, unlike its sibling batch-failure paths — the exact observability gap ILS-051 found), confirming via a new test that it fires for the missing job_id and not for the one that scored successfully; mutation-tested (removed the log line, confirmed the test failed, restored, confirmed green). Part 1 required a full `/qa-gate` per `CLAUDE.md`'s scoped rule (correctness regression risk in the write path); Part 2 was self-verification (log line, no behavior change). 4 new tests (3 in `tests/integration/test_careers_agent.py`, 1 in `tests/unit/test_enrichment.py`). Test count 399→403. Full suite: 403 passing.
> v6.62 changes (2026-07-23, investigate/ils-051-scoring-fallback, ILS-051, investigation only — no code changes): **Quantified the `~0.5` default-score finding from ILS-043 — the 55% headline (286/517 jobs at exactly 0.5) is misleading, dominated by one stale legacy batch, not current pipeline behavior.** 238 of the 286 were all scraped on a single day (2026-06-17) with `company_id IS NULL` — the exact signature of the pre-fix `seed_companies()` bug already documented in `CLAUDE.md`. **Excluding that batch, the real current rate is 22/249 (8.8%) since 2026-06-25**, and 20 of those 22 are unambiguous nav-chrome/category garbage from Taboola's/Outbrain's `careers_page` scrapes (`"Skip to main content"`, department-filter labels, markdown-artifact fragments) — the same documented garbage-scraping problem from ILS-043/044/047, still live as of today (2026-07-23), not a new scoring bug on its own (the other 2 — "Integration Engineer" at SimilarWeb and "Data" at Lightricks — are a real title and a genuinely ambiguous one respectively, not garbage; caught in independent review before merge). A control comparison (a healthy batch of real titles, 2026-06-25, showing a smooth 0.0→0.78 gradient with only 2/36 genuinely-ambiguous jobs at 0.5) rules out "Claude just lands on 0.5 sometimes" as the explanation for the garbage batch, where 20/21 items in a single batch collapsed to identically 0.5 — a signature far more consistent with a mechanical default than varied per-item judgment. **Cannot fully distinguish the two fallback code paths from current evidence, and this gap is itself the real finding**: checked `errors.log` at the exact real timestamps involved — zero matching API/parse-error log lines, ruling out the whole-batch-failure path (which does log); but the *other* path — a single `job_id` missing from an otherwise-successful batch response (`score_map.get(str(idx), 0.5)`) — logs nothing at all when it fires, and the raw Claude response is never persisted, so it's genuinely undecidable post-hoc whether Claude judged the garbage itself or silently fell back. **Recommendation:** the higher-leverage fix is upstream in `careers_agent.py`'s title-quality filtering (catch `"Skip to..."`/department-label/markdown-artifact patterns before they ever reach the scorer) rather than a DB-level `score_is_fallback` flag or retry-before-fallback change — ILS-049's ATS-priority fix doesn't rescue this case, since Taboola's fake garbage `job_url`s never collide with its real Greenhouse URLs. Separately, a single log line at the silent per-item fallback site would close the observability gap cheaply for future audits. No fix implemented — investigation only, per this ticket's charter. Full suite unaffected: 399 passing (no code changes).
> v6.61 changes (2026-07-23, feat/ils-050-ats-probe-tool, ILS-050, per ADR-001 — last of the three ADR-001 tickets): **Packaged ILS-047's manual ATS-probe methodology into a reusable, read-only CLI tool.** New `scrapers/ats_probe.py` + `python main.py probe-ats --company "<name>"` / `--all-unconfigured`. Generates 5 slug-guess variants per company (raw `linkedin_slug`, hyphen-stripped, lowercase-no-spaces, first-word-only, common-suffix-stripped — pure function, independently unit-tested) and probes Greenhouse/Lever/Ashby's public APIs, applying the same two-way authenticity check ILS-047 did manually: Greenhouse's job payload has a `company_name` field to cross-check directly; Lever and Ashby have no such field, so their hosted pages' `<title>` is cross-checked instead — live-verified during implementation that Lever's page genuinely 404s for a fake slug (a real existence signal) while **Ashby's hosted page returns 200 with a generic "Jobs" title shell for ANY slug, real or fake** — a discovery not caught during ILS-047's manual pass, since Ashby's *API* 404s correctly on a fake slug and was the only check run there; this tool now explicitly guards against trusting Ashby's page in isolation. A one-time `sanity_check_fake_slug_rejected()` per probe run confirms each platform's existence signal still behaves as expected, rather than trusting it silently. **Never writes to `config/companies.yaml`** — reports candidates only, per ADR-001's explicit false-positive-risk constraint; a human confirms and edits config by hand. Ashby hits are labeled "confirmed, no scraper support yet" (re-confirmed `job_boards_agent.py` still has no Ashby scraping before writing that message). Re-ran the tool against the exact 18 companies ILS-047 found no board for (Wix, Fiverr, Imperva, SentinelOne, eToro, Varonis, Rapid7, Radware, ironSource, Outbrain, Datorama, BigPanda, Kaltura, Perion, Allot, Cellebrite, AudioCodes, Synamedia) — all 18 came back "no board found," exact match to ILS-047's manual result, no false negatives introduced. Mutation-tested the authenticity check itself (the safety-critical logic ADR-001 flags): forced `_name_matches()` to always return `True`, confirmed 4 tests failed reproducing the exact false-positive `ProbeHit` a real bug here would produce (including a mismatched-company-name Greenhouse hit wrongly marked "confirmed"), restored, confirmed green. Self-verification tier held as predicted — no DB writes, no dedup/idempotency logic touched. Documented in `CLAUDE.md` (Key File Locations + Approval Rules) and allow-listed `python main.py probe-ats*` in `.claude/settings.json`, same category as the existing `verify-greenhouse`/`verify-lever` entries (read-only 3rd-party API calls, no config writes). ADR-001's Action Items updated — all 4 items now merged or (this one) pending final review; ADR-001 closes out once this lands. 28 new tests (`tests/unit/test_ats_probe.py`, `tests/integration/test_ats_probe_network.py`). Test count 371→399. Full suite: 399 passing.
> v6.60 changes (2026-07-23, fix/ils-049-ats-priority, ILS-049, per ADR-001): **Flipped dedup/conflict-resolution priority so a confirmed ATS board outranks `careers_page`, but only for companies with a configured `greenhouse_slug`/`lever_slug`.** `agents/enrichment_agent.py`'s `deduplicate()` used a single flat `SOURCE_PRIORITY` dict (`linkedin > careers_page > greenhouse > lever`) for every URL/fuzzy-title conflict — backwards for the 19 companies with a confirmed ATS board per ILS-047, where `careers_page` is this project's least reliable source. Added `ATS_SOURCE_PRIORITY` (`linkedin > greenhouse > lever > careers_page`) and `_ats_configured_companies()` (reads `config/companies.yaml` directly, no threading through call sites — matches this codebase's existing pattern of config-loader functions called where needed); `_source_priority()` picks the ATS table per-job based on whether that job's `company_name` has a configured slug, falling back to the legacy table otherwise — so companies with no ATS slug are provably unaffected (`careers_page` remains their only real source). Real-data regression tests use Taboola (`greenhouse_slug`) and Cloudinary (`lever_slug`) — both genuinely configured in `config/companies.yaml` as of ILS-048, so the test exercises the real config lookup, not a mock; Taboola's careers_page title is representative of ILS-043/044's documented nav-chrome pattern, not a live fetch (taboola.com is DNS-blocked in this sandbox, per ILS-043's own finding). Mutation-tested: reverted `_source_priority()` to always use the legacy table, confirmed the 2 new ATS-priority tests failed reproducing the old (wrong) `careers_page`-wins outcome, restored, confirmed green. 4 new tests in `tests/unit/test_enrichment.py`; existing dedup tests (using company name "Acme", not in config) continue to pass unmodified — serving as an additional non-ATS regression check. Test count 367→371. Full suite: 371 passing.
> v6.59 changes (2026-07-23, fix/ils-048-backfill-ats-slugs, ILS-048): **Backfilled 8 of the 12 ATS slugs ILS-047 confirmed live** — added `greenhouse_slug` for Payoneer, Cato Networks, Taboola, AppsFlyer, JFrog, LivePerson, and `lever_slug` for WalkMe, Cloudinary to `config/companies.yaml` (one line each, `scraper: full` kept as-is, established precedent). Confirmed `job_boards_agent.py` has no Ashby support before starting (only Greenhouse/Lever) — the other 4 ILS-047 hits (Redis Labs, monday.com, Wiz, Snyk are all Ashby-only) are **not backfilled**; no config field added for them since nothing would read it. Verified each addition the correct way per the ILS-046 finding (`--company` doesn't exercise this path) — called `scrapers/greenhouse.py::scrape()`/`scrapers/lever.py::scrape()` directly: Cato Networks (4 jobs), Taboola (2), AppsFlyer (1), WalkMe (2) returned real DevOps/SRE-matching Israel postings. Payoneer, JFrog, LivePerson, and Cloudinary returned 0 — investigated further rather than accepting at face value: cross-checked the raw board APIs directly and confirmed each has real Israel postings, but none match this pipeline's DevOps/SRE/infra/support role keywords (e.g. Payoneer's Israel jobs are Backend Developer, Product Manager, Treasury Analyst, etc.) — correct filtering, not a bug. Config-only, self-verification tier per `CLAUDE.md`. No test changes; full suite unaffected, 367 passing.
> v6.58 changes (2026-07-23, investigate/ils-047-ats-coverage, ILS-047, investigation only — no code/config changes): **Quantified real ATS coverage across the roster, raised by the user after the ILS-043→046 chain.** Of 37 `scraper: full` companies, 31 had no known ATS slug (6 already had `greenhouse_slug`). Live-probed all 30 non-Comeet candidates (Aqua Security excluded, already-known Comeet) against Greenhouse/Lever/Ashby with multiple slug variants, verifying every hit's authenticity against the board's own page title or `company_name` field (not just a 200 status) — confirmed Ashby genuinely 404s on invalid slugs first. **Result: 12 of 30 (40%) have a real, live ATS board** — Payoneer (Greenhouse, 132 jobs), Cato Networks (Greenhouse, 126), Taboola (Greenhouse, 86), AppsFlyer (Greenhouse, 58), WalkMe (Lever, 55), JFrog (Greenhouse, 35), Cloudinary (Lever, 28), Redis Labs (Ashby, 28), LivePerson (Greenhouse, 17), monday.com (Ashby, 8), plus Wiz and Snyk (both real Ashby boards, 0 current postings). **Headline finding: Taboola** — one of ILS-043's originally-assumed "clean reference" companies, later corrected to 100% nav-chrome garbage — **has 86 real jobs sitting on an unused Greenhouse board the whole time**, the clearest possible evidence that generic scraping can fail completely on a company with a perfectly good structured source already available. Combined with the 6 already-configured + Aqua's Comeet case: 19 of 37 (51%) of the roster has some real structured ATS presence — essentially half. **Recommendation: this supports a real architecture conversation (auto-probing for a known ATS board rather than manual per-company discovery, and reconsidering source priority so a confirmed board is authoritative over the generic scrape), not just continued ticket-by-ticket config backfill** — though the 12 confirmed slugs found here are also an immediate, near-zero-risk fast win regardless of the architectural decision, since the verification work is already done. No code/config changes — investigation only, per this ticket's charter. Full findings in `docs/TICKETS.md`.
> v6.57 changes (2026-07-23, fix/ils-046-sisense-greenhouse-slug, ILS-046): **Added `greenhouse_slug: sisense` to `config/companies.yaml`, per ILS-045's finding.** Re-verified live before committing: `boards-api.greenhouse.io/v1/boards/sisense/jobs` still resolves (200 OK, 5 current postings). **Real finding during verification: this ticket's own prescribed smoke test (`python main.py run --company "Sisense"`) cannot exercise this fix at all** — `agents/orchestrator.py:156`'s `if not single_company: boards_jobs = await job_boards_agent.run(...)` explicitly skips the only code path that reads `greenhouse_slug` whenever `--company` is used. Confirmed empirically, not just by code-reading: SimilarWeb (an existing company with `greenhouse_slug` configured since ILS-034) has **zero** `greenhouse`-source rows in the DB ever, despite its slug resolving fine. Verified the real mechanism instead: called `scrapers/greenhouse.py::scrape()` directly — returned 0 jobs, but confirmed this is *correct* filtering, not a bug: none of Sisense's 5 currently-live postings (Community Manager, two Sales roles, Product Marketing Manager, Technical Account Manager) match this pipeline's DevOps/SRE-focused role keywords. Directly verified each underlying layer separately against the real live API response: the geo-filter (`_is_israel_location`) correctly passes 4/5 postings, and each item parses cleanly into a `JobPosting` (title/location/URL all correct) when the role-keyword filter is bypassed in a scratch test — proving the fetch→parse→geo-filter pipeline is fully functional, and the 0-job result is solely the (correct) role filter rejecting non-matching postings on today's board content. Config-only change, self-verification tier per `CLAUDE.md`'s scoped rules (same tier as ILS-041). No test changes; full suite unaffected, 367 passing. Merged to `main` via `--no-ff` from `fix/ils-046-sisense-greenhouse-slug`.
> v6.56 changes (2026-07-23, investigate/ils-045-sisense-zero-signal, ILS-045, investigation only — no code changes): **Found Sisense's real cause: its careers page ships an empty `<div id="job-positions-table"></div>` populated client-side by a Greenhouse embed script (`boards.greenhouse.io/embed/job_board/js?for=sisense`), and the div is still empty even after waiting 15 seconds (5x production's 3-second wait) with `wait_for_selector` — ruling out ILS-043's original render-timing theory as the fix. This is Cluster-B-shaped per ILS-043's classification (real data not in the DOM at fetch time), not a selector-matching problem.** The hardcoded `job_containers` selector matches only the 3 employee-testimonial cards ILS-044 already identified — never anything related to the real Greenhouse-embedded listings. **A much more reliable fix than waiting for the embed to render: Sisense runs a real Greenhouse board, directly queryable via `boards-api.greenhouse.io/v1/boards/sisense/jobs` — confirmed live, 200 OK, 5 clean real jobs with real titles/locations/URLs.** This is the exact same mechanism already configured via `greenhouse_slug` for 5 other companies (SimilarWeb, Armis, Transmit Security, Lightricks, Innovid), which entirely bypasses the fragile client-side-rendering path. Recommended fix: add `greenhouse_slug: sisense` to `config/companies.yaml` — checked precedent directly, all 5 existing `greenhouse_slug` companies keep `scraper: full` alongside it rather than switching to `linkedin_only`, so recommend following the same pattern (harmless no-op careers-page path, not a new cost). No code changes — investigation only, per this ticket's charter (same as ILS-024/043). Full diagnosis in `docs/TICKETS.md`.
> v6.55 changes (2026-07-23, fix/ils-044-harden-shared-extraction, ILS-044): **Fixed `_anchor_title()`'s title-concatenation bug — but only for Wiz, not the other 5 companies ILS-043 grouped into "Cluster A."** Re-verified all 6 via the actual `_extract_jobs_from_html()` function (not raw anchor `get_text()`, which is what ILS-043's diagnosis had used) before writing any fix: eToro, Kaltura, Aqua Security, and JFrog already extract clean, correctly-separated titles today — their zero-plausible relevance scores reflect genuinely low-relevance job categories (Sales/Marketing/Customer Success) for this user's DevOps-focused search, not an extraction bug. Only Wiz showed real concatenation (47/50 titles). **Also found Sisense's "dropped-job bug" isn't a bug**: the `div.position` elements matching the hardcoded selector are employee-testimonial bio cards ("Dennis Ong, Manager, Information Technology" in a "meet our team" section), not job postings — confirmed via the parent DOM (an `.aside` div with a `name-wrap`/`<h4>` and full bio blurb). These have no application link, so the existing "discard entries with no href" behavior is correct, not a bug — a fix was written, confirmed to be a no-op against real Sisense HTML, and reverted rather than kept as unproven dead code. **Fix implemented:** `_anchor_title()` gained a new step (after `.pos_name`, before the generic child-scan fallback) that scans for the first `<p>` tag anywhere in the anchor's subtree via `anchor.find("p")` — catches Wiz's shape, where the real title is nested several levels inside a single wrapper div that's the anchor's only direct child, defeating the existing "first non-nav direct child" step. Placed after `.pos_name` deliberately: Aqua Security's Comeet markup uses `<p>` tags for location/department too, in `.pos_location`/`.pos_department`/`.pos_name` order, so scanning for a bare `<p>` first would grab the wrong element there — verified with a dedicated regression test. 8 new tests in `tests/integration/test_careers_agent.py` using real HTML fixtures captured via live Playwright fetches (`tests/fixtures/careers_html/*.html`) for Wiz plus 4 regression-baseline companies (eToro, Kaltura, Aqua Security, JFrog) — exceeding the ticket's required 2-3 baseline companies. Mutation-tested: removed the new `<p>`-scan step, confirmed the fixture-based tests failed with the exact concatenated garbage reappearing, restored, confirmed green. Test count 359→367. Live-verified via `python main.py run --company` for every company touched, inspecting actual stored rows: Wiz's one genuinely new job came back clean; Kaltura's two new jobs also clean; no regression on the baseline companies. **Known limitation:** `INSERT OR IGNORE` means already-stored garbage rows under existing job URLs aren't retroactively cleaned — improvement rolls in gradually as those postings close and get re-scraped, not backfilled by this fix. **QA-gate (explicit role-switch): ACCEPT.** Independent full-suite run, independent mutation test (confirmed the same failures with a different mutation than Dev's own), adversarial ordering check found a pre-existing class of risk (not new, doesn't affect any verified company). Merged to `main` via `--no-ff` from `fix/ils-044-harden-shared-extraction`. **Follow-up flagged:** Sisense's real zero-signal problem is still unsolved and needs its own fresh investigation now that this ticket ruled out the originally-assumed cause.
> v6.54 changes (2026-07-23, investigate/ils-043-careers-page-quality, ILS-043, investigation only — no code changes): **Diagnosed why 10 of 16 companies with `careers_page` rows had zero jobs scoring above 0.3.** Live-verified via Playwright/httpx against the real sites, same discipline as ILS-024/031/035 — found three distinct root-cause clusters, all tracing to the same gap: `_extract_jobs_from_html()`'s three hardcoded CSS-selector lists don't match most companies' actual (often React/Vue SPA) DOM structure. **Cluster A** (Wiz, eToro, Kaltura, SimilarWeb, Aqua Security, JFrog-partial): real job anchors present but caught alongside nav/social chrome via the loose fallback matcher, and `_anchor_title()` falls through to its last-resort full-text branch (no heading/`.pos_name` on these sites), concatenating title+department+location with no separator — also explains `location_raw` being empty on every row investigated, since `location_el`'s selector never matches either. **Cluster B** (ironSource, Radware, Transmit Security, monday.com): confirmed live that real job data isn't in the DOM at all at fetch time (likely client-side XHR or an embedded widget) — reproduced ironSource's and Radware's exact garbage title sets via direct extraction-function calls against live-fetched HTML. **Sisense**: a third, standalone bug — real listings match the hardcoded selector (`div.position`) but the title-extraction logic only handles nested-heading or anchor-tag cases, dropping this shape silently; production's actual garbage rows suggest a possible render-timing race (3/3 of my own attempts succeeded, so not directly reproduced). Aqua Security's id-447 row explained the same way (render-timing fragility), not a new bug. **Correction to the ticket's own framing:** Taboola/Outbrain are NOT a clean reference point — 100% of their rows are nav/UI chrome despite scoring `~0.5` (likely a default-fallback score, not a genuine Claude judgment), meaning the ticket's own `>0.3` "plausible" threshold is unreliable as a health signal. Cellebrite (403 from this sandbox, real production got through) and Perion/Taboola/Outbrain (DNS failures) could not be reliably live-verified from this environment. **Recommended fix-approach split, for the user's decision:** Cluster A + Sisense + the location_raw gap → harden the shared generic extraction strategy (benefits all `scraper: full` companies, doesn't scale as per-company fixes); Cluster B → per-company wait-strategy/embed-detection work, since the right approach is inherently site-specific; blocked sites → re-verify from the real production host first; scoring-threshold reliability → candidate for its own ticket. No code changes — investigation only, per this ticket's charter (same as ILS-024). Full diagnosis in `docs/TICKETS.md`.
> v6.53 changes (2026-07-23, fix/ils-042-suppress-digest-for-company-runs, ILS-042): **Fixed `--company`-scoped runs unconditionally sending a real production Telegram digest.** Root cause: `agents/orchestrator.py:236-237`'s `if run_status == "success": await send_digest(summary)` fired regardless of `single_company`, surfaced when ILS-041's own 8 `python main.py run --company "<name>"` smoke tests sent 7 real digests within a 2-minute window. No data-integrity risk (idempotent `INSERT OR IGNORE` writes) — purely notification noise. Fix: condition changed to `if run_status == "success" and not single_company:` — `write_run(final_run, db_path)` stays unconditional, so scoped runs still get a DB run-history record, only the Telegram send is suppressed. Considered and rejected (the user): an opt-out `--no-notify` flag, same "must remember to use it" failure shape as the ILS-033 placeholder bug. New test `test_single_company_run_does_not_send_digest` in `tests/integration/test_orchestrator.py`, alongside the existing `test_success_sends_digest`/`test_failure_does_not_send_digest` coverage for the unscoped cases. Mutation-tested: reverted the guard to the unconditional version, confirmed the new test failed with a clear assertion (`digests_sent` non-empty), restored, confirmed green again. Test count 358→359. Self-verification tier (control-flow fix, no DB schema/write-path change), held to full mutation-testing rigor per this ticket's own requirement. Merged to `main` via `--no-ff` from `fix/ils-042-suppress-digest-for-company-runs`.
> v6.52 changes (2026-07-23, fix/ils-038-placeholder-detection, ILS-038): **Closed ILS-038 — generalized the ILS-033 Firecrawl placeholder-truthiness bug to the 2 more instances ILS-036's audit found.** Added `config/validation.py::is_placeholder_value(value: str | None) -> bool`, per the user's plan-gate decision: exact-match only against the 4 known `.env.example` placeholder strings (`your_token_here`, `your_key_here`, `your_bot_token_here`, `your_chat_id_here`), `None`/empty string also `True` — deliberately no substring/prefix heuristic, since `startup_check.py` gates every real scheduled run and a false positive there would block a real key. All 3 scoped call sites updated: `mcp/firecrawl.py::is_available()`, `startup_check.py::_check_env_vars()`, `agents/enrichment_agent.py`'s `ANTHROPIC_API_KEY` read — `scrape_url()`'s own separate Firecrawl check was explicitly left alone, out of scope. Each site's existing "not configured" behavior is unchanged (Firecrawl skips cleanly, the other two fail loudly); only what counts as "not configured" widened. 9 new tests in `tests/unit/test_validation.py` cover all 4 known placeholders, `None`/empty, and realistic real-key shapes for Apify/Anthropic/Telegram-bot-token/Telegram-chat-ID (all correctly `False`) — plus explicitly pin a known scope boundary: a placeholder value with a trailing inline comment appended (the literal ILS-033 incident shape) is *not* caught by exact-match, a deliberate trade-off of the zero-false-positive design, not an oversight. 1 new regression test each in `test_startup.py`/`test_enrichment.py`; ILS-036's own `test_is_available_true_even_for_known_placeholder_value` (which had deliberately pinned the buggy behavior to force a visible diff once fixed) flipped to assert the corrected behavior. Test count 347→358. **QA-gate (explicit role-switch): ACCEPT.** Independent full-suite run, mutation-tested the helper (caught and fixed a real test-quality gap in the enrichment_agent regression test — see `docs/TICKETS.md` for detail), adversarial real-key-shape check found no false positives. Merged to `main` via `--no-ff` from `fix/ils-038-placeholder-detection`.
> v6.51 changes (2026-07-23, feature/ils-041-expand-roster, ILS-041): **Expanded the company roster from 42 to 50, adding 8 Israeli unicorns the user approved over a multinational alternative (StarkWare Industries, Moon Active, DriveNets, Hibob, Earnix, Next Silicon, StoreDot, Decart).** Every `linkedin_slug` live-verified to resolve to the real company's LinkedIn page; every `careers_url` live-checked as the real, current careers page. Checked all 8 against Greenhouse's and Lever's public APIs directly (`boards-api.greenhouse.io`/`api.lever.co`, same method ILS-034 used) — none are backed by either, so no `greenhouse_slug`/`lever_slug` added. **Every one of the 8 was smoke-tested via `python main.py run --company "<name>"`, and every one's `scraper: full` mode failed the same way**: the generic careers-page scraper returned page-chrome/nav text as fake "job titles" (`"Careers"`, `"VIEW OPEN POSITIONS"`, `"MORE INFO"`, `"submit your cv"`, filter-menu country/department names for Earnix) with `location_raw` empty on every row — not caught by the summary log line alone (which reported plausible-looking "N new jobs" counts), only surfaced by inspecting the actual stored rows. Decart's Ashby-hosted board returned a clean 0 jobs across all 3 scrape strategies (Playwright/httpx/Firecrawl) rather than garbage — still flagged rather than trusted, per the same no-silent-add rule. All 8 corrected to `scraper: linkedin_only` (the same pattern already used for Check Point/CyberArk/Amdocs's unscrapable Workday portals), each with an inline comment documenting the specific garbage observed. All garbage rows deleted from the local DB before commit. **Known limitation, not resolved this session:** the `linkedin_only` path itself could not be end-to-end verified against real LinkedIn results, because LinkedIn scraping is currently disabled in this environment (Apify limit reached) — only the LinkedIn slug's existence was verified, not that scraping it actually surfaces these companies' jobs — the user's explicit decision was to merge anyway, since these 8 simply sit at zero results until LinkedIn scraping is re-enabled (ILS-029), with no risk in the meantime. Config-only change; self-verification tier per `CLAUDE.md`'s scoped QA-pass rules (no DB schema/write-path change). No test changes; full suite unaffected, 347 passing. Merged to `main` via `--no-ff` from `feature/ils-041-expand-roster`.
> v6.50 changes (2026-07-23, chore/ils-040-retire-alljobs-drushim, ILS-040): **Retired two Israeli job-board scrapers entirely — implemented, but never actually wired into a real run (`job_boards_agent.py`'s `run()` only ever gathered Greenhouse and Lever; the other two functions existed but were never called).** Decision (the user, 2026-07-23): fully remove rather than leave as unused infrastructure — different from ILS-034's call on Lever, which stays present since it might get a real candidate later; these two get no such benefit-of-the-doubt. Full sweep across 21 referencing files: both scraper modules and their two HTML fixtures deleted; `job_boards_agent.py`'s two now-dead run functions and their imports removed, module docstring updated; `agents/orchestrator.py`'s per-source counting loop narrowed to `("greenhouse", "lever")` (this alone is what stops the digest from showing a 0-count line for the retired sources — `send_digest()` has no hardcoded source list of its own, it just iterates whatever `RunSummary.sources` actually contains); `storage/models.py`'s `JobPosting.source` validator enum narrowed to the 4 remaining sources (no existing DB rows used the removed values — confirmed safe); `agents/enrichment_agent.py`'s `SOURCE_PRIORITY` dict narrowed to match. 10 dedicated tests removed from `tests/integration/test_job_boards_scrapers.py`; incidental source-string references in `test_db.py`, `test_enrichment.py`, `test_models.py`, `test_telegram.py`, `test_orchestrator.py` updated to a still-valid source (mostly `greenhouse`) or restructured to test the same real behavior without naming the retired sources — including `test_orchestrator.py`'s `test_sources_summary_includes_greenhouse_and_lever`, whose assertions on the removed sources' 0-counts were replaced with a `set(summary.sources) == {...}` check proving no leftover keys survive. `storage/db.py::migrate_linkedin_urls()`'s docstring and its regression test (which used one of the retired sources as the canonical example of a non-LinkedIn URL legitimately containing '?') both reworded to use Greenhouse instead, preserving the same real protection being tested. `CLAUDE.md`'s opening line and source-priority rule updated to describe removal, not "disabled." `docs/SPEC.md` itself swept across ~25 non-changelog locations (goals list, source-strategy tables, ASCII architecture diagram, fallback-chain section, file-structure tree, dependency comment, DB schema comment, §5.4's own writeup, CLI examples, dashboard mockup, cost-summary table, Appendix A build-phase list — renumbered after merging the two retired-scraper phase entries into one — and the V3 roadmap note); `docs/PRD.md` and `README.md` swept the same way. `main.py`'s two `verify-greenhouse`/`verify-lever` CLI echo lines claiming failed slugs "fall back to LinkedIn/AllJobs automatically" (never actually true) corrected to LinkedIn only. **Not removed:** `scrapers/utils.py::parse_relative_date()` — technically now has no live caller either (its only real callers were the two retired scrapers), but it wasn't in this ticket's originally-scoped 21 files and removing it would be scope creep beyond what was authorized; flagged as a finding for a decision, not silently removed. **Historical record left untouched, per instruction:** `docs/SPEC.md`'s own changelog entries, and (judgment call, flagged for confirmation) `docs/TICKETS.md`'s pre-existing historical ticket entries (ILS-001, ILS-005, ILS-015) that mention the two retired scrapers as accurate-at-the-time build history — treated the same as SPEC.md's changelog rather than rewritten, consistent with this project's established convention of not rewriting historical ticket text (e.g. ILS-007's test count was left as a valid historical snapshot earlier this session). 10 tests removed, full suite 357→347, all passing. `python main.py run --dry-run` completed successfully with zero references to either retired scraper anywhere in its output.
> v6.49 changes (2026-07-23, fix/ils-039-digest-readability, ILS-039): **Fixed two digest usability issues found from an actual production run.** (1) Timezone bug: `send_digest()`'s `date_str` formatted `started_at` (stored as UTC in `agents/orchestrator.py`) with no local-time conversion — a run genuinely fired at the scheduled 08:00 Israel time displayed as `05:00`, unconverted. Fixed with a real timezone-aware conversion via `zoneinfo.ZoneInfo("Asia/Jerusalem")` (handles the IDT/IST seasonal transition automatically, not a hardcoded UTC+3 offset). (2) Degraded-company flag wording was too technical for a phone glance: no singular/plural handling ("1 companies") and a trailing raw `python main.py list-companies` CLI reference. Reworded to `"{name} has been failing to scrape repeatedly"` (singular) / `"{N} companies have been failing to scrape repeatedly: {names}"` (plural), dropping the CLI reference entirely. Existing ILS-030 tests (`test_digest_flags_degraded_companies`, `test_digest_omits_degraded_section_when_empty`) updated for the new wording; 2 new tests added (`test_digest_shows_local_israel_time_not_utc`, `test_digest_flags_single_degraded_company_singular`). Both fixes mutation-tested: reverting the timezone conversion made the new test fail on the wrong hour; reverting the pluralization fix made the new test fail on "1 companies" — both restored, full suite green. Self-verification tier (display-only logic, no DB writes, no idempotency/dedup path touched). Test count 355→357. Merged to `main` via `--no-ff` from `fix/ils-039-digest-readability`.
> v6.48 changes (2026-07-23, test/ils-037-reliability-regression-tests, ILS-037): **Closed ILS-037 — regression tests for four documented Critical Implementation Rules that had zero direct test coverage.** (1) SQLite lock retry (`storage/db.py::_retry()`): 2 new tests in `tests/unit/test_db.py` confirming a transient lock recovers within budget and a permanent lock retries exactly 5 times with 500ms backoff then re-raises. (2) Prompt caching: 1 new test in `tests/unit/test_enrichment.py` confirming `score_jobs()`'s constructed API payload actually includes `cache_control: {"type": "ephemeral"}` on the system prompt block. (3) `job_id`-as-array-index scoring mapping: 1 new test constructing a 2-job batch with a response missing one index, confirming the present index maps back to the correct job and the missing one falls back gracefully (0.5) rather than silently taking the other job's score. (4) Apify retry-once-then-skip: 1 new test in `tests/unit/test_apify_client.py` (with `asyncio.sleep` mocked, unlike the two pre-existing real-30s-sleep tests in the same file) confirming exactly one retry attempt and a clean `ApifyError`, not a crash, once exhausted. All 5 new tests mutation-tested: each underlying protection was temporarily broken, the test failed with a clear message, restored, confirmed green again — no actual bug found in any of the four behaviors, all confirmed correct as documented. Test count 350→355. Merged to `main` via `--no-ff` from `test/ils-037-reliability-regression-tests`.
> v6.47 changes (2026-07-23, main, ILS-036/037/038 docs): **Closed ILS-036's remaining open item via an explicit decision, opened two new tickets.** ILS-036 marked DONE — items 1/2/3/5 (shipped in v6.46) merged to `main`; item 4's shared placeholder-value-detection helper is deferred, not bundled, into its own ticket (**ILS-038**) per the user's explicit sign-off decision, since it's a real production-code change touching startup validation that gates every real scheduled run — it needs its own plan-gate, not a ride-along inside a test-addition ticket. **ILS-038** opened (shared `is_placeholder_value()`-style helper design, hard constraint: no implementation without an explicit plan-gate first). **ILS-037** opened (regression tests for four documented Critical Implementation Rules with no direct test coverage — SQLite lock retry, prompt caching, `job_id`-index scoring mapping, Apify retry-once-then-skip) — no plan-gate hold, straight to implementation. Docs-only; no code changes; test count unchanged at 350.
> v6.46 changes (2026-07-23, test/ils-036-security-regression-tests, ILS-036): **Expanded and partially implemented ILS-036, closing security test-coverage gaps found by a full-codebase security review plus a follow-up audit.** Five items, four fully implemented (pure test-addition, no production code change): (1) `_safe_slug()` path-traversal tests (`tests/unit/test_analyser_agent.py`, 9 tests) confirming scraped company/title input can never escape the `analyses/` output directory; (2) SQL-parameterization regression tests (`tests/unit/test_db.py`, 4 tests) passing a `'; DROP TABLE jobs; --`-style payload through `upsert_job`/`get_company_id`/`update_job_status`/`get_existing_relevance_scores` and confirming literal storage, table intact; (3) Telegram HTML-escaping regression guard (`tests/unit/test_telegram.py`, 3 tests) covering `send_instant_alert`/`send_digest`/`send_tailor_complete` against a `<script>` payload and an unclosed `<b>` tag, using the existing `respx`-mock-and-capture pattern from ILS-030; (5) a secret-leakage-in-logs test (`tests/unit/test_logging_config.py`, 1 test) confirming a fake `Authorization: Bearer` header value never appears in `log_scrape_error()`'s output. All 17 new tests across these four items were mutation-tested: each underlying protection was temporarily broken, the relevant test(s) failed with a clear message, then both were restored and reconfirmed green. **Item (4)** audited every `is_available()`-equivalent truthiness check in the codebase for the ILS-033 placeholder-truthiness pattern beyond Firecrawl — found two more instances (`startup_check.py::_check_env_vars()` for all 4 required env vars, `agents/enrichment_agent.py`'s `ANTHROPIC_API_KEY` check), proposed a shared `is_placeholder_value()`-style helper, but withheld implementing it pending the user's explicit sign-off (a real production code change, not test-addition, per this ticket's own flag-before-implementing gate). Added one hardening test (`tests/unit/test_firecrawl.py`) pinning the known-gap behavior of the existing `mcp/firecrawl.py::is_available()` instance regardless of that pending decision — also mutation-tested (confirmed it would fail once the pending fix lands, so the fix can't land silently unnoticed). Test count 332→350. Merged to `main` via `--no-ff` (`68e6209`).
> v6.45 changes (2026-07-23, docs/ils-034-lever-retire, ILS-034): **Closed ILS-034 — the "Confirmed Lever companies" table (§5.4) was actively wrong, corrected to state the real, disproven outcome.** Live-verified all 8 candidates via `verify_slug()` (plus hyphenated variants matching the `linkedin_slug` convention, in case the original guesses were just formatted wrong), after first confirming the check mechanism itself against a known-real Lever account (`netflix` → HTTP 200, valid empty postings array) to rule out a sandbox/connectivity artifact. Every one of the 8 candidates — including AppsFlyer, which the table marked "✓ Confirmed" — returned a genuine `{"ok":false,"error":"Document not found"}` from Lever's own API. The "Confirmed" label was never actually backed by a live check. **Decision: retire, don't widen the search** — unlike ILS-031's Comeet investigation, there's no concrete positive signal here to justify checking the remaining ~34 companies against an already-demonstrated 0/8 hit rate on a P3 ticket. `get_lever_companies()`, `scrapers/lever.py`, `job_boards_agent.py::_run_lever()`, and the `verify-lever` CLI command are all untouched — harmless, fully-wired infrastructure with nothing currently configured to use it. Fixed a second stale reference in the same file (a `lever_slug: appsflyer   # confirmed` line in an illustrative `companies.yaml` example). Docs-only; no code changes; test count unchanged at 332.
> v6.44 changes (2026-07-22, fix/ils-030-degraded-companies-db-path, ILS-030 CI fix): **Fixed a CI break introduced by v6.43's merge, caught the same day.** `orchestrator.run()`'s call to the new `get_degraded_companies()` was made with no arguments, so it always queried the default `storage.db.DB_PATH` instead of the `db_path` parameter `run()` actually received — invisible locally because the local machine's default DB already had a real, seeded `companies` table from prior manual runs, but a fresh CI checkout has no file at the default path at all, so all 14 `test_orchestrator.py` tests using isolated temp DBs failed with `sqlite3.OperationalError: no such table: companies`. **Fix:** `get_degraded_companies(db_path=db_path)` — one-line, threads the existing parameter through. No new tests needed; the existing `test_orchestrator.py` suite already exercises `db_path` isolation and now passes cleanly. Full suite 332/332 passing.
> v6.43 changes (2026-07-23, feat/ils-030-degraded-company-digest-flag, ILS-030): **Resolved ILS-030's open design question — retire the automatic-wiring path, promote `consecutive_failures` from dashboard-only to digest-flagged.** `config/companies.yaml` remains the sole, human-edited source of truth for scraper eligibility; `get_active_companies()` is unchanged, no code change there. Two reasons for this direction: (1) `reset_company_failures()` already self-heals the counter on any successful scrape (3 call sites in `careers_agent.py`) — an auto-flipped-and-skipped company would have no path back to a reset, a second unscoped design problem wiring would have introduced; (2) ILS-028 showed the real failure mode was a working dashboard signal sitting unnoticed for ~12 runs, not a lack of automation — the fix is visibility, not action. **Implementation:** new `RunSummary.degraded_companies: list[str]` field (`storage/models.py`), populated in `orchestrator.run()` via a new `storage.db.get_degraded_companies()` helper (`SELECT name FROM companies WHERE consecutive_failures >= 3`). `notifications/telegram.py::send_digest()` adds a conditional `⚠️ N companies failing repeatedly: ...` section, present only when non-empty, matching the existing `expired_str`/`cost_str` pattern. Clarified `python main.py set-scraper`'s docstring/help text (no behavior change) — DB record-keeping only, does not affect real eligibility — closing a preexisting point of confusion. `CLAUDE.md`'s companies.yaml/DB description updated to state this as a settled decision, not an open question. 2 new tests in `tests/unit/test_telegram.py` (flag section present/absent). Self-verification tier (read-only reporting, no DB writes). Test count 330→332. Live verification: nothing currently at `consecutive_failures >= 3` in the real DB (highest is Armis at 2) — not forced, unit tests are the primary proof, same pattern as ILS-035.
> v6.42 changes (2026-07-23, fix/ils-035-aqua-location-raw, ILS-035): **Fixed Aqua Security's empty `location_raw` — same root cause as ILS-031, different field, much smaller fix.** `_extract_jobs_from_html()`'s `location_el` selector (`agents/careers_agent.py`) is a flat OR-list of CSS selectors, not a decision tree like `_anchor_title()` — no ordering/priority question to design around, unlike ILS-031. **Fix:** appended `.pos_location` to the existing selector string (`"span.location, div.location, .job-location, span.city"` → `"...span.city, .pos_location"`) — purely additive, since `select_one()` already tries alternatives in order and takes the first match; cannot affect any company without a `.pos_location` element. 2 new tests in `tests/integration/test_careers_agent.py`: one reusing ILS-031's real captured Aqua anchor fixture (confirms `location_raw` now extracts `"Hyderabad, India"` via `_extract_jobs_from_html()`, a different function than ILS-031 touched), one confirming the existing `span.location` convention is unaffected. Mutation-tested: broke the `.pos_location` selector, confirmed the real-data test failed with a clear message (`'' == 'Hyderabad, India'`), restored, confirmed green again. Test count 328→330. Live end-to-end re-run against Aqua Security correctly no-op'd (`0 new jobs`) — `INSERT OR IGNORE` means the existing DB row from ILS-031's run isn't retroactively fixed by a fix to extraction logic; the fixture-based real-data test is the primary proof here, same weight ILS-031 gave it. QA-gate run (extraction logic writing `location_raw` to the DB, same reasoning as ILS-031).
> v6.41 changes (2026-07-22, fix/ils-031-aqua-anchor-title, ILS-031): **Fixed the Aqua Security title-extraction bug ILS-024 diagnosed — a narrow, deterministic fix, not a change to the shared heuristic.** Confirmed via a live Playwright fetch (matching the production scraper's own path) that Aqua's careers page (Comeet WP-plugin embed) renders job cards as `<a class="careers_pos_item">` containing `<span class="pos_location">`, `<span class="pos_department">`, `<span class="pos_name">` (the real title), in that order, no heading tags — fully confirming ILS-024's WebFetch-based inference. Checked all 37 non-`linkedin_only` companies (of 42 total; 5 are `linkedin_only`) for the same pattern: only one other Comeet user (eToro), which embeds via an unrelated client-side `COMEET.init()` widget with no `.pos_name` equivalent — **not a generalizable "Comeet fix,"** a genuine one-company case. Rejected a location-shape regex alternative given `_is_nav_text()`'s documented history of fuzzy-heuristic regressions. **Fix:** added a `.pos_name` branch to `_anchor_title()` (`agents/careers_agent.py`), ordered after the existing heading check and before the generic first-non-nav-child fallback — a pure DOM-structure check, no company-name string matching, zero blast radius on the other 37 companies (confirmed via an explicit regression test). 3 new tests in `tests/integration/test_careers_agent.py`, including a real-data fixture built from the actual captured Aqua anchor HTML. Mutation-tested: broke the `.pos_name` selector, confirmed the real-data test failed with a clear message, restored, confirmed green again. Test count 325→328. QA-gate run (title-extraction logic writing to the DB, per `CLAUDE.md`'s scoped QA-pass requirement).
> v6.40 changes (2026-07-22, fix/ils-033-firecrawl-unicode-logging, ILS-033 correction): **Resolution superseded — Firecrawl configured with a real key, not disabled.** v6.39 (below) shipped a "disable Firecrawl" fix — `.env`'s `FIRECRAWL_API_KEY` cleared, relying on `mcp/firecrawl.py`'s existing `is_available()` guard — on the correct finding that no Firecrawl account had ever actually been set up. Before that reached `main`, the user signed up for Firecrawl's free tier (1,000 credits/month) and configured a real key, restoring the originally-designed third-tier fallback (`docs/SPEC.md`'s strategy: Playwright → httpx+BS4 → Firecrawl → skip) instead of leaving it disabled. The root-cause diagnosis in v6.39 (wrong systemd-locale hypothesis, real cause the unedited `.env.example` placeholder) is unchanged and still correct — only the resolution changed. `.env.example`'s fix (comment moved to its own line) and the new `CLAUDE.md` rule on placeholder truthiness both stand regardless of this correction. **First-ever real end-to-end verification of the Firecrawl fallback tier:** `python main.py run --company "Armis"` (Armis defeats both Playwright and httpx per the ILS-028 audit — HTTP 403 bot-blocking) now shows real `[firecrawl]` invocation log lines instead of zero, with a real key behind them for the first time since this fallback tier was designed. Also folded in a small adjacent fix: `.env.example`'s stale `# Backup path — configured in config/settings.yaml under backup.path` comment (leftover from before ILS-032 removed that key) corrected to describe the actual current default. Test count unchanged at 325.
> v6.39 changes (2026-07-22, fix/ils-033-firecrawl-unicode-logging, ILS-033): **Full re-scope after the original systemd-locale hypothesis was proven wrong.** Original theory: `systemd/il-job-scraper.service`'s missing `LANG`/`LC_ALL`/`PYTHONIOENCODING` caused Firecrawl fallback logging to crash on an em-dash under systemd's minimal locale; `Environment=` lines were added on that basis. A live incident that same evening (an accidentally-triggered real production run, after those lines were already applied and reloaded) reproduced the identical crash anyway — proving the fix was a no-op for this bug. **Real root cause, found by direct file inspection, no live repro needed:** `.env`'s `FIRECRAWL_API_KEY` was the literal, unedited `.env.example` placeholder, comment included: `your_key_here   # optional — leave blank to skip Firecrawl`. `is_available()` only checks truthiness, so this garbage string passed as "configured." The em-dash in `— leave blank` lands at index 34 of the real `f"Bearer {api_key}"` header string — an exact match to the crash's reported position — and `httpx`'s header encoding hardcodes ASCII (`_normalize_header_value()`: `value.encode(encoding or "ascii")`, a literal, not locale-driven), throwing while *constructing* the outgoing request, before any bytes ever reached Firecrawl's servers. Firecrawl has never been successfully called even once; no Firecrawl account has ever actually been set up. **Fix:** disabled Firecrawl rather than configuring a real key — `.env`'s `FIRECRAWL_API_KEY` set to genuinely empty (the existing `is_available()`/`if not api_key: return ""` guard in `mcp/firecrawl.py` already does the right thing once the value is actually empty; no code change needed). `.env.example`'s `FIRECRAWL_API_KEY` line fixed so a verbatim copy-paste can't reproduce this — its comment moved to its own line above the key instead of a trailing inline comment. The `Environment=PYTHONIOENCODING=utf-8`/`LANG=en_US.UTF-8`/`LC_ALL=en_US.UTF-8` lines added under the original (wrong) hypothesis were kept in the unit file as harmless general hygiene for a service that logs arbitrary scraped web content — but they are not what fixed this bug. New CLAUDE.md rule added: `.env` values must never be left as unedited `.env.example` placeholder copies. No application code changed; `tests/unit/test_firecrawl.py` already uses `monkeypatch` exclusively and needed no changes. Test count unchanged at 325.
> v6.38 changes (2026-07-22, fix/ils-032-backup-path, ILS-032): **Fixed the `backup.path` placeholder that was crashing every scheduled run's `ExecStartPost` and making `systemctl` report the whole service as failed despite the pipeline itself succeeding.** Root cause: `main.py`'s `backup()` already had a correct default (`Path.home() / ".il-job-scraper-backup"`) — it was only overridden because `config/settings.yaml`'s `backup.path` was still the literal unfilled placeholder `"/path/to/backup/il-job-scraper"`. Scoping decision: no dedicated backup drive is actually in use, so rather than configuring a real drive path, removed the `backup:` block from `config/settings.yaml` entirely and let the code's own default take over — confirmed via grep that nothing else references the `backup` settings key, and `startup_check.py`'s required-config schema has no `backup` section. Corrected 5 places in this file (one more than originally scoped) that described `/path/to/backup/il-job-scraper` as a real, intended target, including a "900GB free on backup drive" line that was always aspirational, never actually configured. `python main.py backup` confirmed to succeed standalone, producing a real file at `~/.il-job-scraper-backup/il-job-scraper_YYYYMMDD.db`. Live `ExecStartPost` confirmation deferred to the next scheduled run (Thu 2026-07-23 08:00). No `test_backup_creates_dated_file` exists as an actual pytest test (Section 12's listing was spec pseudocode only) — no test changes. Test count unchanged at 325.
> v6.37 changes (2026-07-22, ILS-024/ILS-031): **ILS-024 closed — Aqua Security title-concatenation confirmed as a genuine, ongoing gap, not stale data.** Investigated via three independent checks: (1) DB timeline cross-reference — jobs 119/127/128/282, scraped before ILS-020's merge (2026-06-28), show the old full-blob concatenation (pre-`_anchor_title()` code); job 423, scraped 2026-07-16 (after both ILS-020 and ILS-023), shows a *different* bad title (location-only, `"Ramat-Gan, Israel"`) — the bug changed shape rather than disappearing. (2) Live `WebFetch` of `aquasec.com/about/careers` (2026-07-22) confirms the page's current structure (location→department→title→blurb, no separating whitespace) still triggers the failure. (3) Root cause pinpointed: `_anchor_title()`'s "first non-nav child with text > 3 chars" heuristic (`agents/careers_agent.py:60-61`) assumes title precedes location/department in DOM order — Aqua Security's page puts location first, violating that assumption. No code changes — investigation-scope only, per ILS-024's original charter. New ILS-031 opened for the fix (needs its own plan-gate; must first confirm the inferred DOM structure with real HTML/Playwright access, since ILS-024's inference came from WebFetch's markdown-flattened text, not raw HTML). No test changes.
> v6.36 changes (2026-07-22, docs/ils-025-pm-dev-qa-role-separation, ILS-025): **PM/Developer/QA role separation adopted, closing a gap deliberately left open through ILS-021–024.** New CLAUDE.md section "PM/Developer/QA Role Separation" inserted immediately after the existing Change Process section (which stays fully intact — this supplements it, doesn't replace it): role definitions (PM owns TICKETS.md/SPEC.md and never writes code; Developer implements one ticket at a time and never self-approves; QA verifies independently, mutation-tests safety-critical tests, and proves fixes with before/after comparisons), a per-ticket checklist, a scoped QA-pass requirement (real adversarial `/qa-gate` pass required for DB writes, idempotency/dedup logic, batch/migration operations, and CV Tailor file-generation — self-verification suffices for config-only, docs-only, and clean pure-function changes), a note on how this composes with Cowork's outer-loop ship-gate review (additive, not redundant), and the never-delegate rule for the final pre-publish security audit (already established practice per ILS-017). Also fixed stale test-count references found in the same pass, at the root rather than just correcting the number: `CLAUDE.md`'s Change Process step 3 hardcoded "280 tests" — removed the hardcoded number entirely and pointed it at this file's own header instead, leaving one place to keep in sync, not two. This file's own Section 12 header had drifted too — it was last accurate at "297 tests... as of v6.29" while later versions (v6.31 through v6.34) each raised the real count to 325 without the header being updated; corrected to the current figure. `docs/TICKETS.md`'s file header ("All 318 tests must pass...") was stale the same way and fixed the same way. Design verified against project-template/CLAUDE.md (canonical base) and three sibling projects using the same pattern (docker-sentinel, expiry-watcher, kube-sentinel — kube-sentinel completed 12 tickets this way) plus claude-config's `/dev` and `/qa-gate` command definitions. No code changes; no test changes.
> v6.35 changes (2026-07-22, fix/ils-028-auto-degraded-company-audit, ILS-028): **Corrected a false premise about auto-degraded companies, and audited 13 companies stuck failing careers-page scraping.** Started from the assumption that the DB's `scraper`/`consecutive_failures` auto-degrade (`increment_company_failures()`) was silently skipping 13 companies with no recovery path. Traced the real code path and found this wrong: `orchestrator.run()` → `get_active_companies()` → `load_companies()` (`config/loader.py:27-28`) reads `config/companies.yaml` only, never the DB; `careers_agent.py`'s eligibility filter and `python main.py list-companies` do the same. All 13 companies already said `scraper: full` in the YAML — none were ever actually skipped; they've been genuinely failing every real run for ~12 runs straight, for real per-company reasons, while the DB accumulated a misleading `linkedin_only` flag that nothing reads. Section 1.6 updated with this correction. Per-company audit (7 confirmed causes: Allot/Datorama/Sisense — HTTP 200, selector mismatch; Armis/Cellebrite — HTTP 403 bot-blocking, accepted limitation; Fiverr/SentinelOne — HTTP 404, no working URL fix found; 6 inconclusive due to this session's sandbox having unreliable DNS/Playwright networking for those specific domains — see `docs/TICKETS.md` ILS-028 for the full table). DB hygiene reset applied (`scraper: full`, `consecutive_failures: 0` for all 13) so the misleading state doesn't persist. `CLAUDE.md`'s Critical Implementation Rules updated with the corrected finding. New ILS-030 ticket opened (investigation/design only, undecided) for whether to wire the DB state into real eligibility or retire it to a reporting-only signal. No code changes to `get_active_companies()`, `careers_agent.py`, or any eligibility path. No test changes.
> v6.34 changes (2026-07-22, feat/ils-027-cost-estimate-accuracy, ILS-027): **Cost-estimate model fixed — Apify bills per-result, not per-query.** `agents/orchestrator.py::_estimate_cost()` previously charged `linkedin_queries × cost_per_run` (flat 0.006/query); worse, the call site computed `linkedin_queries` as `len(load_settings().get("roles", {}) or {}) or 8` — `settings.yaml` has no top-level `roles` key, so this **always** evaluated to the literal `8` regardless of config or whether LinkedIn was even enabled, which is why every digest showed "~$0.05" no matter what actually happened (confirmed against 3 separate real Telegram runs). Confirmed via web search against Apify's own actor listing (`curious_coder/linkedin-jobs-scraper`): billing is $1/1,000 results (~$0.001/result), usage-based. **Fix:** `_estimate_cost()` now takes `linkedin_results` (renamed from `linkedin_queries`) and charges `linkedin_results × apify.cost_per_result`; the call site passes `sources.get("linkedin", 0)` — the real per-run LinkedIn result count already captured at `orchestrator.py:146`, needing no new plumbing, and correctly absent-not-zero for single-agent runs where LinkedIn was never attempted. `config/settings.yaml`: `apify.cost_per_run: 0.006` → `apify.cost_per_result: 0.001`. `startup_check.py`'s `_REQUIRED` schema, `README.md`'s config table, and `tests/unit/test_startup.py`'s mock fixture updated in the same commit — `validate_settings()` aborts every run (including `--dry-run`) on a missing required key, so the rename would have broken all runs if any of these were missed. `python main.py run --dry-run` confirmed to complete cleanly (exit 0, `status=success`) post-change. New `tests/unit/test_orchestrator.py` (no prior unit-level test file existed for this module): 4 tests directly against `_estimate_cost()`, mutation-tested. Test count 321→325.
> v6.33 changes (2026-07-22, fix/ils-021-sr-keyword-gap, ILS-021): **Discovered and fixed the real bug behind the Sr/Sr. NOT-keyword gap: LinkedIn silently ignores unquoted NOT terms entirely.** Started as a narrower fix (add a 4th `NOT Sr` term after "Sr. DevOps Engineer" (Zadara) was found slipping through) but live Chrome verification found something bigger: a control-query comparison showed the devops_engineer query with `NOT Senior NOT Principal NOT Staff NOT Sr` returned the **identical 42-result count**, including the identical "Senior DevOps Engineer" postings, as the same query with no NOT clause at all. LinkedIn's job search silently no-ops on bare/unquoted NOT terms — the entire v6.30 NOT-keyword premise was broken from the start. **Fix:** quote every NOT term. `NOT "Senior"` alone dropped results 42→27 and removed the "Senior" posting; the full quoted chain (`NOT "Senior" NOT "Principal" NOT "Staff" NOT "Sr."`) verified to behave consistently (27 results, all inspected titles clean). Applied to the 3 `[junior, mid]` role URLs only. `config/linkedin_urls.yaml` header comment rewritten to document this as a load-bearing gotcha (same class as the Apify `urls`/`searchUrls` schema bug and the geoid bug); same rule promoted into `CLAUDE.md`'s Critical Implementation Rules. **Downstream safety confirmed:** `detect_seniority()` run directly against both live "Senior" postings found during investigation — both correctly classified `"senior"`; `enrichment_agent.run()` applies `apply_seniority()` unconditionally regardless of source — so this was a cost problem (Apify billing for scraped-then-discarded results) the whole time, never a leakage problem. **Known empirical gap:** quoted `NOT "Sr."` specifically unverified — no live "Sr"/"Sr."-titled posting existed in the current week's result set to test against (original Zadara example had rotated out of the 7-day window); assumed to behave like the verified "Senior" case. Checked whether the Apify actor (`curious_coder/linkedin-jobs-scraper`, plus two "advanced" alternatives) exposes a native title-exclude parameter as a more reliable mechanism than LinkedIn UI query strings — none of the 3 checked do; query-string filtering remains the only option. Relevant to ILS-027/ILS-029: once confirmed at scale, real LinkedIn result volume for these 3 queries may land closer to the original ~82%-reduction figure (151→27) than the "NOT is fully inert" scenario would suggest. 3 new tests in `tests/unit/test_config.py` guarding the quoted-NOT-term URL construction (318→321).
> v6.32 changes (2026-07-16, fix/seniority-word-boundary-matching, ILS-023): **Word-boundary matching for detect_seniority()'s non-numeric signals.** Bare substring containment (`signal in text`) replaced with `\bword\b` regex per signal in `config/roles.yaml`'s `seniority_signals` (word lists themselves unchanged). Fixes real false positives verified against all 422 local DB jobs: "lead" matched inside leader/leading/leadership/leaders (66 false-positive hits vs. 19 true positives — the dominant real risk); "mid" matched inside "middle" (1 hit). The hypothesized "mid"→"middleware" risk was checked and found to NOT occur in real data — reported plainly rather than assumed. `"sr."` uses `\bsr\.?\b`, fixing a pre-existing false negative (bare "Sr" without a period) as an unverified-by-data side benefit. Real before/after diff across all 422 jobs: 25 (5.9%) change classification, including "DevOps Engineer" (job 347) flipping from wrongly-discarded-as-senior to correctly mid/unknown. Known accepted limitation: verb/noun ambiguity ("you will lead the team") is NOT fixed by word boundaries — deferred to Phase 3. Known accepted regression: 4 jobs (Aqua Security postings with concatenated titles, e.g. "IsraelEngineeringSenior...") lose a previously-accidental correct match — tracked as ILS-024 (investigation only). See Section 1.5 for full detail. 10 new tests (308→318).
> v6.31 changes (2026-07-16, feature/seniority-detection-v2, ILS-022): **Seniority detection widened + regex years-of-experience.** `detect_seniority()` (`agents/enrichment_agent.py`) scan window widened from `description[:300]` to `description[:2000]` (the actual scrape-time hard ceiling), justified against real local DB data showing experience-requirement phrases as late as offset ~1960 in capped descriptions. Hardcoded year-strings ("5+ years", "7+ years", "2-5 years", "3-5 years") replaced by a regex requiring proximity to "experience"/"exp", bucketed by the lower bound of a range with a >20-year implausibility cap (excludes real company-tenure boilerplate false positives, e.g. "Backed by nearly 30 years of experience..."). `config/roles.yaml`'s previously-dead `seniority_signals` block is now the single source of truth for word-based signals (numeric year-strings removed from it, superseded by the regex) — `enrichment_agent.py` no longer hardcodes a separate copy. See Section 1.5 for full detail including accepted known limitations (word-form numbers, "years" without "experience" nearby). Test count 297→308 (11 new tests). No changes to the `description[:500]` truncation inside `score_jobs()` — separate, token-cost-sensitive, out of scope.
> v6.30 changes (2026-07-16, feat/linkedin-precision-phase1): **LinkedIn precision targeting, config-only, unverified.** `config/linkedin_urls.yaml` search URLs extended with two filters on top of the existing Israel-location encoding (see Section 5.4 header comment for the full per-URL breakdown):
> (1) `f_E` — LinkedIn's numeric experience-level filter, applied per-role against each role's `seniority` in `config/roles.yaml`. Roles with `seniority: [junior, mid]` (devops_engineer, junior_platform_engineer, sre) and `seniority: [any]` (cloud_support, it_operations, release_engineer, technical_support) use `f_E=2,3,4` (Entry/Associate/Mid-Senior) to trim Internship/Director/Executive. `jira_admin` (`seniority: [senior]`) uses `f_E=3,4,5` (Associate/Mid-Senior/Director) instead, since Senior is a wanted match there, not an exclusion. CAVEAT: LinkedIn's own "Mid-Senior level" bucket lumps real mid- and senior-level postings together — employers self-select and often mis-tag it — so `f_E` alone does not fully solve "Senior title slipping through"; it only reliably trims the unambiguous Internship/Director/Executive ends.
> (2) NOT keywords (`NOT Senior NOT Principal NOT Staff`) — added only to the three `[junior, mid]` roles, where a Senior/Principal/Staff/Lead title is a definite non-match. Not applied to `[any]` roles (any level is an acceptable match there) or to `jira_admin` (Senior is wanted). UNVERIFIED: whether LinkedIn's NOT operator matches title-only or full description text is not publicly documented; if full-text, a posting that merely mentions "Senior" in passing (e.g. "reports to the Senior Engineering Manager") could be wrongly excluded. Kept to 3 unambiguous terms to limit blast radius. Also removed `jira_admin` from its old flat position and re-inserted it grouped with the `[senior]`-specific comment.
> No code changes — `agents/`, `storage/`, `main.py` do not reference `f_E` or the NOT keywords; this is pure LinkedIn search-URL config. **Before relying on result counts/quality**, run `python main.py verify-linkedin` and eyeball a few of the URLs in an incognito browser to confirm the NOT-operator scope assumption above. Tracked as ILS-021 in `docs/TICKETS.md`.
> v6.29 changes (2026-07-16 Cowork session): **Docs correction** — Section 5.4 / file tree / Section 5.2 corrected: AllJobs and Drushim are NOT live (contradicting the prior handoff brief and this spec's own wording) — they've been disabled in `job_boards_agent.run()` since commit `ce96088` (2026-06-17) because their selectors are unverified TODOs; left deferred by owner decision, not re-implemented this session. **Bug fixes:** (1) `orchestrator.py` per-source count loop referenced retired `"comeet"` instead of `"greenhouse"`/`"lever"` — Greenhouse/Lever counts were silently never populated; fixed to `("alljobs", "drushim", "greenhouse", "lever")`. (2) `notifications/telegram.py` digest dropped any 0-count source line (`if count > 0`) — now shows every source the run attempted, including zeros, so a quiet Greenhouse/Lever run is distinguishable from one that never ran. (3) `test_rank_score_decays_with_age` hardcoded absolute June 2026 dates that drifted past the `recency_floor` decay window as of July — both "fresh" and "old" jobs floored to the same 0.5 score, silently defeating the test; rewritten to use `datetime.now(timezone.utc) - timedelta(...)`. **Section 6.3 fixes implemented in full** (nav-phrase two-list filtering `_is_nav_text()`/`_NAV_EXACT`/`_NAV_PREFIXES` replacing flat `_NAV_PHRASES`; `_anchor_title()` explicit decision tree with `> 3` char threshold; `migrate-linkedin-urls` CLI command in `main.py`/`storage/db.py`) — see Section 5.2, 5.4, and CLI command list. Test count 280→297 (17 new regression tests: 1 orchestrator, 1 telegram, 7 careers_agent, 6 db, 2 cli). **Known spec drift not fully audited this session:** per-file test counts elsewhere in this document (e.g. Section 12, Appendix A) were already stale before this session in some cases (e.g. test_orchestrator.py documented as 8 tests, actual pre-session count was already higher) — only counts directly touched by this session's changes were corrected; a full per-file audit is still owed.
> v6.28 changes: test_careers_agent.py count corrected to 12 (was 9 — actual file has 11 pre-existing + 1 dry-run regression = 12).
> v6.27 changes: Mock leak fixes (test_cli.py — AsyncMock for send_test_ping, analyser_agent.run). Dry-run guard added (careers_agent + orchestrator skip increment_company_failures when dry_run=True). 1 regression test. Test count 279→280.
> v6.26 changes: Test count 214→279 (255→279, 24 new regression tests for P0/P1 fixes). P2 triple-run documented — Persistent=true catch-up behaviour, no code change, tracked in TICKETS.md.
> v6.25 changes: P0 — LinkedIn URL normalisation (_normalize_linkedin_url strips query params before dedup/DB write). P0 — Seniority filter root cause fixed (classify_role() added; role_category was always empty so filter was never applied). P0 — Careers page title extraction fixed (_anchor_title(), _NAV_PHRASES blocklist, _MAX_TITLE_LEN=120). P1 — Datetime timezone crash guarded. P1 — Work mode mapping fixed (LINKEDIN_WORK_MODE_MAP reads workplaceType from actor response). Test count 255→279 (24 new regression tests) → 280 (+1 dry-run guard).
> v6.24 changes: Section 0.4 — spec update rule strengthened: docs/SPEC.md updated in same commit as code, never diverge. Specific update checklist added.
> v6.23 changes: Section 12 — 9 new test_telegram.py stubs added (tailor completion + HTML escaping). 2 new test_cli.py stubs added (--open flag). Changelog starting count corrected 204→206.
> v6.22 changes: QA-gate regression + coverage tests. HTML injection fixes in send_tailor_complete (title/company/filename/url/output_path escaped). Falsy-zero score fix. FileNotFoundError guard on xdg-open. 8 new tests (test_telegram.py + test_cli.py). Test count 206→214.
> v6.21 changes: Section 5.6 — Telegram completion notification added (format with job title, filename, regenerate command, open command). --open flag added (xdg-open in LibreOffice). Section 7 CLI updated with --open examples.
> v6.20 changes: test_cli.py 10→12 tests in file tree + structure block. Overall count 202→204 (as of v6.17). Spec header simplified to (12 tests) — tailor tests confirmed in CI. --base flag example added to Section 7 CLI. Appendix A Phase 25 updated to 204+.
> v6.19 changes: Section 5.6 docx-js→python-docx (no Node dependency). Section 0.3 cross-reference fixed (Section 15→Appendix A). Appendix A Phase 23/25 stale counts updated.
> v6.18 changes: Section 2.3 analyser_agent.py added to agents/ file tree. Section 12 test_cli.py header updated (5→7 specced, 5→3 undocumented; 10 in CI unchanged — tailor tests are spec-first).
> v6.17 changes: Job Fit Analyser + CV Tailor added as v1.0 feature (agents/analyser_agent.py). profile.yaml, cv_templates/, analyses/ added to .gitignore. Template recommendation flow specced. Styling constants extracted from actual .docx files.
> v6.16 changes: Section 2.3 fixtures tree — sample_alljobs.html and sample_drushim.html added (both exist on disk, already marked ✓ in Section 12).
> v6.15 changes: test_geo.py spec header 12→13 (13 stubs listed below it).
> v6.14 changes: Section 12 spec headers aligned with function counts — test_enrichment.py 16→18, test_linkedin_agent.py 8→9, test_cli.py annotated (5 specced, 10 in CI).
> v6.13 changes: README.md removed from Section 2.3 tree (not on disk). test_cli.py count 5→10 in Section 12 structure + spec header. Section 2.3 fixture lines annotated # ⚠ deferred. Section 18 Dockerfile python:3.11-slim→3.12-slim.
> v6.12 changes: Section 12 pending items closed — test_startup.py written (4 tests, commit 302ab1f), sample_comeet.html deleted (commit e41bd61), 3 missing fixtures reclassified as deferred. Section 2.3 file tree corrections (test counts, pyproject.toml). Section 3.1 Python 3.12. Section 12 structure + spec header updated.
> v6.11 changes: Section 12 header updated to 202 tests / v6.11. sample_comeet.html deleted (Comeet removed). Missing fixtures created only where referenced by existing tests.
> v6.9 changes: Section 2.3 file tree — docs/SPEC.md entry added.
> v6.8 changes: Section 11 systemd service + Section 3.4 MCP config + Section 17 ExecStartPost — igalhub (GitHub username) → igalv (Linux system user) in all filesystem paths and User= directives. GitHub remote URLs unchanged.
> v6.7 changes: Section 14 rule 21 — stale ⚠ Code fix note removed (_estimate_cost() haiku→claude fix already done in commit 3123f58).
> v6.6 changes: prompt caching rule updated to reference SCORING_SYSTEM_PROMPT in enrichment_agent.py — matches docs/SPEC.md wording exactly.
> v6.5 changes: Haiku→Sonnet in diagram, DB schema JSON key ("haiku"→"claude"), cost estimate impl rule, token cost note. Code change required: orchestrator.py _estimate_cost() must return {"apify": ..., "claude": ..., "total": ...} — "claude" key is model-agnostic and survives future haiku/sonnet swaps.
> v6.4 changes: Test count header updated to v6.3 reference. systemd edit instruction corrected — igalv is hardcoded, no replacement needed unless deploying on different machine.
> v6.3 changes: Section 0.5 stale v5.4 reference removed. job_boards_agent.py comment corrected. Quick Start step numbering fixed (6a→6, renumbered to 11 steps).
> v6.2 changes: Diagram AllJobs/Drushim v1.1 labels removed. .env MAX_LINKEDIN_RESULTS_PER_QUERY fixed to 50. Cost model corrected to 50-result basis ($4.80/mo Apify). Quick Start stale note removed. systemd Description fixed to three-times-weekly + ExecStartPost backup added. test_startup.py marked pending. Fixtures list synced with reality. scoring_max_tokens key name corrected. Footer cleaned up.
> v6.1 changes: Section 0 replaced with Change Process. AllJobs/Drushim reinstated in v1 scope. max_tokens fixed to 1024 (authoritative from settings.yaml). LinkedIn maxResults aligned to 50 everywhere. Apify Actor schema fixed (searchUrls→urls). Test counts dropped, filename corrected. Section 0.3 labelled as completed. Section 15 archived. GitHub repo URL added throughout. New test files: test_telegram.py, test_startup.py, test_linkedin_agent.py (fully specced). Coverage targets added. Runner commands added.
> Changes from v5.8: Schedule Sun/Tue/Thu. LinkedIn 50 results. Sonnet 4.6 for scoring. Multinational exclude list added. Seniority filter kept hard. AllJobs/Drushim deferred to v1.1. Late-run Telegram alert added.
> Changes from v5.7: LinkedIn results cap reverted to 25 per query (top 25 by LinkedIn relevance ranking). Cost back to ~$1.60/month.
> Changes from v5.6: LinkedIn promoted to primary source. Source priority reordered (LinkedIn first). LinkedIn results cap raised from 25 to 100 per query. Deduplication priority updated. Cost recalculated.
> Changes from v5.5: Comeet replaced by Greenhouse (free JSON API, no auth, covers more Israeli Hi-Tech companies). Lever added as secondary ATS source. Comeet removed from all sections.
> Changes from v5.4: Apify Actor corrected to curious_coder/linkedin-jobs-scraper. URL-based input strategy replaces geoid filter (known bug). LinkedIn search URLs specified per role. Cost updated to $1.60/month.
> Changes from v5.3: Auto-approval mode added (.claude/settings.json allowlist). Cost-incurring commands kept on deny list. Phase 1 pre-flight creates settings.json automatically.
> Changes from v5.2: GitHub credential reuse specified (DevOps-Study-Hub). gh CLI repo creation added. Pre-flight simplified — no manual git init needed. Claude Code native gh workflow documented.
> Changes from v5.1: Multi-role team added (PM / Programmer / Tester). Git branching workflow added. GitHub push workflow added. Pre-flight git setup section added.
> Changes from v5.0: Final proofread — stale 'daily' references fixed, 'Daily Digest' renamed to 'Run Digest', Playwright comment clarified, build order numbering verified sequential.
> Changes from v4.1: Discovery Agent removed from v1 (simplified). Working style instructions added. TDD pytest directive added. SQLite MCP added. Backup command added. Containerization spec added for v2. Additional v2/v3 agents documented.

---

# 🎯 MASTER PROMPT FOR CLAUDE CODE

**IL Job Scraper** is a fully autonomous, multi-agent job intelligence system that scrapes Israeli Hi-Tech companies, LinkedIn, and Israeli job boards on a three-times-weekly schedule for open positions matching a defined set of target roles. The system is fully built and deployed. This document is the living specification.

---

## 0. CHANGE PROCESS

The project is fully built and deployed. This section defines how to handle ongoing work: bug fixes, enhancements, and new features.

### 0.1 For any change to the codebase

```
1. Create a feature branch:  git checkout -b feature/<short-name>
                              or fix/<short-name> for bug fixes
2. Make changes + write/update tests
3. Run: pytest tests/ -v --tb=short  (all must pass)
4. Commit:  git add -p && git commit -m "<type>(<scope>): <summary>"
5. Merge:   git checkout main && git merge --no-ff feature/<short-name>
6. Push:    git push origin main
7. Update this brief if the change affects architecture, config, or behaviour
```

### 0.2 Commit message format

```
<type>(<scope>): <summary under 72 chars>

<2-3 sentences: what changed and why>
```

Types: `feat` `fix` `test` `chore` `refactor` `docs`

### 0.3 GitHub repository

Remote: `git@github.com:igalhub/il-job-scraper.git`
Branch: `main` (single long-lived branch + short-lived feature/fix branches)

**Initial setup is complete.** The repo exists, systemd is deployed, and all 25 build phases are done. The original pre-flight setup steps are archived in Appendix A: Build History.

### 0.4 Updating this spec

After any change that affects architecture, file structure, CLI, agent behaviour, test counts, or config — update `docs/SPEC.md` in the same commit. The spec is the source of truth. Never let code and spec diverge.

Specifically, always update:
- **Test counts** — file tree (Section 2.3), structure block (Section 12), overall header (Section 12), per-file spec headers (Section 12)
- **File structure** — Section 2.3 when files are added or removed
- **Agent behaviour** — Section 5.x when logic changes
- **CLI commands** — Section 7 when flags or commands are added
- **Test stubs** — Section 12 when new tests are written
- **Changelog** — one-line entry at the top of the version list

Commit message format for spec-only updates: `docs(spec): <what changed>`

### 0.5 Auto-approval settings

`.claude/settings.json` controls what Claude Code runs autonomously. Summary:
- **Auto-approved:** git, uv, pytest, playwright install, dry runs, verify-*, telegram --test, dashboard, stats, backup, cleanup, npx
- **Pause for confirmation:** `python main.py run` (costs money), `sudo systemctl` commands
- **Hard-denied:** `rm -rf *`, global pip/npm installs, `curl|bash` pipes

**`.env` must never be committed.** Verify with `git status` before every `git add`.
---

## 1. PRODUCT REQUIREMENTS DOCUMENT (PRD)

### 1.1 Problem Statement
A job seeker targeting the Israeli Hi-Tech market must manually check dozens of company career pages, LinkedIn, and local job boards multiple times a week. This takes 2–3 hours/day and misses opportunities posted between checks. This system replaces that entirely with a fully automated three-times-weekly pipeline.

### 1.2 Goals
- Scrape **50+ Israeli Hi-Tech companies** career pages as a supplementary source
- Scrape **LinkedIn** as the primary source — broad Israel-wide queries, 50 results per role (top 50 by LinkedIn relevance ranking), no company filter
- Scrape **Greenhouse** and **Lever** for target roles
- Filter by geolocation: **Israel only** — tag each job as `In Office`, `Hybrid`, or `Remote`
- Prioritise **central Israel** locations in dashboard ranking
- Deduplicate across all sources, score by relevance, and store results
- Track application status per job (New → Applied → Interviewing → Offer / Rejected)
- Surface new postings via a **Rich terminal dashboard**
- Send **Telegram notifications** — instant alert for score ≥ 0.7, digest at end of each run
- Run **three times a week: Sunday, Tuesday and Thursday at 08:00**

### 1.3 Non-Goals (v1 — explicitly out of scope; see Section 18 for v2/v3 roadmap)
- Company auto-discovery (v2) — add companies manually via `python main.py add-company`
- Outreach agent or LinkedIn contact scraping (v2)
- CV / resume parsing or matching (v2)
- Telegram inline buttons (v2)
- Containerization (v2)
- Web UI (v3)
- WhatsApp notifications (never — Telegram is sufficient)
- Hebrew job postings (excluded by design)
- Indeed Israel (excluded — too much LinkedIn overlap)
- Automatic job application submission (never)

### 1.4 Target Roles & Seniority Rules

```yaml
roles:
  devops_engineer:
    display_name: DevOps Engineer
    seniority: [junior, mid]
    keywords:
      - DevOps Engineer
      - DevOps Developer
      - CI/CD Engineer
      - Build and Release Engineer
      - Infrastructure Engineer
      - DevOps Specialist

  junior_platform_engineer:
    display_name: Junior Platform Engineer
    seniority: [junior, mid]
    keywords:
      - Platform Engineer
      - Junior Platform Engineer
      - Infrastructure Platform Engineer
      - Cloud Platform Engineer
      - Developer Platform Engineer

  sre:
    display_name: Site Reliability Engineer
    seniority: [junior, mid]
    keywords:
      - Site Reliability Engineer
      - SRE
      - Junior SRE
      - Reliability Engineer
      - Production Engineer

  cloud_support:
    display_name: Cloud Support Engineer
    seniority: [any]
    keywords:
      - Cloud Support Engineer
      - Cloud Operations Engineer
      - Cloud Infrastructure Engineer
      - Cloud Engineer
      - AWS Support Engineer
      - Azure Support Engineer
      - GCP Support Engineer
      - Cloud Specialist

  it_operations:
    display_name: IT Operations / Infrastructure Engineer
    seniority: [any]
    keywords:
      - IT Operations Engineer
      - Infrastructure Engineer
      - IT Infrastructure Engineer
      - Systems Administrator
      - SysAdmin
      - NOC Engineer
      - IT Engineer
      - Operations Engineer
      - Linux Administrator
      - Linux Engineer

  release_engineer:
    display_name: Release Engineer
    seniority: [any]
    keywords:
      - Release Engineer
      - Release Manager
      - Build Engineer
      - Build and Release
      - Release and Deployment Engineer
      - Deployment Engineer
      - Software Release Engineer

  jira_admin:
    display_name: Jira Administrator
    seniority: [senior]
    keywords:
      - Jira Administrator
      - Jira Admin
      - Jira Developer
      - Atlassian Administrator
      - Atlassian Developer
      - Confluence Administrator
      - Atlassian Platform Engineer
      - Jira Service Management Administrator
      - JSM Administrator

  technical_support:
    display_name: Technical Customer Support
    seniority: [any]
    keywords:
      - Technical Support Engineer
      - Technical Customer Support
      - Customer Support Engineer
      - L2 Support Engineer
      - Tier 2 Support
      - Technical Support Specialist
      - Application Support Engineer
      - IT Support Engineer
      - Customer Success Engineer
      - Support Engineer
```

### 1.5 Seniority Detection Logic
The enrichment agent detects seniority from job titles and descriptions. Word-based
signals are read from `config/roles.yaml`'s `seniority_signals` block (the single
source of truth — `enrichment_agent.py` no longer hardcodes a separate copy, fixed
in ILS-022); numeric years-of-experience phrasing is matched separately by regex:

```
junior signals  → "junior", "associate", "entry level", "graduate", or years regex < 2
mid signals     → "mid", "intermediate", or years regex 2–4 (no qualifier also treated as mid)
senior signals  → "senior", "sr.", "lead", "principal", "staff", or years regex ≥ 5
```

**Years-of-experience regex (ILS-022):** matches phrasing like `"5+ years"`,
`"minimum 5 years"`, `"at least 5 years"`, `"3-5 years of experience"`,
`"5 year's hands-on experience"` — requires proximity to "experience"/"exp" to avoid
matching unrelated year mentions. Bucketed by the **lower bound** of a range (the
actual minimum-years bar), matching the intent of the old exact-string list (e.g.
`"3-5 years"` → mid, not senior). Values over 20 are discarded as implausible
company-tenure boilerplate rather than a candidate requirement — found in real
production data (e.g. `"Backed by nearly 30 years of experience, Radware..."`).
Scans `title + description[:2000]` (the full scrape-time hard ceiling from
`agents/linkedin_agent.py`, not the old 300-char window — real postings routinely
put experience requirements past 1500 chars, confirmed against the local DB).

**Known accepted limitations (not fixed — out of scope for ILS-022):**
- Word-form numbers ("five years") are not detected, only digits.
- "Years" mentions without "experience"/"exp" nearby (e.g. "5 years leading
  platform teams") are not detected.

**Word-boundary matching for non-numeric signals (ILS-023):** the senior/mid/junior
word signals above are matched with `\bword\b` regex, not bare substring
containment — fixes real false positives found in production data ("lead"
matching inside "leader"/"leading"/"leadership"/"leaders": 66 false-positive
hits vs. only 19 true positives in the local DB; "mid" matching inside
"middle": 1 real hit). `"sr."` uses `\bsr\.?\b` (optional trailing period),
which also fixes a pre-existing false negative (bare "Sr" without a period
previously didn't match at all) as a side benefit — not verified against any
real DB job, since none currently has that exact title form; a correctness
improvement for future data, not a measured real-world fix. Net real-world
impact measured against all 422 local DB jobs: 25 jobs (5.9%) change
classification, including `"DevOps Engineer"` (job 347) flipping from
wrongly-discarded-as-senior to correctly mid/unknown.

**Known accepted limitation (not fixed — deferred to Phase 3, ILS-023):**
word boundaries only stop a signal from matching *inside* another word
(leadership/leading/middleware); they do not disambiguate a standalone word
used as an ordinary verb from its use as a job-title word. `"you will lead
the team"` still matches `\blead\b` and is still misclassified senior, same
as before this fix — this is a semantic disambiguation problem, not a
string-matching one, and belongs to the future Claude-based JD seniority
assessment ticket (Phase 3, not yet started), not to ILS-023.

**Known regression, accepted (ILS-023, tracked for follow-up in ILS-024):**
4 of the 25 reclassified jobs (IDs 119, 127, 128, 282 — Aqua Security
postings) are a genuine regression, not a neutral side effect. Their titles
are scraped with no whitespace between location/department/title (e.g.
`"Ramat-Gan, IsraelEngineeringSenior Software Engineer"`). The old substring
match accidentally-but-correctly caught "Senior" inside that concatenated
blob; word-boundary matching does not, since there is no boundary between
"Engineering" and "Senior". These 4 jobs flip from correctly-senior to
"unknown" → treated as "mid" by `seniority_passes()`'s fallback, meaning
they now pass the hard filter for junior/mid-target roles instead of being
correctly discarded. Small (4/422) and net-positive against the 21 real
fixes, but a real trade-off, not a footnote. The underlying title-scraping
concatenation bug is tracked separately as ILS-024 (investigation only, not
yet fixed).

Filtering rules per role category:
- `jira_admin` → keep Senior only; discard Junior and Mid
- `devops_engineer`, `sre`, `junior_platform_engineer`, `release_engineer` → keep Junior and Mid; discard Senior
- `cloud_support`, `it_operations`, `technical_support` → keep all seniority levels

### 1.6 Target Companies — Seed List (add new companies via `python main.py add-company`)
```
monday.com, Wix, Fiverr, Check Point, CyberArk, Amdocs, Imperva,
SentinelOne, Cloudinary, WalkMe, SimilarWeb, Payoneer, eToro,
Varonis, Rapid7, Armis, Snyk, JFrog, Cato Networks, Aqua Security,
Radware, NICE Systems, Akamai Israel, LivePerson, ironSource,
AppsFlyer, Outbrain, Taboola, Redis Labs, Datorama, BigPanda,
Transmit Security, Lightricks, Innovid, Sisense, Wiz, Kaltura,
Perion, Allot, Cellebrite, AudioCodes, Synamedia
```

Companies using Workday/Greenhouse/Lever ATS that resist direct scraping — tag in companies.yaml as `scraper: linkedin_only`:
```
Check Point, CyberArk, Amdocs, NICE Systems, Akamai Israel
```

**`config/companies.yaml` is the sole source of truth for this** (ILS-028, 2026-07-22): a
separate `scraper`/`consecutive_failures` pair also exists on the `companies` DB table,
auto-updated by `increment_company_failures()`/`reset_company_failures()` on scrape
success/failure — but `get_active_companies()` (`config/loader.py:27-28`) and `python main.py
list-companies` both read this YAML file directly and never consult the DB columns. A company's
*actual* eligibility for careers-page scraping is always whatever this YAML file says, not
whatever the DB row currently shows — `python main.py set-scraper` only writes the DB side and
does not change real scraping behavior. See ILS-030 (docs/TICKETS.md) for the open question of
whether to wire the DB state into eligibility or retire it to a pure reporting signal.

### 1.7 Job Sources — v1 Scope

| Source | Scraper strategy | Fallback |
|---|---|---|
| Company careers pages | Playwright (primary) → httpx+BS4 | Firecrawl MCP (optional) → skip |
| LinkedIn | Apify Actor (8 role queries, Israel-wide) | Retry once → skip query |
| Greenhouse | httpx + JSON parse (no HTML parsing needed) | Skip + log |
| Lever | httpx + JSON parse | Skip + log |

**Comeet removed:** Comeet subdomain URLs are not publicly accessible. Replaced by Greenhouse and Lever.

**LinkedIn query strategy:** Query by role keyword across all of Israel (8 queries total — one per role category), then filter results by company name against the company list. This replaces per-company querying (which would be 400 queries/day) and reduces Apify cost by ~98%.

### 1.8 Success Metrics
- < 5% missed postings vs manual check (weekly spot-check)
- LinkedIn results constitute the majority of total jobs found per run
- < 5 min full pipeline runtime for 50 companies across all sources
- Zero duplicate jobs shown across sources and runs
- 100% of jobs tagged with `work_mode` and `city`
- Telegram alert delivered within 2 min of a ≥ 0.7 score job being found
- Zero unhandled pipeline crashes — all failures caught and notified via Telegram
- Stale jobs (not seen in 3+ consecutive runs) auto-expired within one week

---

## 2. SYSTEM ARCHITECTURE

### 2.1 High-Level Design

```
┌──────────────────────────────────────────────────────────────┐
│                      ORCHESTRATOR AGENT                       │
│                  (asyncio — coordinates all)                  │
│        Reads config → dispatches agents → aggregates          │
└───────┬──────────────┬────────────────┬──────────────────────┘
        │              │                │
┌───────▼──────┐ ┌─────▼──────┐ ┌──────▼──────────┐
│ CAREERS      │ │ LINKEDIN   │ │ ATS AGENT       │

│ AGENT        │ │ AGENT      │ │ (Sub-Agent 3)   │
│ (Sub-Agent 1)│ │(Sub-Agent 2│ │                 │
│ Playwright   │ │ Apify MCP  │ │ Greenhouse      │
│ → httpx+BS4  │ │ 8 queries  │ │ Lever           │
│ → Firecrawl* │ │ Israel-wide│ │                 │
│ → skip       │ │            │ │                 │
│              │ │            │ │                 │
└───────┬──────┘ └─────┬──────┘ └──────┬──────────┘
        │              │               │
        └──────────────┼───────────────┘
                       │
              ┌────────▼────────┐
              │ ENRICHMENT      │
              │ AGENT           │
              │ (Sub-Agent 4)   │
              │                 │
              │ Deduplicate     │
              │ Geo-resolve     │
              │ Seniority filter│
              │ Sonnet 4.6 score│
              └────────┬────────┘
                       │
              ┌────────▼────────┐
              │ STORAGE LAYER   │
              │ SQLite DB       │
              │ CSV exports     │
              └────────┬────────┘
                       │
           ┌───────────┼───────────┐
    ┌───────▼──────┐       ┌───────▼──────┐
    │ TERMINAL     │       │ TELEGRAM     │
    │ DASHBOARD    │       │ NOTIFIER     │
    │ (Rich)       │       │ Bot API      │
    └──────────────┘       └──────────────┘

  * Firecrawl = optional fallback, not called every run
```

### 2.2 Scraping Fallback Chains

```
CAREERS PAGES
  1. Playwright (local)   → primary: headless Chromium, handles JS/SPA
  2. httpx + BS4          → fast fallback for simple static pages
  3. Firecrawl MCP        → optional nuclear option; only if both above fail
  4. skip + log           → job likely appears on LinkedIn/boards anyway

LINKEDIN JOBS
  1. Apify Actor          → 8 queries (one per role category) across Israel
                            filter results client-side by company name
  2. retry once (30s)     → handles transient throttling
  3. skip query           → accept partial coverage for this run

GREENHOUSE / LEVER
  1. httpx + BS4          → low protection, rarely needs fallback
  2. skip + log
```

### 2.3 File Structure
```
il-job-scraper/
├── main.py                        # Entry point + CLI (Typer)
├── config/
│   ├── companies.yaml             # Company list (seed + manually added)
│   ├── roles.yaml                 # Role categories, keywords, seniority rules
│   ├── linkedin_urls.yaml             # Verified LinkedIn search URLs per role (URL-based, not geoid)
│   ├── profile.yaml                   # Your background profile (gitignored — local only)
│   ├── profile.yaml.example           # Committed placeholder — fill in and rename
│   ├── cv_templates/                  # gitignored — local only
│   │   ├── README.md                  # Committed: naming convention + setup instructions
│   │   ├── devops.docx                # Your DevOps CV template (local, not committed)
│   │   ├── nvidia.docx                # Your NVIDIA DevOps CV template (local, not committed)
│   │   └── infosystems.docx           # Your InfoSystems CV template (local, not committed)
│   ├── settings.yaml              # Schedule, Telegram, geo, limits
│   └── validation.py              # Shared placeholder-value detection (env vars / API keys)
├── agents/
│   ├── orchestrator.py            # Coordinates all agents via asyncio
│   ├── careers_agent.py           # Sub-Agent 1: careers pages
│   ├── linkedin_agent.py          # Sub-Agent 2: LinkedIn via Apify
│   ├── job_boards_agent.py        # Sub-Agent 3: Greenhouse + Lever
│   ├── enrichment_agent.py        # Sub-Agent 4: dedup, geo, seniority, score
│   └── analyser_agent.py             # On-demand: job fit analysis + CV tailor
├── mcp/
│   ├── apify_client.py            # Apify MCP wrapper
│   └── firecrawl.py               # Firecrawl MCP wrapper
├── scrapers/
│   ├── playwright_scraper.py      # Shared Playwright helper (careers pages + fallback)
│   ├── greenhouse.py              # Greenhouse JSON API scraper (no HTML parsing)
│   ├── lever.py                   # Lever JSON API scraper (no HTML parsing)
│   ├── ats_probe.py               # Read-only Greenhouse/Lever/Ashby board discovery (ILS-050)
│   └── utils.py                   # parse_relative_date(), shared scraping utilities
├── storage/
│   ├── db.py                      # SQLite schema, migrations, CRUD
│   └── exporter.py                # CSV export + diff generation
├── notifications/
│   └── telegram.py                # Telegram Bot API
├── ui/
│   └── dashboard.py               # Rich terminal dashboard
├── tests/
│   ├── unit/
│   │   ├── test_seniority_filter.py
│   │   ├── test_geo.py
│   │   ├── test_enrichment.py
│   │   ├── test_db.py
│   │   ├── test_telegram.py
│   │   ├── test_startup.py            # 4 tests — env vars, DB write, Playwright
│   │   └── test_cli.py                # 14 tests
│   ├── integration/
│   │   ├── test_careers_agent.py
│   │   ├── test_linkedin_agent.py
│   │   ├── test_job_boards_scrapers.py
│   │   └── test_orchestrator.py       #  8 tests
│   └── fixtures/
│       ├── sample_greenhouse_response.json
│       ├── sample_lever_response.json
│       ├── sample_linkedin_results.json   # ⚠ deferred
│       ├── sample_careers_page.html   # ⚠ deferred
│       └── sample_companies.yaml   # ⚠ deferred
├── systemd/
│   ├── il-job-scraper.service
│   └── il-job-scraper.timer
├── docs/
│   └── SPEC.md                        # Living specification (this document)
├── pyproject.toml
├── .env.example
```

---

## 3. TECHNOLOGY STACK

### 3.1 Core
- **Python 3.12**
- **uv** — package manager
- **asyncio** — concurrent agent execution

### 3.2 MCP Servers

| MCP | Purpose | Install | Required? |
|---|---|---|---|
| Apify MCP | LinkedIn Jobs Actor (`curious_coder/linkedin-jobs-scraper`) | `npx @apify/actors-mcp-server` | Yes |
| Firecrawl MCP | Optional fallback for blocked careers pages | `npx firecrawl-mcp` | Optional |
| SQLite MCP | Query the IL Job Scraper DB in natural language from Claude chat | `npx @modelcontextprotocol/server-sqlite` | Optional |

**SQLite MCP usage:** Once installed, point it at `~/il-job-scraper/data/il-job-scraper.db`. You can then ask Claude questions directly in chat:
- "Which companies posted the most DevOps roles this month?"
- "Show me all Hybrid jobs in Tel Aviv scored above 0.8"
- "How many jobs did I apply to vs reject in the last 30 days?"
No SQL knowledge required — Claude translates natural language to queries.

### 3.3 Python Dependencies
```
# Scraping & HTTP
httpx>=0.27              # Async HTTP for Greenhouse, Lever, Telegram
playwright>=1.44         # Headless Chromium — primary careers page scraper
beautifulsoup4>=4.12     # HTML parsing
lxml>=5.2                # Fast parser
thefuzz>=0.22            # Fuzzy deduplication + company exclude matching
fake-useragent>=1.5      # Rotate User-Agent headers (careers pages)

# AI
anthropic>=0.28          # Claude API — enrichment scoring + CV tailor

# Document generation
python-docx>=1.1         # CV Tailor .docx output (analyser_agent.py)

# Data & Storage
sqlite-utils>=3.36
pydantic>=2.7
pandas>=2.2
python-dotenv>=1.0
pyyaml>=6.0

# Scheduling
apscheduler>=3.10

# UI & CLI
rich>=13.7
typer>=0.12

# Testing
pytest>=8.2
pytest-asyncio>=0.23
pytest-mock>=3.14
respx>=0.21
```

### 3.4 MCP Configuration (`~/.config/claude/claude_desktop_config.json`)
```json
{
  "mcpServers": {
    "apify": {
      "command": "npx",
      "args": ["-y", "@apify/actors-mcp-server"],
      "env": { "APIFY_TOKEN": "${APIFY_TOKEN}" }
    },
    "firecrawl": {
      "command": "npx",
      "args": ["firecrawl-mcp"],
      "env": { "FIRECRAWL_API_KEY": "${FIRECRAWL_API_KEY}" }
    },
    "sqlite": {
      "command": "npx",
      "args": [
        "@modelcontextprotocol/server-sqlite",
        "/home/igalv/claudecode/projects/il-job-scraper/data/il-job-scraper.db"
      ]
    }
  }
}
```
Note: Firecrawl and SQLite are optional. System runs fully without them.

### 3.5 Playwright Setup
After `uv sync`, run once:
```bash
playwright install chromium
playwright install-deps chromium
```
Playwright runs locally — no API key, no cost. Used only as fallback when Firecrawl or direct httpx fails.

---

## 4. DATABASE SCHEMA

```sql
CREATE TABLE companies (
    id                  INTEGER PRIMARY KEY,
    name                TEXT NOT NULL,
    careers_url         TEXT,
    linkedin_slug       TEXT,
    industry            TEXT,
    size_range          TEXT,
    scraper             TEXT DEFAULT 'full',  -- 'full' | 'linkedin_only'
    consecutive_failures INTEGER DEFAULT 0,   -- auto-flip to linkedin_only at 3
    auto_discovered     BOOLEAN DEFAULT 0,
    active              BOOLEAN DEFAULT 1,
    created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE jobs (
    id               INTEGER PRIMARY KEY,
    company_id       INTEGER REFERENCES companies(id),
    title            TEXT NOT NULL,
    normalized_title TEXT,
    role_category    TEXT,
    seniority        TEXT,
    location_raw     TEXT,
    city             TEXT,
    region           TEXT,   -- central | north | south | other
    country          TEXT DEFAULT 'Israel',
    work_mode        TEXT,   -- In Office | Hybrid | Remote | Unknown
    geo_confirmed    BOOLEAN DEFAULT 0,
    job_url          TEXT UNIQUE,
    source           TEXT,
    posted_date      TEXT,
    scraped_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_seen_run_id INTEGER,                  -- for expiry tracking
    is_new           BOOLEAN DEFAULT 1,
    active           BOOLEAN DEFAULT 1,        -- set 0 after 3 missed runs
    relevance_score  REAL,
    rank_score       REAL,                     -- composite: relevance × recency × region
    status           TEXT DEFAULT 'new',
    status_updated   TIMESTAMP,
    raw_description  TEXT
);

CREATE TABLE runs (
    id               INTEGER PRIMARY KEY,
    started_at       TIMESTAMP,
    completed_at     TIMESTAMP,
    jobs_found       INTEGER,
    jobs_new         INTEGER,
    jobs_expired     INTEGER DEFAULT 0,
    errors           INTEGER,
    status           TEXT,                     -- success | failed | partial
    estimated_cost   TEXT,                     -- JSON: {"apify": 0.08, "claude": 0.002, "total": 0.082}
    sources_summary  TEXT                      -- JSON: {"linkedin": 42, "greenhouse": 18}
);


-- v2 placeholders (empty in v1 — forward-compatible schema)
CREATE TABLE contacts (
    id               INTEGER PRIMARY KEY,
    company_id       INTEGER REFERENCES companies(id),
    full_name        TEXT,
    title            TEXT,
    linkedin_url     TEXT UNIQUE,
    role_category    TEXT,
    scraped_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    outreach_drafted BOOLEAN DEFAULT 0
);

CREATE TABLE outreach_drafts (
    id               INTEGER PRIMARY KEY,
    contact_id       INTEGER REFERENCES contacts(id),
    draft_text       TEXT,
    language         TEXT DEFAULT 'english',
    generated_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    used             BOOLEAN DEFAULT 0
);
```

---

## 5. AGENT SPECIFICATIONS

### 5.1 Orchestrator (`orchestrator.py`)
**Late-run detection:**
At startup, compare current time against scheduled run time (08:00). If delay > 60 minutes, send Telegram alert before pipeline starts:
```
⚠️ IL Job Scraper — delayed run
Scheduled: {weekday} 08:00
Actual: {weekday} {current_time}
Reason: system was likely offline. Results cover jobs posted since last run.
```
This is a non-blocking warning — pipeline continues normally after sending.

**Startup validation (before any scraping):**
```python
# Run at startup — fail fast with clear error if anything is missing
checks = [
    ("APIFY_TOKEN", env var present),
    ("ANTHROPIC_API_KEY", env var present),
    ("TELEGRAM_BOT_TOKEN", env var present),
    ("TELEGRAM_CHAT_ID", env var present),
    ("Telegram connectivity", send test message to bot),
    ("Apify token", validate via Apify API),
    ("DB writable", test INSERT on runs table),
    ("Playwright", launch + close one browser page),
]
# Any check fails → print clear error, send Telegram alert if possible, exit(1)
```

**Pipeline execution:**
- Wrap entire pipeline in `try/except Exception`
- On unhandled exception → send Telegram alert: `"❌ IL Job Scraper run FAILED\n{exception}\nCheck errors.log"`
- Skip careers page scraping for companies with `scraper: linkedin_only`
- Run LinkedIn Agent, Careers Agent, and ATS Agent via `asyncio.gather()` — all three run concurrently, but LinkedIn is the primary source and its results take priority in deduplication
- Pass all results to Enrichment Agent
- Write run record to `runs` table (including `run_id` used for expiry tracking)
- Trigger dashboard refresh
- Send Telegram digest

### 5.2 Careers Agent (`careers_agent.py`)
Scrape each active company's careers page (skipped for `linkedin_only` companies).

**Strategy per company (in order):**
1. `playwright_scraper.py` → headless Chromium, wait for JS render, extract jobs ← **primary**
2. `httpx + BS4` → fast static fallback if Playwright returns empty
3. Firecrawl MCP → only if `FIRECRAWL_API_KEY` is set AND both above returned empty
4. Log failure to `errors.log` → skip → continue

**Concurrency:** `asyncio.Semaphore(5)` — max 5 companies simultaneously
**Playwright pages:** `asyncio.Semaphore(5)` — 30GB RAM confirmed, 5 concurrent pages safe
**Dry-run guard:** `_scrape_one()` and `run()` accept `dry_run: bool = False`. When `True`, `increment_company_failures()` is skipped on total scrape failure — prevents auto-flip to `linkedin_only` during test/dry runs.
**Rate limiting:** 2–3s random delay between companies
**User-Agent:** rotate via `fake-useragent` on every httpx request

**Title extraction rules (careers_agent.py):**
- `_anchor_title()` — explicit decision tree: heading child (`h1`–`h5`) with text > 3 chars → first non-nav child with text > 3 chars → full anchor text fallback. Prevents location/department concatenation. The `> 3` threshold (not `> 2`) is deliberate — `> 2` let location spans like "Tel Aviv" through as titles; rare 3-char real titles (CEO, SRE, CTO) fall through to the full-text fallback, an accepted trade-off.
- `_is_nav_text()` / `_NAV_EXACT` + `_NAV_PREFIXES` (replaces the old flat `_NAV_PHRASES` set, v6.29) — two-list design: `_NAV_EXACT` matches complete strings only ("learn more", "apply now", "view all jobs", etc.), `_NAV_PREFIXES` matches a small set of punctuated forms ("apply →", "apply >", "apply »"). Deliberately does NOT do bare `"apply"` or `"open role"` substring/prefix matching — that was tried and filtered out real titles ("Terraform Apply Automation Engineer", "Open Roles Manager").
- `_MAX_TITLE_LEN = 120` — drops strings longer than 120 chars (concatenation artifact)

### 5.3 LinkedIn Agent (`linkedin_agent.py`)
Uses Apify Actor `curious_coder/linkedin-jobs-scraper` — no direct LinkedIn requests made.

**Known issue — geoid filter bug (April 2026):** The Actor's `geoid` location filter is currently broken and returns global results instead of country-specific ones. **Do NOT use the geoid parameter.** Use pre-built LinkedIn search URLs instead — location is baked into the URL, bypassing the broken filter entirely.

**LinkedIn is the primary source.** It has the broadest coverage, most up-to-date postings, and surfaces companies not in the seed list. All other sources supplement it.

**Query strategy — URL-based Israel-wide queries (not per-company):**
- Build 8 LinkedIn search URLs — one per role category — and pass them as Actor input
- Each URL has `location=Israel` encoded directly, plus `f_TPR=r604800` (last 7 days) to match three-times-weekly run cadence
- Each query returns up to **50 results** — the top 50 by LinkedIn's own relevance ranking for that search URL. LinkedIn's algorithm surfaces the most suitable matches first; 50 balances coverage against cost without returning the low-relevance long tail.
- **No company filter on LinkedIn results** — keep all Israel-based results regardless of whether the company is in `companies.yaml`. This discovers new companies automatically.
- Work type: parse from `workType` field in Actor output — tag `work_mode` accordingly
- Retry once after 30s on Actor error
- **New companies discovered via LinkedIn** are logged to `new_companies.log` for optional manual review and addition to `companies.yaml`

**LinkedIn search URL template:**
```python
BASE = "https://www.linkedin.com/jobs/search/"

ROLE_URLS = {
    "devops_engineer":          f"{BASE}?keywords=DevOps+Engineer&location=Israel&f_TPR=r604800",
    "junior_platform_engineer": f"{BASE}?keywords=Platform+Engineer&location=Israel&f_TPR=r604800",
    "sre":                      f"{BASE}?keywords=Site+Reliability+Engineer&location=Israel&f_TPR=r604800",
    "cloud_support":            f"{BASE}?keywords=Cloud+Support+Engineer&location=Israel&f_TPR=r604800",
    "it_operations":            f"{BASE}?keywords=IT+Operations+Engineer&location=Israel&f_TPR=r604800",
    "release_engineer":         f"{BASE}?keywords=Release+Engineer&location=Israel&f_TPR=r604800",
    "jira_admin":               f"{BASE}?keywords=Jira+Administrator&location=Israel&f_TPR=r604800",
    "technical_support":        f"{BASE}?keywords=Technical+Support+Engineer&location=Israel&f_TPR=r604800",
}
```

**Generate search URLs in an incognito browser window** (as Actor docs recommend) to verify each URL returns Israel-scoped results before the first production run. Save verified URLs to `config/linkedin_urls.yaml` so they can be updated without touching code if LinkedIn changes URL structure.

**Actor input schema:**
```json
{
  "urls": ["<role_url_string>"],
  "maxJobs": 50,
  "scrapeCompany": false
}
```
Note: the Actor (`curious_coder/linkedin-jobs-scraper`) takes a plain string array under `urls`, NOT `searchUrls: [{url: ...}]`. Using the wrong schema silently produces 0 results. Verified against actual Actor behaviour.

**`scrapeCompany: false`** — disables company detail scraping, which adds latency and cost. Company name and location come from the job listing itself.

### 5.4 Job Boards Agent (`job_boards_agent.py`)
Runs Greenhouse and Lever scrapers concurrently via `asyncio.gather()`.

**A third pair of scrapers for two other Israeli job boards were implemented but never wired into `run()`, and were retired entirely (ILS-040, 2026-07-23)** — their CSS selectors were unverified `# TODO` placeholders never checked against the live sites, one of them was found to ignore the keyword filter and return all Hebrew-language jobs, and there was no plan to invest in fixing selectors for a board never actually called by the pipeline. See the v6.50 changelog entry (top of this file) for the full removal record.

**Greenhouse (`scrapers/greenhouse.py`):**
```
API:      GET https://boards-api.greenhouse.io/v1/boards/{slug}/jobs
Auth:     None — fully public JSON API
Response: {"jobs": [{"title": "...", "location": {"name": "..."}, "absolute_url": "..."}]}
Parse:    JSON only — no BeautifulSoup needed
Filter:   client-side by role keywords + Israel location string
Fallback: skip + log
```

Greenhouse is the most widely used ATS in Israeli Hi-Tech. ~50 lines of code, pure JSON, no proxy needed.

**Confirmed Greenhouse companies (add `greenhouse_slug` to companies.yaml):**

| Company | greenhouse_slug | Confirmed |
|---|---|---|
| WalkMe | `walkme` | ✓ |
| Armis | `armis` | ✓ |
| BigPanda | `bigpanda` | ✓ |
| SentinelOne | `sentinelone` | ✓ |
| Snyk | `snyk` | ✓ |
| Wiz | `wiz` | ✓ |
| Varonis | `varonis` | verify at build time |
| Aqua Security | `aquasecurity` | verify at build time |
| Transmit Security | `transmitsecurity` | verify at build time |
| Lightricks | `lightricks` | verify at build time |
| Innovid | `innovid` | verify at build time |
| Perion | `perion` | verify at build time |
| Similarweb | `similarweb` | verify at build time |
| Outbrain | `outbrain` | verify at build time |

**Verify at build time:**
```bash
python main.py verify-greenhouse
# Tests GET https://boards-api.greenhouse.io/v1/boards/{slug}/jobs for each slug
# Prints ✓/✗ per company. Failed slugs fall back to LinkedIn automatically.
```

---

**Lever (`scrapers/lever.py`):**
```
API:      GET https://api.lever.co/v0/postings/{slug}?mode=json
Auth:     None — fully public JSON API
Response: [{"text": "Job Title", "categories": {"location": "..."}, "hostedUrl": "..."}]
Parse:    JSON only — no BeautifulSoup needed
Filter:   client-side by role keywords + Israel location string
Fallback: skip + log
```

**Lever candidates — investigated and disproven (ILS-034, 2026-07-23).** The table below
previously listed these 8 companies as "Confirmed"/"verify at build time," but that language was
never actually backed by a live check — it was speculative guesswork from whenever this table was
first written. All 8 were live-verified via `verify_slug()` (plus hyphenated variants matching the
`linkedin_slug` convention used elsewhere in `companies.yaml`, in case the original slug guesses
were just formatted wrong) and **every single one, including "confirmed" AppsFlyer, returned a
genuine `{"ok":false,"error":"Document not found"}`** from Lever's own API — not a network error.
The check mechanism itself was verified first against a known-real Lever account (`netflix` →
HTTP 200, valid empty postings array) to rule out a sandbox/connectivity artifact.

| Company | Slug(s) tried | Result |
|---|---|---|
| AppsFlyer | `appsflyer`, `apps-flyer` | 404 — no Lever account |
| Fiverr | `fiverr` | 404 — no Lever account |
| Cato Networks | `catonetworks`, `cato-networks` | 404 — no Lever account |
| ironSource | `ironsource`, `iron-source`, `is` | 404 — no Lever account |
| AudioCodes | `audiocodes`, `audio-codes` | 404 — no Lever account |
| Allot | `allot`, `allot-communications` | 404 — no Lever account |
| Radware | `radware` | 404 — no Lever account |
| Kaltura | `kaltura` | 404 — no Lever account |

**Decision: retired, not widened.** Unlike ILS-031's Comeet investigation (which had a concrete
positive signal to chase — a real meta tag confirming an actual embed), there's no equivalent
lead here to justify checking the remaining ~34 companies in the roster against a P3 ticket with
an already-demonstrated 0/8 hit rate. `get_lever_companies()`, `scrapers/lever.py`,
`job_boards_agent.py::_run_lever()`, and the `verify-lever` CLI command all remain exactly as
they are — harmless, fully-wired infrastructure with nothing currently configured to use it. If a
company that genuinely uses Lever is identified in the future, adding its `lever_slug` to
`companies.yaml` is all that's needed; no code changes.

```bash
python main.py verify-lever
# Tests GET https://api.lever.co/v0/postings/{slug}?mode=json for each slug configured
# in companies.yaml today — currently 0, since no company has passed real verification.
```

**Shared Playwright helper (`scrapers/playwright_scraper.py`):**
```python
async def scrape_with_playwright(url: str, wait_selector: str = None) -> str:
    """
    Launch headless Chromium, navigate to URL, wait for selector or 3s,
    return page HTML. Used by careers_agent as its primary scraping tier.
    Browser instance reused across calls within a run (don't launch per-page).
    Max 5 concurrent Playwright pages (asyncio.Semaphore(5)) — 30GB RAM host.
    """
```

### 5.5 Enrichment Agent (`enrichment_agent.py`)
Processes all raw `JobPosting` objects from all three agents.

**Step 0 — Multinational exclusion (before deduplication):**
- Load `company_exclude` list from `roles.yaml`
- Discard any job where `company_name` fuzzy-matches an excluded company (threshold 90%)
- Log discarded count per run — visible in dashboard and Telegram digest
- Configurable via `roles.yaml` — no code change needed to add/remove companies

**Step 1 — Deduplication:**
- Exact match on `job_url`
- Fuzzy: title + company name > 90% similarity → keep higher-priority source
- Priority: linkedin > careers_page > greenhouse > lever by default; for companies with a
  configured `greenhouse_slug`/`lever_slug`, linkedin > greenhouse > lever > careers_page instead
  (ILS-049 — the confirmed ATS board outranks generic scraping for those companies only)

**Relative date parsing utility (`scrapers/utils.py::parse_relative_date()`):** resolves relative
date strings ("3 days ago", "לפני שבוע") to absolute ISO dates. Written for a since-retired source
that posted relative dates (ILS-040, 2026-07-23) — Greenhouse and Lever return structured dates
from their JSON APIs directly, so this utility currently has no live caller in the pipeline. Kept
(with its existing test coverage) rather than deleted, since a future HTML-based source would need
the same logic and it's cheap to keep:
```python
def parse_relative_date(text: str, scraped_at: datetime) -> str:
    """
    Resolves relative date strings to ISO 8601 UTC.
    Handles English and Hebrew variants.
    Returns scraped_at as fallback if unparseable.

    Examples:
      "today" / "היום"           → scraped_at
      "yesterday" / "אתמול"      → scraped_at - 1 day
      "3 days ago" / "לפני 3 ימים" → scraped_at - 3 days
      "a week ago" / "לפני שבוע" → scraped_at - 7 days
      "2 weeks ago"              → scraped_at - 14 days
      "a month ago"              → scraped_at - 30 days
    """
```
Lives in `scrapers/utils.py`. Greenhouse and Lever return structured dates from their JSON APIs directly — no relative date parsing needed for either.

**Step 2 — Geo resolution:**
- Parse `location_raw` → extract `city`, `region`, `country`
- City alias map (in `roles.yaml` `geolocation` block)
- Region assignment: central / north / south / other
- Discard non-Israel jobs with no Remote signal
- Work mode: LinkedIn structured field first → keyword scan (English) → default `In Office`

**Step 3 — Seniority filter:**
- `classify_role()` maps job title against keywords in `roles.yaml` to set `role_category` — this now always runs before seniority check (previously `role_category` defaulted to `""` and the filter was never applied)
- Detect seniority signals in title + first 2000 chars of description (see Section 1.5 — widened from 300 in ILS-022)
- Apply per-role rules — hard discard non-matching
- `unknown` seniority treated as `mid` for filtering purposes

**Step 4 — Relevance scoring (Claude API — new jobs only):**
- Only score jobs where `is_new = 1`. Already-stored jobs keep their existing score. This reduces token cost by ~80% after the first run.
- Batch 20 new jobs per API call
- Model: `claude-sonnet-4-6`, max_tokens: 1024 (from `config/settings.yaml` under the `scoring:` block as `max_tokens`)
- Enable **prompt caching** on `SCORING_SYSTEM_PROMPT` via `cache_control: {"type": "ephemeral"}` — reduces cost ~90% on the cached portion
- On failure: assign 0.5, log warning, continue

**Scoring system prompt (exact — do not paraphrase):**
```
You are a job relevance scorer for a job seeker in Israel with this profile:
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
[{"job_id": "...", "score": 0.85}, ...]
```

**Step 5 — Ranking score (composite):**
After relevance scoring, compute a `rank_score` used for dashboard ordering:
```python
days_old = (now - scraped_at).days
recency_factor = max(0.5, 1.0 - (days_old * 0.02))   # loses 2%/day, floor 50%
region_boost = 1.1 if region == "central" else 1.0
rank_score = relevance_score * recency_factor * region_boost
```
Dashboard sorts by `rank_score` descending. `relevance_score` stored in DB unchanged.

**Step 6 — Write to DB:**
- `INSERT OR IGNORE` on `job_url` — idempotent
- Set `is_new = 1` only for jobs not seen before
- After writing, check for job expiry: set `active = 0` on jobs not seen in the last 3 consecutive runs (tracked via `last_seen_run_id` column)

### 5.6 Analyser Agent (`agents/analyser_agent.py`)

On-demand — not part of the scheduled pipeline. Called via `python main.py tailor`.

**Flow:**

```
1. Load job from DB (--job-id) or fetch via Playwright (--url)
2. Load config/profile.yaml — exit with clear message if missing
3. Load config/cv_templates/ — exit with clear message if empty
4. FIRST Sonnet call: template recommendation
   Input:  job description + profile.yaml
   Output: recommended template name + one-sentence reason
5. Print recommendation to terminal, prompt for confirmation:
   "Template recommendation: nvidia
    Reason: Role emphasises CI/CD and Docker; no Atlassian focus.
    Use 'nvidia'? [Y/n/devops/infosystems] _"
6. User confirms or overrides
7. SECOND Sonnet call: content generation
   Input:  job description + profile.yaml + chosen template name
   Output: structured JSON with all CV sections rewritten for this role
8. Build .docx using extracted styling constants (see below)
9. Save to analyses/job_{id}_{company}_{role}.docx
10. Send Telegram completion notification (see format below)
11. If --open flag passed: open file in LibreOffice via xdg-open
12. Print path to terminal
```

**CV Styling Constants (extracted from actual .docx files):**
```python
CV_STYLE = {
    "font":             "Calibri",
    "name_size_pt":     21,
    "role_size_pt":     13,
    "body_size_pt":     11,
    "small_size_pt":    10,
    "sidebar_size_pt":  9,
    "sidebar_bg":       "#EBF3FB",   # light blue
    "header_colour":    "#1F4E79",   # dark blue
    "body_colour":      "#1A1A1A",   # near-black
    "subtitle_colour":  "#555555",   # grey
    "link_colour":      "#0563C1",
    # Page (DXA units, 1440 DXA = 1 inch)
    "page_margin_top":    650,       # 0.45in
    "page_margin_bottom": 650,       # 0.45in
    "page_margin_left":   900,       # 0.62in
    "page_margin_right":  280,       # 0.19in
    # Template table widths (DXA)
    "templates": {
        "infosystems": {"table": 11175, "sidebar": 3525, "content": 7650},
        "devops":      {"table": 10200, "sidebar": 3060, "content": 7140},
        "nvidia":      {"table": 9600,  "sidebar": 2900, "content": 6700},
    }
}
```

**Second Sonnet call — content generation prompt:**
```
You are a professional CV writer. Rewrite this CV for the specific job below.
Keep all facts true — do not invent experience, skills, or achievements.
Reframe and emphasise what is genuinely relevant.

JOB DESCRIPTION:
{job_description}

CANDIDATE PROFILE:
{profile_yaml}

BASE TEMPLATE: {template_name}

Return ONLY valid JSON, no preamble, no markdown fences:
{
  "role_title": "...",          // title under candidate name — match job title
  "summary": "...",             // 3-4 sentences, tailored to this role
  "sidebar_sections": [
    {
      "heading": "...",
      "items": ["...", "..."]   // skills/tools most relevant to this job first
    }
  ],
  "work_experience": [
    {
      "title": "...",
      "company": "...",
      "dates": "...",
      "bullets": ["...", "..."] // rewritten bullets emphasising what matters for this role
    }
  ],
  "additional_section": {       // optional — include only if relevant to this role
    "heading": "...",           // e.g. "AI-Native Projects" or "Additional Experience"
    "bullets": ["...", "..."]
  },
  "sidebar_fixed": {            // certifications, education, languages — never change
    "certifications": ["..."],
    "education": ["..."],
    "languages": ["..."]
  }
}
```

**docx generation:** Uses `python-docx` (Python library — add to pyproject.toml if not present). No Node.js required.
Build the 2-column table using `CV_STYLE` constants. Left cell: sidebar with blue background.
Right cell: summary + work experience. Fixed sections (certs, education, languages) always
at bottom of sidebar unchanged.

**Model:** `claude-sonnet-4-6` for both calls, max_tokens: 2048 for content generation call.
**No prompt caching** — on-demand, not batched.

**Telegram completion notification (always sent on success):**
```
✅ CV Tailor complete

📌 Jira Administrator @ CyberArk
📄 job_42_CyberArk_JiraAdmin.docx
🎯 Template: infosystems  |  ⭐ Job score: 0.91

▶ To regenerate:
python main.py tailor --job-id 42

▶ To open:
xdg-open ~/il-job-scraper/analyses/job_42_CyberArk_JiraAdmin.docx
```

Include the exact CLI command that produced this file so you can regenerate without
looking up the job ID. If `--base` was specified, include it in the regenerate command.

**`--open` flag:** if passed, run `xdg-open <output_path>` after saving the file.
LibreOffice is installed (`xdg-open` will use it automatically on Ubuntu).
This opens the document immediately — useful when sitting at the machine.
Can be combined with `--base`: `python main.py tailor --job-id 42 --base nvidia --open`

**`config/profile.yaml.example`** (committed to repo):
```yaml
# Copy this file to profile.yaml and fill in your details.
# profile.yaml is gitignored — it will not be committed.
profile:
  name: Your Name
  location: Israel (central)
  years_experience: "X+"
  languages: [English, Hebrew]   # add others as needed

  strong:
    - skill or tool 1
    - skill or tool 2

  developing:
    - skill or tool in progress

  roles_targeting:
    - Role Title (seniority level)

  notable:
    - Project or achievement 1

  employment_type: permanent preferred
```

**`config/cv_templates/README.md`** (committed to repo):
```markdown
# CV Templates

This directory contains your personal CV template files.
It is gitignored — files here are never committed to the repo.

## Required files

| Filename           | Description                              |
|--------------------|------------------------------------------|
| devops.docx        | DevOps / Platform / SRE focused CV       |
| nvidia.docx        | DevOps CV with CI/CD emphasis            |
| infosystems.docx   | Atlassian / ISM / Jira Admin focused CV  |

Add new templates as needed. Use lowercase names with no spaces.
Reference them via --base flag: python main.py tailor --job-id 42 --base devops
```


---

## 6. DATA MODELS (Pydantic)

```python
from pydantic import BaseModel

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
    source: str                    # linkedin|careers_page|greenhouse|lever
    posted_date: str | None = None
    seniority: str = "unknown"
    role_category: str = ""
    relevance_score: float = 0.5
    raw_description: str = ""

class RunSummary(BaseModel):
    started_at: str
    completed_at: str
    jobs_found: int
    jobs_new: int
    errors: int
    status: str
    sources: dict[str, int]
```

---

## 7. CLI INTERFACE

```bash
# Core
python main.py init                              # Init DB + verify MCP connections
python main.py run                               # Full pipeline
python main.py run --dashboard                   # Run + show dashboard after
python main.py run --dry-run                     # Scrape but don't write to DB
python main.py run --company "monday.com"        # Single company test
python main.py run --agent careers               # Single agent
python main.py run --agent linkedin
python main.py run --agent boards

# Dashboard & filtering
python main.py dashboard                         # Show latest results
python main.py dashboard --work-mode hybrid
python main.py dashboard --work-mode remote
python main.py dashboard --region central
python main.py dashboard --role jira_admin
python main.py dashboard --source lever
python main.py dashboard --score-min 0.8         # override alert threshold for display
python main.py diff                              # New jobs since last run only

# Stats
python main.py stats                             # Last 30 days summary
python main.py stats --period 7d                 # Last 7 days
python main.py stats --period 90d

# Application tracking
python main.py mark --job-id 42 --status applied
python main.py mark --job-id 42 --status interviewing
python main.py mark --job-id 42 --status offer
python main.py mark --job-id 42 --status rejected

# Export
python main.py export --output ./exports/

# Job Fit Analyser + CV Tailor
python main.py tailor --job-id 42          # Analyse job + generate tailored CV .docx
python main.py tailor --url "https://..."  # Same but from URL (fetches JD via Playwright)
python main.py tailor --job-id 42 --base devops  # Skip template prompt, use devops.docx directly
python main.py tailor --job-id 42 --open          # Generate + open in LibreOffice immediately
python main.py tailor --job-id 42 --base nvidia --open  # Both flags combined
python main.py cleanup                           # Delete raw_description for rejected/expired jobs >60 days
python main.py cleanup --older-than 90d          # Custom age threshold
python main.py verify-greenhouse                 # Validate all Greenhouse slugs via public API
python main.py verify-lever                      # Validate all Lever slugs via public API
python main.py verify-linkedin                   # Test each LinkedIn search URL returns Israel results
python main.py migrate-linkedin-urls             # One-shot: strip tracking params from LinkedIn job_url rows
                                                  # written before _normalize_linkedin_url() applied at write
                                                  # time. Only source='linkedin' rows with '?' in job_url;
                                                  # merges relevance_score/rank_score via max() on conflict.
                                                  # Idempotent. NOT run automatically on startup — one-shot only.
python main.py backup                            # Copy DB to ~/.il-job-scraper-backup/il-job-scraper_YYYYMMDD.db

# Company management
python main.py add-company --name "Wiz" --careers-url "https://wiz.io/careers"
python main.py list-companies
python main.py set-scraper --company "Check Point" --mode linkedin_only

# Notifications
python main.py telegram --test
```

---

## 8. TERMINAL DASHBOARD SPEC

```
╔═══════════════════════════════════════════════════════════════════════╗
║            IL Job Scraper  —  Last run: Mon 16 Jun 08:03  🇮🇱          ║
╠═══════════╦═══════════╦══════════════╦═════════════╦═════════════════╣
║ Companies ║  Sources  ║  Jobs Found  ║  New Today  ║    Pipeline     ║
║    54     ║  5 active ║     187      ║    🔥 23    ║   ✓ 3m 44s     ║
╠═══════════╩═══════════╩══════════════╩═════════════╩═════════════════╣
║  In Office: 94    Hybrid: 71    Remote: 22   ║  Central: 142  Other: 45  ║
╠═══════════════════════════════════════════════════════════════════════╣
║ NEW JOBS — central first, sorted by score                             ║
║ ★★★★★  monday.com        DevOps Engineer           🏢 Tel Aviv      ║
║ ★★★★★  JFrog             Junior Platform Engineer   🔀 Herzliya      ║
║ ★★★★☆  CyberArk          Jira Administrator (Sr)    🏢 Beer Sheva    ║
║ ★★★★☆  Cato Networks     SRE                        🏠 Remote        ║
║ ★★★☆☆  Wix               IT Operations Engineer     🏢 Tel Aviv      ║
║   [+18 more — python main.py dashboard]                              ║
╠═══════════════════════════════════════════════════════════════════════╣
║ STATUS TRACKER                                                        ║
║  Applied: 3   Interviewing: 1   Offers: 0   Rejected: 2              ║
╠═══════════════════════════════════════════════════════════════════════╣
║ SOURCES          ║ ERRORS                                            ║
║ linkedin:  187   ║  2 errors — see errors.log                        ║
║ careers:   82    ║  new companies: 4 → new_companies.log             ║
║ greenhouse: 31   ║  excluded (multinationals): 12                    ║
║ lever:      11   ║                                                   ║
╚═══════════════════════════════════════════════════════════════════════╝
  🏢 In Office   🔀 Hybrid   🏠 Remote
```

---

## 9. TELEGRAM NOTIFICATIONS

### Setup
```bash
# 1. Create bot: message @BotFather on Telegram → /newbot
# 2. Get your chat ID: message @userinfobot
# 3. Add to .env:
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_id
```

### Instant Alert (score ≥ 0.7 — sent immediately on discovery)
```
🔔 New job match!

📌 Junior Platform Engineer
🏢 monday.com
📍 Tel Aviv · Hybrid
⭐ Score: 0.87 · Source: LinkedIn

🔗 https://linkedin.com/jobs/view/...
```

### Run Digest (sent at end of each run)
```
📊 IL Job Scraper — Run complete
Mon 16 Jun 2026 · 08:07

✅ 23 new jobs found  |  🗑 4 expired
🔗 LinkedIn: 14  |  Careers: 5  |  Other: 4
🏢 In Office: 11  🔀 Hybrid: 9  🏠 Remote: 3
📍 Central: 18   Other: 5

Top matches:
1. DevOps Engineer @ monday.com ★★★★★
2. Junior Platform Eng @ JFrog ★★★★★
3. Jira Admin @ CyberArk ★★★★☆

📋 Applied(3) · Interviewing(1)
💰 Est. cost: ~$0.06
⚠️ 2 scrape errors — check errors.log
```

---

## 10. CONFIGURATION FILES

### `.env.example`
```bash
# MCP API Keys
APIFY_TOKEN=your_token_here
FIRECRAWL_API_KEY=your_key_here   # optional — leave blank to skip Firecrawl

# Claude API (enrichment scoring)
ANTHROPIC_API_KEY=your_key_here
CLAUDE_SCORING_MODEL=claude-sonnet-4-6   # cheapest model sufficient for scoring

# Telegram
TELEGRAM_BOT_TOKEN=your_bot_token_here
TELEGRAM_CHAT_ID=your_chat_id_here
TELEGRAM_ALERT_THRESHOLD=0.7

# Geolocation
GEO_COUNTRY=Israel
GEO_WORK_MODES=In Office,Hybrid,Remote
GEO_PREFERRED_REGION=central

# Scraping limits
MAX_CONCURRENT_COMPANIES=5
MAX_PLAYWRIGHT_PAGES=5
MAX_LINKEDIN_RESULTS_PER_QUERY=50
REQUEST_DELAY_MIN=2.0
REQUEST_DELAY_MAX=3.0
MAX_COMPANIES_TOTAL=200

# Schedule — Sunday, Tuesday, Thursday
RUN_DAYS=sunday,tuesday,thursday
RUN_TIME=08:00
```

### `config/companies.yaml` (sample entries)
```yaml
companies:
  - name: monday.com
    careers_url: https://monday.com/careers
    linkedin_slug: monday-com
    scraper: full

  - name: Check Point
    careers_url: https://www.checkpoint.com/careers
    linkedin_slug: check-point-software-technologies
    scraper: linkedin_only   # Workday ATS — careers page not scrapeable

  - name: JFrog
    careers_url: https://jfrog.com/careers
    linkedin_slug: jfrog
    scraper: full

  - name: Wiz
    careers_url: https://wiz.io/careers
    linkedin_slug: wiz-io
    scraper: full
    greenhouse_slug: wiz    # confirmed

  - name: AppsFlyer
    careers_url: https://www.appsflyer.com/careers
    linkedin_slug: appsflyer
    scraper: full
    # lever_slug: no real Lever account found for this company — see ILS-034 (docs/TICKETS.md)
```

### `config/roles.yaml` (geolocation block)
```yaml
geolocation:
  country: Israel
  preferred_region: central
  require_confirmed: false

company_exclude:
  # Large multinationals with Israeli offices — rarely hire junior/mid via cold LinkedIn apply.
  # Jobs from these companies are discarded before DB write regardless of source.
  - Amazon
  - Google
  - Microsoft
  - Apple
  - Meta
  - IBM
  - Oracle
  - Cisco
  - SAP
  - Intel
  central_cities:
    - Tel Aviv
    - Herzliya
    - Ramat Gan
    - Petah Tikva
    - Ra'anana
    - Rehovot
    - Netanya
    - Holon
    - Bnei Brak
    - Kfar Saba
    - Hod HaSharon
    - Modi'in
    - Yehud
    - Rishon LeZion
  city_aliases:
    "Tel Aviv-Yafo": "Tel Aviv"
    "TLV": "Tel Aviv"
    "TA": "Tel Aviv"
    "תל אביב": "Tel Aviv"
    "be'er sheva": "Beer Sheva"
  work_mode_keywords:
    in_office: ["on-site", "in-office", "office-based", "במשרד"]
    hybrid: ["hybrid", "היברידי", "partial remote", "flexible"]
    remote: ["remote", "fully remote", "work from home", "מרחוק", "WFH"]
```

---

## 11. SYSTEMD DEPLOYMENT

### `~/.config/systemd/user/il-job-scraper.service`
User-level unit (not system-level) — no `User=` directive (causes a `GROUP` error in user
units, ILS-006), and `%h` resolves to the invoking user's home directory so the file works
unedited regardless of username:
```ini
[Unit]
Description=IL Job Scraper — three-times-weekly job scraper (Sun/Tue/Thu)
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
WorkingDirectory=%h/claudecode/projects/il-job-scraper
EnvironmentFile=%h/claudecode/projects/il-job-scraper/.env
Environment=PYTHONIOENCODING=utf-8
Environment=LANG=en_US.UTF-8
Environment=LC_ALL=en_US.UTF-8
ExecStart=%h/claudecode/projects/il-job-scraper/.venv/bin/python main.py run --dashboard
ExecStartPost=%h/claudecode/projects/il-job-scraper/.venv/bin/python main.py backup
StandardOutput=journal
StandardError=journal
```

### `~/.config/systemd/user/il-job-scraper.timer`
```ini
[Unit]
Description=Run IL Job Scraper on Sunday, Tuesday, and Thursday at 08:00

[Timer]
OnCalendar=Sun,Tue,Thu *-*-* 08:00:00
Persistent=true
Unit=il-job-scraper.service

[Install]
WantedBy=timers.target
```

### Enable
User-level unit — no `sudo`:
```bash
systemctl --user daemon-reload
systemctl --user enable --now il-job-scraper.timer
systemctl --user status il-job-scraper.timer
journalctl --user -u il-job-scraper.service -f
```

---

## 12. TESTING SUITE

**Current: 359 tests passing. Test specs below serve as documentation and regression reference. All tests must pass before any change merges to main.**

### Structure
```
tests/
├── unit/
│   ├── test_seniority_filter.py
│   ├── test_geo.py
│   ├── test_enrichment.py
│   ├── test_db.py
│   ├── test_telegram.py
│   ├── test_analyser_agent.py      # 9 tests — _safe_slug() path-traversal (ILS-036)
│   ├── test_startup.py            # 4 tests — env vars, DB write, Playwright
│   └── test_cli.py                # 14 tests
├── integration/
│   ├── test_careers_agent.py
│   ├── test_linkedin_agent.py
│   ├── test_job_boards_scrapers.py
│   └── test_orchestrator.py       #  8 tests — pipeline coordination, failure handling
└── fixtures/
    ├── sample_greenhouse_response.json   # exists ✓
    ├── sample_lever_response.json        # exists ✓
    # two more job-board fixtures deleted — their source scrapers retired (ILS-040, 2026-07-23)
    # sample_comeet.html deleted — Comeet removed from v1
    ├── sample_linkedin_results.json      # ⚠ missing — deferred (create when test that loads it is written)
    ├── sample_careers_page.html          # ⚠ missing — deferred (create when test that loads it is written)
    └── sample_companies.yaml             # ⚠ missing — deferred (create when test that loads it is written)
```

### Complete Test Cases

```python
# ─────────────────────────────────────────────────────────────────────────────
# test_seniority_filter.py  (12 tests)
# ─────────────────────────────────────────────────────────────────────────────

def test_jira_admin_senior_kept():
    """'Senior Jira Administrator' → kept"""

def test_jira_admin_junior_discarded():
    """'Junior Jira Admin' → discarded before DB write"""

def test_jira_admin_mid_discarded():
    """'Jira Administrator' (no qualifier → mid) → discarded for jira_admin category"""

def test_devops_junior_kept():
    """'Junior DevOps Engineer' → kept"""

def test_devops_senior_discarded():
    """'Senior DevOps Engineer' → discarded"""

def test_sre_junior_kept():
    """'Junior Site Reliability Engineer' → kept"""

def test_sre_senior_discarded():
    """'Senior SRE' → discarded"""

def test_technical_support_all_levels_kept():
    """'Senior Technical Support Engineer' → kept; seniority: [any]"""

def test_unknown_seniority_treated_as_mid():
    """No seniority signal in title or description → unknown → treated as mid"""

def test_seniority_from_years_in_description():
    """'3-5 years experience' → mid; '7+ years' → senior"""

def test_seniority_detected_from_description_only():
    """Title='DevOps Engineer', description='We require 7+ years' → senior → discarded"""

def test_seniority_conflict_title_wins():
    """Title='Junior DevOps', description='5+ years required' → junior (title wins) → kept"""


# ─────────────────────────────────────────────────────────────────────────────
# test_geo.py  (13 tests)
# ─────────────────────────────────────────────────────────────────────────────

def test_city_alias_tel_aviv_yafo():
    """'Tel Aviv-Yafo' → city='Tel Aviv', region='central'"""

def test_region_central_herzliya():
    """'Herzliya' → region='central'"""

def test_region_north_haifa():
    """'Haifa' → region='north'"""

def test_non_israel_discarded():
    """location='London, UK', no Remote → discarded"""

def test_remote_no_city_kept():
    """work_mode='Remote', no city → kept, region='other'"""

def test_work_mode_linkedin_field():
    """f_WT=2 → work_mode='Remote'"""

def test_work_mode_keyword_hybrid():
    """'hybrid work model' in description → work_mode='Hybrid'"""

def test_work_mode_hebrew_remote():
    """'עבודה מרחוק' in description → work_mode='Remote'"""

def test_multinational_excluded_amazon():
    """company_name='Amazon Web Services Israel' → fuzzy matches 'Amazon' → discarded"""

def test_multinational_excluded_google():
    """company_name='Google Israel' → discarded"""

def test_unknown_company_not_excluded():
    """company_name='monday.com' → not in exclude list → kept"""

def test_rank_score_central_boost():
    """Two jobs, same relevance_score, different regions → central scores higher"""

def test_rank_score_recency_decay():
    """Same relevance_score, job A is 14 days old → job A rank_score lower than today's job"""


# ─────────────────────────────────────────────────────────────────────────────
# test_enrichment.py  (18 tests)
# ─────────────────────────────────────────────────────────────────────────────

def test_dedup_exact_url():
    """Same job_url from two sources → one kept (higher priority source)"""

def test_dedup_fuzzy_title():
    """'DevOps Eng - Senior' + 'Senior DevOps Engineer' same company → deduped"""

def test_source_priority_linkedin_over_careers():
    """Same job from linkedin and careers_page → linkedin version kept"""

def test_source_priority_greenhouse_over_lever():
    """Same job from greenhouse and lever → greenhouse kept"""

def test_exclusion_runs_before_dedup():
    """Amazon job enters pipeline → excluded in Step 0, never reaches deduplication"""

def test_relevance_score_in_range():
    """All scores 0.0–1.0"""

def test_scoring_failure_assigns_default():
    """Claude API timeout → score=0.5, pipeline continues"""

def test_only_new_jobs_scored():
    """10 jobs: 3 new, 7 existing → Claude API called exactly once (batch of 3)"""

def test_existing_jobs_not_rescored():
    """Job already in DB with score=0.8 → score unchanged after second run"""

def test_scoring_batches_20_per_call():
    """40 new jobs → exactly 2 Claude API calls"""

def test_prompt_caching_header_sent():
    """Claude API request includes cache_control: ephemeral on SCORING_SYSTEM_PROMPT"""

def test_is_new_true_first_appearance():
    """Job URL not in DB → stored with is_new=True"""

def test_is_new_false_second_run():
    """Job URL already in DB → is_new=False on re-encounter"""

def test_job_expires_after_3_missed_runs():
    """Job last_seen_run_id = current_run_id - 3 → active set to False"""

def test_job_not_expired_after_2_missed_runs():
    """Job last_seen_run_id = current_run_id - 2 → still active"""

def test_relative_date_english():
    """'3 days ago' → scraped_at - timedelta(days=3)"""

def test_relative_date_hebrew():
    """'לפני שבוע' → scraped_at - timedelta(days=7)"""

def test_relative_date_fallback():
    """Unparseable string → returns scraped_at"""


# ─────────────────────────────────────────────────────────────────────────────
# test_db.py  (8 tests)
# ─────────────────────────────────────────────────────────────────────────────

def test_duplicate_job_url_not_inserted():
    """INSERT OR IGNORE: same job_url inserted twice → 1 row in DB"""

def test_mark_applied_updates_status():
    """mark(job_id, 'applied') → status='applied', status_updated set"""

def test_mark_applied_sets_timestamp():
    """status_updated timestamp is within 1s of mark() call time"""

def test_backup_creates_dated_file(tmp_path):
    """backup() copies DB to ~/.il-job-scraper-backup/il-job-scraper_YYYYMMDD.db (default, no backup.path configured)"""

def test_cleanup_nulls_description_keeps_row():
    """cleanup(older_than=60) → raw_description=None, job row still exists"""

def test_cleanup_skips_recent_jobs():
    """cleanup(older_than=60): job posted 30 days ago → raw_description unchanged"""

def test_v2_tables_present_and_empty():
    """contacts and outreach_drafts tables exist in schema with 0 rows"""

def test_run_record_schema_complete():
    """runs table accepts all fields including estimated_cost JSON and jobs_expired"""


# ─────────────────────────────────────────────────────────────────────────────
# test_telegram.py  (17 tests)
# ─────────────────────────────────────────────────────────────────────────────

def test_alert_threshold_069_no_alert():
    """Job with relevance_score=0.69 → no instant alert sent"""

def test_alert_threshold_07_sends_alert():
    """Job with relevance_score=0.70 → instant alert sent"""

def test_alert_message_format():
    """Alert message contains: job title, company, city, work_mode, score, job_url"""

def test_digest_includes_source_counts():
    """Run digest message includes per-source job counts"""

def test_digest_includes_cost_estimate():
    """Run digest message includes estimated cost line"""

def test_digest_includes_expired_count():
    """Run digest shows count of jobs expired this run"""

def test_telegram_failure_is_non_fatal():
    """Telegram API returns 500 → exception caught, pipeline continues, error logged"""

def test_late_run_alert_format():
    """Late-run alert contains scheduled time, actual time, and delay duration"""


def test_tailor_complete_notification_format():
    """send_tailor_complete sends message containing job title, filename, score, regenerate command"""

def test_tailor_complete_html_escaping():
    """HTML-special chars in title, company, filename are escaped — bare & would cause Telegram HTTP 400"""

def test_tailor_complete_zero_score_shown():
    """job_score=0.0 is displayed, not suppressed (falsy-zero regression)"""

def test_instant_alert_html_escaping():
    """HTML-special chars in job title and company are escaped in instant alert"""

def test_tailor_complete_url_path_regen():
    """When job_id is None and url is provided, regen command uses --url not --job-id"""

def test_tailor_complete_no_score_omits_score_line():
    """When job_score is None, score line is absent from the message"""

def test_tailor_complete_url_with_ampersand_escaped():
    """URL containing & is html-escaped in the --url regen command"""

def test_tailor_complete_base_template_in_regen():
    """When base_template is set, --base flag is appended to the regenerate command"""


# ─────────────────────────────────────────────────────────────────────────────
# test_startup.py  (4 tests)
# ─────────────────────────────────────────────────────────────────────────────

def test_missing_apify_token_exits_with_message(monkeypatch):
    """APIFY_TOKEN unset → startup raises SystemExit with clear error message"""

def test_missing_telegram_token_exits_with_message(monkeypatch):
    """TELEGRAM_BOT_TOKEN unset → startup raises SystemExit with clear error message"""

def test_db_write_check_passes(tmp_path):
    """Valid SQLite DB → startup DB check passes without error"""

def test_playwright_check_passes():
    """Playwright can launch and close Chromium → check passes"""


# ─────────────────────────────────────────────────────────────────────────────
# test_cli.py  (14 tests)
# ─────────────────────────────────────────────────────────────────────────────

def test_mark_applied_updates_db(runner):
    """CLI: python main.py mark --job-id 1 --status applied → DB row updated"""

def test_dashboard_filter_work_mode(runner):
    """CLI: python main.py dashboard --work-mode hybrid → only Hybrid jobs shown"""

def test_dashboard_filter_region(runner):
    """CLI: python main.py dashboard --region central → only central jobs shown"""

def test_stats_30d_covers_correct_window(runner):
    """CLI: python main.py stats --period 30d → counts jobs from last 30 days only"""

def test_verify_greenhouse_output_format(runner, respx_mock):
    """CLI: python main.py verify-greenhouse → prints ✓/✗ per slug"""

def test_tailor_missing_profile_exits_cleanly(runner):
    """No config/profile.yaml → SystemExit with clear message"""

def test_tailor_job_id_not_found_exits_cleanly(runner):
    """--job-id 9999 not in DB → SystemExit with clear message"""


def test_tailor_open_flag_calls_xdg_open():
    """--open flag → subprocess.Popen called with xdg-open after generation"""

def test_tailor_open_flag_filenotfounderror_warns():
    """--open flag: xdg-open absent → warning printed to stderr, exit code still 0"""


# ─────────────────────────────────────────────────────────────────────────────
# test_careers_agent.py  (12 tests — integration)
# ─────────────────────────────────────────────────────────────────────────────

async def test_firecrawl_success():
    """Firecrawl returns Markdown → jobs extracted"""

async def test_firecrawl_fail_triggers_playwright():
    """Firecrawl returns empty → Playwright called"""

async def test_both_fail_logs_and_continues():
    """Firecrawl + Playwright both fail → error logged, pipeline continues"""

async def test_linkedin_only_company_skipped():
    """Company with scraper='linkedin_only' → careers agent skips entirely"""

async def test_careers_semaphore_limits_concurrency():
    """50 companies queued → max 5 scraping simultaneously (Semaphore(5))"""

async def test_careers_delay_between_requests():
    """Between each company request → asyncio.sleep called with value in [2.0, 3.0]"""

async def test_playwright_browser_reused_across_pages():
    """10 companies via Playwright → browser.launch() called exactly once"""

async def test_careers_timeout_respected():
    """Mock page hangs beyond timeout → TimeoutError caught, company skipped"""


# ─────────────────────────────────────────────────────────────────────────────
# test_linkedin_agent.py  (9 tests — integration)
# ─────────────────────────────────────────────────────────────────────────────

def test_linkedin_urls_contain_israel():
    """All 8 ROLE_URLS contain 'location=Israel'"""

def test_linkedin_urls_have_recency_filter():
    """All 8 ROLE_URLS contain 'f_TPR=r604800'"""

def test_linkedin_urls_unique_per_role():
    """Each of the 8 ROLE_URLS is distinct (no duplicate queries)"""

async def test_apify_actor_input_schema():
    """Actor called with maxJobs=50, scrapeCompany=false"""

async def test_linkedin_non_israel_result_discarded():
    """Result with location='London, UK' → discarded before enrichment"""

async def test_linkedin_excluded_company_discarded():
    """Result with company_name='Amazon Web Services Israel' → discarded"""

async def test_unknown_company_logged_to_file():
    """Result for company not in companies.yaml → company name written to new_companies.log"""

async def test_linkedin_retry_on_actor_error():
    """First Apify call raises error → retried once → second call succeeds"""

async def test_linkedin_skip_on_persistent_failure():
    """Both Apify attempts fail → query skipped, error logged, pipeline continues"""


# ─────────────────────────────────────────────────────────────────────────────
# test_job_boards_scrapers.py  (8 tests — integration)
# ─────────────────────────────────────────────────────────────────────────────

async def test_greenhouse_extracts_jobs():
    """Greenhouse JSON fixture → correct title, URL, location extracted per job"""

async def test_greenhouse_filters_non_israel():
    """Greenhouse response includes 'New York' job → discarded, only Israel jobs kept"""

async def test_greenhouse_date_is_iso():
    """Greenhouse posted_at field → stored as ISO 8601 string, no relative parsing"""

async def test_greenhouse_invalid_slug_skipped():
    """GET returns 404 → company skipped, error logged, pipeline continues"""

async def test_lever_extracts_jobs():
    """Lever JSON fixture → correct title, URL, location extracted per job"""

async def test_lever_filters_non_israel():
    """Lever response includes 'Berlin' job → discarded"""

async def test_lever_invalid_slug_skipped():
    """GET returns 404 → company skipped, error logged, pipeline continues"""

async def test_greenhouse_and_lever_run_concurrently():
    """Both scrapers start before either finishes → asyncio.gather confirmed"""


# ─────────────────────────────────────────────────────────────────────────────
# test_orchestrator.py  (8 tests — integration)
# ─────────────────────────────────────────────────────────────────────────────

async def test_full_pipeline_mocked():
    """All agents mocked → DB populated, Telegram digest called, run record written"""

async def test_run_record_written():
    """Each run → row inserted in runs table with correct job counts"""

async def test_run_record_includes_cost_estimate():
    """run record estimated_cost JSON contains apify and claude keys"""

async def test_run_record_includes_expired_count():
    """jobs expired this run reflected in runs.jobs_expired"""

async def test_late_run_sends_telegram_alert():
    """Mock current time as 10:14, scheduled 08:00 → Telegram late-run alert sent before pipeline"""

async def test_late_run_under_60min_no_alert():
    """Mock current time as 08:45, scheduled 08:00 → no late-run alert"""

async def test_pipeline_failure_sends_telegram_alert():
    """LinkedIn agent raises RuntimeError → caught by Orchestrator → Telegram failure alert sent"""

async def test_one_agent_failure_others_continue():
    """Greenhouse agent raises exception → LinkedIn + Careers agents still complete"""
```

### Running the Suite
```bash
# All tests
pytest tests/ -v --tb=short

# Unit only (no network, fast)
pytest tests/unit/ -v

# Integration only (uses mocked MCPs)
pytest tests/integration/ -v

# Single file
pytest tests/unit/test_enrichment.py -v

# With coverage report
pytest tests/ --cov=agents --cov=scrapers --cov=storage --cov-report=html

# Stop on first failure (useful during development)
pytest tests/ -x --tb=short
```

### Coverage Targets
```
agents/          → 90%+ line coverage
scrapers/        → 85%+ line coverage
storage/db.py    → 95%+ line coverage (critical path)
notifications/   → 80%+ line coverage
```

---

## 13. ERROR HANDLING

| Failure | Behavior |
|---|---|
| Firecrawl returns empty | Fall through to Playwright |
| Playwright times out | Log + skip company |
| Apify Actor error | Retry once after 30s → skip query |
| Apify returns non-Israel results | Enrichment geo filter discards them; log warning; check linkedin_urls.yaml |
| Claude API timeout | Retry once after 5s → assign 0.5 score |
| Telegram send failure | Log error, pipeline completes normally |
| SQLite locked | Retry 500ms delay, max 5 retries |

All errors → `errors.log`: timestamp · agent · company · exception message.

---

## 14. IMPLEMENTATION RULES FOR CLAUDE CODE

- **Backup** — `python main.py backup` copies `data/il-job-scraper.db` to `~/.il-job-scraper-backup/il-job-scraper_YYYYMMDD.db` (the code's own default — no `backup.path` config key is set; ILS-032, 2026-07-22). Create the target dir if it doesn't exist. Print confirmation with file size.
- **Relative dates** — never store "3 days ago" in the DB — only absolute ISO dates or null. Greenhouse and Lever return structured dates directly from their JSON APIs, so no scraper currently needs to call `parse_relative_date()`; if a future HTML-based source posts relative dates, call it on `posted_date` before storing.
- **Greenhouse slugs** — read from `greenhouse_slug` field in companies.yaml. Run `python main.py verify-greenhouse` once after setup. Failed slugs fall back to LinkedIn automatically.
- **Lever slugs** — read from `lever_slug` field in companies.yaml. Run `python main.py verify-lever` once after setup. Failed slugs fall back to LinkedIn automatically.
- **No Comeet** — removed entirely. Do not implement a Comeet scraper.
- **DB cleanup** — `python main.py cleanup` deletes `raw_description` TEXT for jobs older than 60 days with `status` in (rejected, expired). Run manually or add to a monthly cron. Never delete the job row itself.
- **No Bright Data** — removed entirely. Never add it back without explicit instruction.
- **Never hardcode API keys** — always from `.env` via `python-dotenv`
- **Always async** for all I/O: scraping, DB, API calls, Telegram
- **Playwright is primary** for careers pages — not a fallback. Launch once per run, reuse across pages, close at end. Cap at 5 concurrent pages (`asyncio.Semaphore(5)`) — host has 30GB RAM.
- **Firecrawl is optional** — only call if `FIRECRAWL_API_KEY` is set AND Playwright + httpx both returned empty. Never call on every page.
- **LinkedIn is the primary source** — 50 results per query (top 50 by LinkedIn relevance ranking), 8 queries per run, no company filter. All Israel-based results are kept regardless of whether the company is in `companies.yaml`.
- **LinkedIn URL normalisation** — always call `_normalize_linkedin_url()` before any dedup or DB write. Strip `position=`, `refId=`, `trackingId=`, and all other query parameters. Normalise to `https://il.linkedin.com/jobs/view/{job_id}` only. Never store raw LinkedIn URLs with tracking params.
- **role_category must be set before seniority filter** — `classify_role()` must run on every job before `apply_seniority()`. Never rely on `role_category` defaulting to empty string.
- **LinkedIn queries are URL-based** — 8 pre-built search URLs in `config/linkedin_urls.yaml`, one per role category. Location is encoded in the URL (`location=Israel`). Never use the Actor's geoid parameter — it has a known bug (April 2026) that ignores the filter and returns global results.
- **New company discovery via LinkedIn** — companies found in LinkedIn results not in `companies.yaml` are logged to `new_companies.log`. Do not auto-add them — log for manual review.
- **Only score `is_new = 1` jobs** — never re-score existing jobs. Reduces token cost ~80% after first run.
- **Prompt caching** — use `cache_control: {"type": "ephemeral"}` on the scoring system prompt (`SCORING_SYSTEM_PROMPT` in `enrichment_agent.py`). Do not skip this.
- **Scoring prompt** — use the exact prompt in Section 5.5 Step 4. Do not paraphrase or rewrite it.
- **Rank score** — compute `rank_score = relevance_score × recency_factor × region_boost` after scoring. Sort all dashboard output by `rank_score`, not `relevance_score`.
- **Job expiry** — after each run, set `active = 0` on jobs where `last_seen_run_id` < (current_run_id - 3). Log count as `jobs_expired` in run record.
- **Consecutive failures** — increment `companies.consecutive_failures` when a company fails all scraper fallbacks. At 3: auto-set `scraper = linkedin_only`, send Telegram warning.
- **Cost estimate** — after each run, calculate estimated cost: Apify (8 calls × $0.006), Claude Sonnet (tokens used × rate). Store in `runs.estimated_cost` JSON as `{"apify": ..., "claude": ..., "total": ...}`. Key is `"claude"` (model-agnostic — survives haiku/sonnet swaps).
- **Startup validation** — validate all required env vars, Telegram connectivity, Apify token, DB write, Playwright launch before any scraping. Fail fast on any check failure.
- **Run failure alert** — wrap entire Orchestrator pipeline in `try/except`. On unhandled exception: send Telegram `"❌ IL Job Scraper run FAILED\n{exception}"`, write failed run to DB, exit.
- **Graceful degradation** — MCP unavailable at startup → log warning, disable that source, continue
- **Idempotent runs** — `INSERT OR IGNORE` on `job_url`; re-running never duplicates
- **`linkedin_only` companies** — Orchestrator must check `scraper` field before dispatching Careers Agent
- **Seniority filter is hard** — discard before DB write, not stored at all. Rationale: seniority is a primary filter for your search (Jira Admin = Senior only; DevOps/SRE = Junior/Mid only). Storing irrelevant seniority jobs adds noise with no benefit. The role keyword expansion in `roles.yaml` is broad enough that false positives are rare.
- **Source priority on conflict** — linkedin > careers_page > greenhouse > lever by default; for
  companies with a configured `greenhouse_slug`/`lever_slug`, linkedin > greenhouse > lever >
  careers_page instead (ILS-049)
- **Central region jobs ranked first** in dashboard and Telegram output (enforced via `rank_score` region boost)
- **Claude API model for scoring** — `claude-sonnet-4-6`, max_tokens: 1024 (authoritative value in `config/settings.yaml` under `scoring: max_tokens` — do not hardcode in agent code)
- **Schedule** — Sunday, Tuesday and Thursday only. systemd `OnCalendar=Sun,Tue,Thu *-*-* 08:00:00`
- **Dates** — ISO 8601 UTC strings in SQLite
- **No Hebrew job titles** — if title is entirely Hebrew characters, skip
- **systemd units** — `systemd/` folder has `igalv` hardcoded (current deployment). If deploying on a different machine, update `igalv` to the target Linux username.
- **gh CLI** — use `gh` for all GitHub operations (repo create, push, view). Credentials are already set from the DevOps-Study-Hub project. Never store tokens in the codebase.
- **v2 schema** — `contacts` and `outreach_drafts` tables exist in schema from day 1. Leave empty in v1. Do not remove them.

---

## Appendix A: Build History (all phases complete — archived)

Complete each phase fully before proceeding.

**Phase 1 — Foundation**
1. Project scaffold (`uv init`, all folders, `.env.example`, `README.md`) + create `.claude/settings.json` (auto-approval rules from Section 0.5) + initial `.gitignore` commit
2. SQLite schema + migrations (`db.py`) — including v2 placeholder tables
3. Config loaders (YAML files)
4. Pydantic models (`JobPosting`, `RunSummary`)
5. Logging setup (`errors.log` + structured console)
6. Startup validator (`startup_check.py`) — env vars, Telegram, Apify, DB, Playwright

**Phase 2 — MCP Wrappers & Playwright**
7. Firecrawl MCP wrapper (optional — gracefully skipped if no API key)
8. Apify MCP wrapper for LinkedIn Jobs Actor
9. Shared Playwright helper (`scrapers/playwright_scraper.py`) — browser lifecycle, semaphore(5)

**Phase 3 — Scrapers**
10. `scrapers/utils.py` — `parse_relative_date()` with English + Hebrew support
11. Two Israeli-job-board scrapers (httpx → Playwright fallback; used `parse_relative_date`) — both
    built but never wired into a real run, retired entirely (ILS-040, 2026-07-23)

**Phase 4 — Agents**
12. Careers Agent (Playwright primary → httpx → Firecrawl optional → skip; respects `linkedin_only`)
13. LinkedIn Agent (8 Israel-wide role queries, client-side company filter, retry logic)
14. ATS Agent (runs Greenhouse + Lever scrapers concurrently)
15. Enrichment Agent (dedup → geo → seniority → score new-only with prompt caching → rank_score → expiry → DB write)
16. Orchestrator (startup check, asyncio coordination, failure alert, run record with cost estimate)

**Phase 5 — Interface & Notifications**
17. Telegram notifier (instant alert + digest with cost + expired count + failure alert)
18. Rich terminal dashboard (sorted by rank_score)
19. CSV exporter + diff logic
20. CLI (`main.py`) — all commands including `stats`, `--score-min`, `backup`, `cleanup`, `verify-greenhouse`, `verify-lever`

**Phase 6 — Deployment & Tests**
21. systemd service + timer (`Sun,Tue,Thu *-*-* 08:00:00`) in `systemd/`
22. Unit tests — all unit tests across test_seniority_filter.py, test_geo.py, test_enrichment.py, test_db.py, test_telegram.py, test_startup.py, test_cli.py
23. Integration tests — all integration tests across test_careers_agent.py, test_linkedin_agent.py, test_job_boards_scrapers.py, test_orchestrator.py
24. End-to-end smoke test: `python main.py run --company "monday.com" --dry-run` — confirm all tests pass, 0 failures

---

## 16. COST SUMMARY (v4 — all optimisations applied)

| Component | Cost model | Estimated monthly |
|---|---|---|
| Apify | 4,800 results/month @ $1.00/1,000 results (50 results × 8 queries × 12 runs/month) | ~$4.80 |
| Firecrawl | Optional fallback only — well within free tier | $0 |
| Claude Sonnet 4.6 | ~400 new jobs/run × 3/week × 4 weeks; prompt caching ~90% reduction | ~$2–4 |
| Playwright | Local Chromium — free | $0 |
| Greenhouse / Lever | Direct HTTP + free JSON API — free | $0 |
| Telegram Bot API | Free | $0 |
| systemd local | No cloud | $0 |
| **Total** | | **~$7–9/mo** |

> Cost basis: 50 LinkedIn results × 8 role queries × 12 runs/month (Sun/Tue/Thu) = 4,800 Apify results/month.

Savings vs v1 (daily, Bright Data, Sonnet, no caching): **~$70–95/month**.

**Apify free credit:** The $5 free platform credit covers ~1 month at $4.80/month, then $4.80/month ongoing.
**Total monthly estimate: ~$7–9/month** (Apify $4.80 + Sonnet $2–4 + Firecrawl $0). Switch `CLAUDE_SCORING_MODEL` to `claude-haiku-4-5` once your search winds down to drop to ~$5.50/month.

**Model:** `claude-sonnet-4-6` for active job search. Swap to `claude-haiku-4-5` in `.env` once search winds down to reduce cost to ~$0.60/month. Reserve Opus for v2 Outreach Agent only.

---

## 17. RESILIENCE & DOWNTIME HANDLING

### What happens if the system is down

| Scenario | Behaviour |
|---|---|
| Machine off at 08:00 Sun/Tue/Thu | systemd `Persistent=true` — run fires immediately on next boot. Results arrive late, not lost. Orchestrator detects the delay and sends Telegram alert. **Note:** if machine was off across multiple scheduled times, systemd fires one catch-up run only. Multiple same-day runs seen in production (Jun 17) were caused by catch-up + manual runs. No code change needed — documented in TICKETS.md. |
| Machine reboots mid-run | Partial run leaves no corruption — all DB writes use `INSERT OR IGNORE`. Next boot triggers a fresh complete run. |
| Apify down | That source skipped; other 4 sources run normally. Telegram digest notes the gap. |
| Internet down at run time | Startup validator catches it (Telegram ping fails). Run logged to `errors.log`. Persistent timer retries on next boot. |
| Claude API down | Scoring skipped; jobs stored with `relevance_score = 0.5`. Next run re-scores new jobs only. |
| SQLite locked | 5 retries × 500ms backoff, then logs and continues. Single-writer SQLite rarely locks. |
| Unhandled crash | Orchestrator `try/except` catches it → Telegram alert sent → failed run written to DB. |

### Backup strategy
```bash
# Manual: python main.py backup
# Copies data/il-job-scraper.db → ~/.il-job-scraper-backup/il-job-scraper_YYYYMMDD.db
# No backup.path configured in settings.yaml (ILS-032, 2026-07-22) — this is the code's
# own default (main.py's backup(), Path.home() / ".il-job-scraper-backup"), not a
# dedicated backup drive. DB is a few MB; daily backups are negligible either way.

# Optional: add to systemd as a post-run hook
ExecStartPost=%h/claudecode/projects/il-job-scraper/.venv/bin/python main.py backup
```

---

## 18. V2 / V3 ROADMAP

These are **not in scope for v1**. Documented here so the DB schema and architecture remain forward-compatible.

### V2 — Outreach & CV Matching
- **Outreach Agent (Sub-Agent 5):** Scrape LinkedIn contacts at target companies (DevOps/QA/Jira employees). Generate personalised English connection request drafts via Claude. Uses `contacts` and `outreach_drafts` tables already in the DB schema.
- **CV Matching Agent (Sub-Agent 6):** Parse a provided CV, compare against each job description, output match score + gap analysis ("You match 85% — missing: Terraform"). Re-ranks dashboard by personal fit rather than generic relevance.
- **Resume Tailor Agent:** ✓ Implemented in v1.0 as `python main.py tailor`. See Section 5.6.
- **Alert Agent (refactor):** Extract Telegram notifications into a dedicated agent so additional channels (email, Slack, desktop) can be added without touching enrichment logic.
- **Telegram inline buttons:** [Applied] [Skip] [Save] buttons on each job in the digest. Needs a Telegram webhook or polling loop.
- **Company auto-discovery:** Restore the Discovery Agent — scrape Startup Nation Central + Glassdoor Israel weekly, fuzzy-dedup against existing list, cap at 200 companies.

### V2 — Containerization
When ready, the Docker setup is straightforward:

```dockerfile
# Dockerfile
FROM python:3.12-slim
RUN apt-get update && apt-get install -y chromium chromium-driver && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY . .
RUN pip install uv && uv sync
CMD ["python", "main.py", "run", "--dashboard"]
```

```yaml
# docker-compose.yml
services:
  il-job-scraper:
    build: .
    volumes:
      - ./data:/app/data        # SQLite persists across container restarts
      - ./.env:/app/.env        # Keys stay local — never in image
    restart: unless-stopped
    environment:
      - PYTHONUNBUFFERED=1
```

```bash
# Replace systemd timer with:
docker compose up -d
# APScheduler (already in deps) handles Sun/Tue/Thu 08:00 scheduling inside the container.
```

Security model unchanged — keys remain in local `.env` via volume mount, never baked into the image.

### V3 — Intelligence Layer
- **Interview Prep Agent:** Given company + role, generates likely interview questions from the job description + your background. On-demand, not scheduled.
- **Market Trend Agent:** Weekly analysis of which roles are growing/shrinking, which companies are hiring most, salary signals from job descriptions. Pure SQLite aggregation + Claude summary.
- **Glassdoor / Jobnet scrapers:** Add as drop-in board scrapers, same pattern as Greenhouse/Lever — minimal new code.
- **Web UI:** FastAPI + React dashboard (reuse DevOps Study Hub stack) for browsing, filtering, and marking jobs from a browser instead of the terminal.

---

## 19. QUICK START (after build)

```bash
# 0. Verify gh credentials (should already be set from DevOps-Study-Hub)
gh auth status

# 1. Install (repo already created and cloned by pre-flight in Section 0.3)
cd il-job-scraper && uv sync

# 2. Install Playwright browser (once)
playwright install chromium && playwright install-deps chromium

# 3. Configure
cp .env.example .env
# Required: APIFY_TOKEN, ANTHROPIC_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
# Optional: FIRECRAWL_API_KEY (leave blank to skip Firecrawl fallback)

# 4. Init DB
python main.py init

# 5. Verify Greenhouse + Lever slugs (once at setup)
python main.py verify-greenhouse
python main.py verify-lever

# 6. Verify LinkedIn search URLs return Israel results (open each in incognito first)
python main.py verify-linkedin


# 7. Test Telegram
python main.py telegram --test

# 8. Smoke test one company
python main.py run --company "monday.com" --dry-run

# 9. Full run
python main.py run --dashboard

# 10. First backup
python main.py backup

# 11. Deploy systemd timer (Sun/Tue/Thu 08:00)
# systemd/il-job-scraper.service already has igalv hardcoded — copy as-is.
# If deploying on a different machine, update igalv to your Linux username first.
sudo cp systemd/il-job-scraper.* /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now il-job-scraper.timer
sudo systemctl status il-job-scraper.timer

# Verify next scheduled run
systemctl list-timers il-job-scraper.timer
```

---

*Living spec — update this document whenever the codebase changes. Last updated: v6.28. Repo: github.com/igalhub/il-job-scraper.*
