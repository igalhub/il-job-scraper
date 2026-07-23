# ADR-001: ATS Board Discovery and Sourcing Priority

**Status:** Accepted — Option C (2026-07-23)
**Date:** 2026-07-23
**Deciders:** igalhub (final call), Cowork (drafted), Claude Code (will implement whichever option is chosen)

## Context

`il-job-scraper` sources jobs for 37 `scraper: full` companies via a generic DOM-scraping strategy
(`careers_agent.py`) that heuristically extracts job cards from each company's own careers page.
This strategy has produced the large majority of this project's data-quality bugs this session
(ILS-024, 031, 035, 043, 044, 045, 046) — not because of sloppy code, but because it's inherently
fighting ~40 arbitrary, uncontrolled third-party DOM structures with one generic heuristic. Every
one of those bugs was a *precision* problem (wrong or garbled titles extracted), not a crash.

Separately, three structured-API sources exist and have been reliable all session: LinkedIn,
Greenhouse, and Lever. Today's priority order treats them as *secondary*: `linkedin > careers_page
> greenhouse > lever`. Greenhouse/Lever only get used at all if a company happens to have a
manually-discovered `greenhouse_slug`/`lever_slug` in `config/companies.yaml` — and even then, both
sources run in parallel and get merged by that priority order on URL conflict, rather than the
confirmed ATS board being treated as the authority for that company.

ILS-047 quantified how much this matters. Of the 37 `scraper: full` companies, only 6 had a known
ATS slug before today. A live probe of the other 31 (verified two ways per hit — response
`company_name` field cross-checked, and a deliberately-fake slug confirmed to 404 before trusting
any 200) found **12 more real, confirmed boards** — bringing real ATS coverage to **19 of 37 (51%)
of the roster**. The clearest single data point: **Taboola** — a company ILS-043 originally (and
wrongly) used as a "clean" example of generic scraping working — has 86 real jobs on an unused
Greenhouse board, while its generic scrape was producing 100% nav-chrome garbage. The current
architecture didn't just occasionally misfire on that company; it was completely blind to a
better source sitting one API call away.

**Constraints:**
- Solo-maintained project, small team (effectively one PM/Dev/QA loop across sessions), runs 3x/week on a
  schedule — not a high-traffic service. Runtime cost and latency budget are real but small; the
  scheduled run already completes in minutes.
- Every `scraper: full` company was configured by hand; there is no existing automated discovery
  step at company-add time.
- ILS-047's slug-matching required multiple guess variants (hyphenated, stripped, first-word-only,
  suffix-stripped) and produced some false leads along the way — company-name-to-slug mapping is
  not fully deterministic, so blind matching carries real false-positive risk (pulling a
  same-named-but-unrelated org's board) if not human-verified.
- `INSERT OR IGNORE` idempotent writes mean adding a new source for an already-tracked company is
  safe from a duplication standpoint — the risk here is precision (which data wins), not corruption.

## Decision

**Option C, accepted 2026-07-23.** Build the reusable ATS-probe CLI tool (packaging ILS-047's
verified methodology) with a mandatory human-confirmation step before any config write, and flip
source-conflict priority so a confirmed ATS board outranks `careers_page`. Split into two
sequential tickets: ILS-049 (priority-order fix — smaller, foundational, touches dedup logic so
requires a `/qa-gate`) and ILS-050 (the probe tool itself — larger, new CLI surface). ILS-048 (the
12-slug backfill) proceeds independently, already in flight.

## Options Considered

### Option A: Status quo — keep manual discovery, keep parallel sourcing, current priority order

Do nothing architecturally. Keep discovering ATS slugs one investigation-ticket at a time (as
ILS-034/041/045/047 have done), keep running generic scraping and any configured ATS board in
parallel, keep `linkedin > careers_page > greenhouse > lever` as the conflict-resolution order.

| Dimension | Assessment |
|---|---|
| Complexity | None — no change |
| Cost | Lowest short-term; highest long-term (repeated one-off investigation tickets, like this session's 7) |
| Data quality | Unchanged — generic scraping keeps producing precision bugs on the ~half of the roster that has a better source sitting unused |
| Team familiarity | Full — this is what exists today |

**Pros:** zero implementation risk, zero new code to maintain.
**Cons:** doesn't fix anything ILS-047 found; guarantees this exact investigation repeats itself
for every future company added (as ILS-041 already demonstrated); `careers_page` outranking
`greenhouse`/`lever` in the priority order is backwards given what ILS-047 showed about relative
reliability — a real, live inconsistency that persists under this option.

### Option B: Backfill known slugs only, reorder priority, no new discovery mechanism

Backfill the 12 confirmed slugs from ILS-047 (already planned as ILS-048). Additionally: invert
the conflict-resolution priority so a configured ATS board outranks `careers_page` on conflict
(`linkedin > greenhouse > lever > careers_page`), reflecting what the data actually shows about
relative reliability. No change to *discovery* — future companies still get manually investigated
one at a time, same as this session's pattern.

| Dimension | Assessment |
|---|---|
| Complexity | Low — one config backfill (already planned) + a one-line priority-order change + tests |
| Cost | Low — no new runtime probing, no new API calls per run |
| Data quality | Improves for the 19 already-known-covered companies; does nothing for future companies or the remaining 18 |
| Team familiarity | High — same shape as ILS-046 |

**Pros:** cheap, fast, immediately captures ILS-047's findings correctly; fixes the backwards
priority order with minimal risk.
**Cons:** doesn't solve the underlying pattern — every new company added (ILS-041-style) still
needs a manual investigation ticket before its real ATS status is known; the next 20-company roster
expansion recreates ILS-047 from scratch.

### Option C: Semi-automated discovery tool + ATS-authoritative sourcing (recommended)

Build a reusable probe tool (a CLI command, e.g. `python main.py probe-ats --company "<name>"` or
`--all-unconfigured`) that encodes ILS-047's exact verified methodology — multiple slug-guess
variants against Greenhouse/Lever/Ashby's public APIs, with the same two-way authenticity check
(response `company_name` cross-check + fake-slug-404 sanity check) — and prints a human-readable
report of candidate matches for review, not an automatic config write. Run it once now against the
remaining 18 unmatched companies and going forward whenever a company is added (folding it into
the existing `add-company` flow as an optional step, or as a periodic audit ticket). Once a human
confirms a match and it's added to config, that company's `careers_page` scrape is downgraded from
primary write path to a low-priority fallback (or skipped outright) — the same
inverted-priority-order change as Option B, but reached via a repeatable tool instead of one-off
manual investigation each time.

| Dimension | Assessment |
|---|---|
| Complexity | Medium — new CLI command reusing existing scraper client code, no new runtime dependency |
| Cost | Low — the probe only runs on-demand (company-add time or periodic audit), not every scheduled run; no added cost to the 3x/week production run itself |
| Data quality | Best of the three — captures ILS-047's win now, and prevents the same gap from reopening every time a company is added |
| Team familiarity | Medium — new tool, but built directly on ILS-047's already-proven, already-tested methodology; not a new approach, just packaging an existing one |
| False-positive risk | Managed — human review stays in the loop before any config write, addressing the "company-name-to-slug isn't deterministic" constraint directly |

**Pros:** turns a one-off investigation into standing infrastructure; directly prevents recurrence
(ILS-041 already showed new companies hit this gap immediately); keeps a human in the loop for the
one step (slug matching) that genuinely needs judgment; captures the priority-order fix too.
**Cons:** more upfront build than Option B; still not fully automatic (deliberately — see false-
positive risk above).

### Option D: Fully automated runtime probing, ATS-authoritative, no human review

Probe for ATS boards live during every scheduled run (or on a periodic schedule inside the
pipeline itself) and auto-promote any hit to authoritative status with no human confirmation step.

| Dimension | Assessment |
|---|---|
| Complexity | Highest — new runtime logic, new failure modes (probe timeouts, rate limits) inside the production path |
| Cost | Adds 3 extra API calls x N companies to every scheduled run, for a signal that barely changes company-to-company over time |
| Data quality | Risk of a *worse* outcome than today if a false-positive slug match silently starts pulling an unrelated org's job board into this user's results |
| Team familiarity | Low — most novel option |

**Pros:** most "automatic," no standing manual step.
**Cons:** the false-positive risk this ADR's constraints section flags is real and unmanaged here;
adds real latency/cost to every production run for a signal that doesn't change often enough to
justify checking every time; over-engineered relative to this project's actual scale (37
companies, updated occasionally, not thousands updated constantly).

## Trade-off Analysis

The real fork is between B (cheap, captures today's win, leaves the recurrence problem open) and C
(more work now, closes the recurrence problem). Given ILS-041 already demonstrated the recurrence
problem is real — 8 new companies added, several immediately needing the same kind of manual
investigation this session just did for the existing 37 — Option C's upfront cost buys a real,
recurring saving on every future roster change, not just a one-time win. Option D is rejected
outright: it trades a currently-empty risk from ILS-047's careful methodology (every hit is
verified by a person before being trusted) for at least a first version of that safety in an
runtime automated path, for marginal benefit given how infrequently companies change ATS platform.

Option C does not have to be built all at once — the probe-tool CLI command and the priority-order
change are separable, and the priority-order change (Option B's core idea) can ship immediately
regardless of which discovery approach is chosen long-term.

## Consequences

- **Easier:** future company additions (ILS-041-style rosters expansions) get real ATS status
  known before they're added, not discovered after the fact via a bug report. Data quality on
  ~half the roster improves as `careers_page` stops being trusted to win on conflict against a
  more reliable source.
- **Harder:** the probe tool itself becomes something to maintain (slug-guessing heuristics may
  need updating as ATS platforms change their conventions); the "human confirms before write"
  step means this never becomes fully hands-off, which is a deliberate trade-off, not an
  oversight.
- **To revisit:** if the roster grows significantly beyond its current ~50 companies, the
  on-demand probe tool's manual-review step could become a bottleneck — worth reassessing Option D
  (or a batched/async review flow) at that scale, not before.

## Action Items

1. [x] igalhub decides between Option B and Option C — **Option C chosen, 2026-07-23.**
2. [x] Priority-order change scoped as its own ticket — **ILS-049**, opened in `docs/TICKETS.md`
   (requires a `/qa-gate`, dedup logic). **Merged to `main`, 2026-07-23.**
3. [x] Probe-tool CLI command scoped as its own ticket — **ILS-050**, opened in `docs/TICKETS.md`.
   **Implemented** as `scrapers/ats_probe.py` / `python main.py probe-ats`, pending merge review.
4. [x] ILS-048 (the 12-slug backfill) proceeded independently — **merged to `main`, 2026-07-23.**

All four action items are now either merged or pending final review — ADR-001 closes out once
ILS-050 lands.
