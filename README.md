# Kuidaore (working title)

*A personal AI agent that turns a saved Tokyo food list into a booked,
day-by-day eating plan.* Full scope in [`PRP.md`](./PRP.md).

## Status

This is the **foundation** slice: project structure, data models,
config-as-data, agent prompts-as-data, and a working Google Maps
saved-list → place-cache ingestion pipeline. There is no dashboard yet
(built last, per the PRP) — everything is driven through `cli.py`.
Curator/Planner/Booker orchestration, the Budget/feasibility tools, and
Google Places/Routes enrichment are not wired up yet.

## Setup

1. Python 3.11+, Node.js (for `npx chrome-devtools-mcp`), Google Chrome
   installed, and either the `claude` CLI logged in on this machine or an
   `ANTHROPIC_API_KEY` set.
2. `python -m venv .venv && source .venv/bin/activate`
3. `pip install -e .`
4. `cp .env.example .env` — fill in `GOOGLE_MAPS_API_KEY` later when you
   get to enrichment; not needed for ingestion.
5. `python cli.py verify-models` — sanity-checks the model IDs in
   `agents/models.json` actually load.

## Reading your Google Maps saved list

The ingestion agent drives a real Chrome instance over
[chrome-devtools-mcp](https://github.com/ChromeDevTools/chrome-devtools-mcp)
so it can read your saved list logged in as you, without the app ever
touching your Google password.

Since Chrome 136, `--remote-debugging-port` is rejected against your
*default* profile (a security fix against CDP-based cookie theft — see
[Chrome for Developers](https://developer.chrome.com/blog/remote-debugging-port)).
So instead:

```bash
python cli.py new-trip --start 2026-09-10 --end 2026-09-17 --area Tokyo --staying-at "Shibuya"
python cli.py settings set-list-name "Food"   # the name of your saved list in Google Maps
scripts/launch_chrome_debug.sh                # quits Chrome, launches a debug copy
python cli.py ingest --trip-id <id-printed-above>
```

**What `launch_chrome_debug.sh` actually does, and why:** it quits Chrome,
copies your real profile to `~/.kuidaore/chrome-profile` (outside this
repo, cache directories excluded so it stays fast), and relaunches Chrome
against that copy with remote debugging enabled. The copy carries your
real cookies and saved logins so Google Maps opens already signed in.

**This copy contains your cookies and saved passwords.** Rather than let
that sit on disk between runs, it's **wipe-after-use**: `cli.py ingest`
wipes `~/.kuidaore/chrome-profile` and kills the debug Chrome process as
soon as it finishes (success or failure) via `scripts/cleanup_chrome_debug.sh`.
It only exists for the duration of one ingestion run. The future Booker
(not built yet) is expected to follow the same pattern rather than treat
this copy as reusable long-lived state.

### One-time cleanup of Starred places

Google's built-in **Starred places** is a global everything-list. Use the
resumable migration command once to build a smaller custom list containing
only food places whose detail-page address is in Japan:

```bash
scripts/launch_chrome_debug.sh
python cli.py curate-japan-list                  # read-only candidate scan
scripts/launch_chrome_debug.sh
python cli.py curate-japan-list --apply          # writes one batch of 10, then stops
python cli.py curate-japan-list --status         # no Chrome needed
```

Progress is checkpointed under `data/curation/` after every batch. The
default one-batch limit prevents another unbounded browser run. Relaunch
debug Chrome and repeat `--apply` to continue, or explicitly use
`--max-batches 0` to run all remaining batches; already-completed entries
are skipped. Once every candidate is classified successfully, the command
automatically changes `settings.list_name` to the short custom list, so
future `ingest` runs read **Japan List** rather than **Starred places**.

`--apply` is deliberately required because this command changes your real
Google Maps account. The normal `ingest` command remains read-only.

## Project layout

- `agents/*.md` — each agent's system prompt, edited as plain markdown
  (prompt is data, not code — see PRP §6). `agents/models.json` maps each
  agent to a model ID.
- `core/` — data models (`Place`, `Trip`, `Settings`) and their JSON-file
  persistence under `data/`.
- `ingestion/` — the Google Maps ingestion agent and its Chrome MCP wiring.
- `scripts/` — Chrome debug-profile launch/cleanup.
- `cli.py` — the only interface right now; stands in for the dashboard.

## Security notes

- `.env` is gitignored — never commit API keys.
- `data/` is gitignored — it's your personal trip/place data, not source.
- The ingestion agent runs with `permission_mode="bypassPermissions"`, but
  that's only safe because it's paired with `tools=[]` (disables every
  built-in Claude Code tool — Bash, Write, Edit, Task, everything) and
  `strict_mcp_config=True` (ignores this machine's other configured MCP
  servers, e.g. any unrelated ones in your Claude Desktop config). The
  agent's effective surface is two browser tools (`navigate`, `evaluate`)
  from the one MCP server explicitly passed in; the slim server's screenshot
  tool is explicitly denied —
  see `ingestion/browser_ingest.py`. `bypassPermissions` alone, without
  `tools=[]`, would leave the full built-in toolset reachable — this was
  caught on a live test run and is why both are required together, not
  bypassPermissions on its own. This combination is **not** meant to carry
  over unexamined to the future Booker, which needs its own scoped tool
  set for whatever booking-site actions it performs.
