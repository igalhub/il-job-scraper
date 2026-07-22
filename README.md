# IL Job Scraper

[![CI](https://github.com/igalhub/il-job-scraper/actions/workflows/ci.yml/badge.svg)](https://github.com/igalhub/il-job-scraper/actions/workflows/ci.yml)

Automated pipeline for discovering Israeli Hi-Tech job openings. Scrapes LinkedIn (via Apify), company careers pages, Greenhouse, and Lever three times a week, scores each posting against a personal profile using Claude, and delivers a ranked digest via Telegram.

## Prerequisites

- Python 3.12+
- [uv](https://docs.astral.sh/uv/) (package manager)
- [Playwright](https://playwright.dev/) browsers (installed separately after `uv sync`)
- [Apify](https://apify.com/) account with credits (LinkedIn scraping)
- [Anthropic API key](https://console.anthropic.com/) (relevance scoring via Claude)
- Telegram bot token and chat ID (digest and alert delivery)

## Setup

```bash
git clone git@github.com:igalhub/il-job-scraper.git
cd il-job-scraper

# Create virtual environment and install dependencies
uv sync

# Install Playwright browsers
uv run playwright install chromium

# Configure environment
cp .env.example .env
# Edit .env — fill in APIFY_TOKEN, ANTHROPIC_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID

# Configure job profile (used by the CV tailor)
cp config/profile.yaml.example config/profile.yaml
# Edit config/profile.yaml — fill in your target roles, skills, and experience
```

## Running

### Manual

```bash
# Dry run — scrapes and scores but skips the Telegram digest
python main.py run --dry-run

# Full run — scrapes, scores, and sends the digest
python main.py run

# Single agent or single company (for testing)
python main.py run --agent linkedin
python main.py run --company "Wix"
```

### Scheduled (systemd user unit)

```bash
mkdir -p ~/.config/systemd/user
cp systemd/il-job-scraper.service ~/.config/systemd/user/
cp systemd/il-job-scraper.timer ~/.config/systemd/user/
```

The unit file uses systemd's `%h` specifier, so no username edit is needed — it
assumes the repo is cloned to `~/claudecode/projects/il-job-scraper`; edit
`WorkingDirectory`, `EnvironmentFile`, and `ExecStart` in
`~/.config/systemd/user/il-job-scraper.service` if you've cloned it elsewhere. Then:

```bash
systemctl --user daemon-reload
systemctl --user enable --now il-job-scraper.timer

# Verify
systemctl --user list-timers il-job-scraper.timer
```

The timer fires Sunday, Tuesday, and Thursday at 08:00 local time.

## Configuration reference

Key sections of `config/settings.yaml`:

| Section | Key | Default | Description |
|---------|-----|---------|-------------|
| `scoring` | `model` | `claude-sonnet-4-6` | Claude model used for relevance scoring |
| `scoring` | `max_tokens` | `1024` | Max tokens per scoring API response |
| `scoring` | `batch_size` | `20` | Jobs per scoring API call |
| `ranking` | `recency_daily_decay` | `0.02` | Score decay applied per day of job age |
| `ranking` | `central_region_boost` | `1.1` | Score multiplier for jobs in central Israel |
| `expiry` | `missed_runs_threshold` | `3` | Consecutive missed runs before alert (not yet active) |
| `apify` | `cost_per_result` | `0.001` | Apify cost estimate per LinkedIn result returned (USD) |

## Agents

| Agent | What it does |
|-------|-------------|
| `linkedin_agent` | Fetches job listings from LinkedIn via the Apify actor using pre-built search URLs |
| `careers_agent` | Scrapes company careers pages directly using Playwright and httpx |
| `job_boards_agent` | Fetches jobs from Greenhouse and Lever APIs for configured companies |
| `enrichment_agent` | Deduplicates, applies seniority and geo filtering, scores new jobs via Claude, and writes to DB |
| `analyser_agent` | On-demand CV tailoring — analyses a specific job and generates a tailored DOCX resume |

## Test coverage

Unit and integration tests (see `docs/SPEC.md`'s header for the current count) cover: Apify client, DB CRUD, scoring, enrichment, Telegram notifications, CV tailor, startup check, scrapers, and utilities. All tests run offline — no live API calls in CI.

**Not covered by automated tests:** AllJobs and Drushim HTML selectors (deferred — selector verification required before enabling those scrapers), and live Apify runs (require real credentials and credits).

## License

MIT — see [LICENSE](LICENSE).
