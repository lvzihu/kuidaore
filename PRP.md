# PRP — Kuidaore V1
### *A personal AI agent that turns your saved Tokyo food list into a booked, day-by-day eating plan.*

> **Product name:** *Kuidaore* (食い倒れ — Osaka slang for "eat till you drop").
> **Status:** v1 scope, personal tool. No accounts, no multi-user, Tokyo-only.
> **Build target:** local app on your Mac, built in **Claude Code** using the **Claude Agent SDK**. *Not* Lovable — this must drive your own browser, which a hosted app can't do.

---

## 1. One-sentence idea

An AI agent that reads your Google Maps saved food list, proposes a varied, budget-shaped, geographically-sane eating itinerary for your Tokyo trip dates, and books the reservations for you across Tabelog / OMAKASE / restaurant sites — with you approving the plan but not doing the booking.

## 2. The problem (why this exists)

You save restaurants to Google Maps constantly (from shows, recommendations), and every trip the same thing happens: the list is a messy pile, each place has its own hours/days, Japan's reservations are scattered across many sites (no OpenTable-for-everything), and lots require booking weeks ahead. So you either never get around to planning them in, or remember them *while in Tokyo* — too late to book. **The saved list goes to waste.** This tool exists to make sure it doesn't.

## 3. Target audience

You (personal power-tool). Single user. No auth, no accounts, no sharing. Doubles as a portfolio piece for the AI-agents phase of your coding track — real commits, documented, presentable.

## 4. User journey

1. **Start a trip.** Open the dashboard, enter: trip dates, area (Tokyo v1), where you're staying, and the **price-mix** you want (see Budget below).
2. **Read the list (once per trip).** The agent drives your Chrome to read your Google Maps saved food list and caches it locally. Runs once; cached after.
3. **Pin must-includes.** You browse the cached list and lock specific places ("definitely include A and B"). The remaining slots stay flexible.
4. **Curate.** The Curator proposes a set (e.g. 5 places) that honors your pins, fills the rest for variety, and matches your price-mix.
5. **Approve / refine.** You react in the dashboard — "no, swap this," "give me something different" — and it re-proposes. Human gate #1.
6. **Sequence & sanity-check.** The Planner arranges the picks across your days, respecting opening hours + travel time, and **reschedules to fix conflicts** (not just flags them).
7. **Book.** You say "go book." The Booker drives your browser across each site and completes the reservations — riding your existing logins, using browser autofill for payment. It doesn't hand booking back to you unless a site hard-blocks it (captcha / phone verification).
8. **Manage.** Bookings are visible on the dashboard; you can tell it to **cancel** one if plans change.

### How it talks to you (output surfaces)

- **The dashboard is home base** — the proposed itinerary, each agent's live status + logs, approval prompts ("swap this one?"), booking confirmations, and both human gates all surface here.
- **The browser is a second, live channel** — because the Booker drives your real Chrome, you *watch* tabs open and forms fill on Tabelog/OMAKASE in real time.
- **v1 assumes you're present** at your Mac while it runs — no push/email notifications. Notify-while-away is a future add (see §9).

## 5. Core features (v1)

- **Read-once Google Maps list ingestion** via browser automation → local place-cache (JSON or SQLite).
- **Pin must-includes** step before curation.
- **Price-mix budgeting** — not a single number. You define a *distribution* per trip using Google's price level, e.g. "5 places: 1 splurge (>¥10k), 2 cheap (<¥2k), 2 flexible." The Curator selects against it.
- **Variety curation** — balanced across food categories (ramen / dessert / izakaya / fine dining, etc.). Food & drink only in v1 — no sightseeing (you handle that yourself).
- **Conflict-fixing itinerary planner** — travel time + opening hours, auto-reschedules.
- **Auto-booking** across Tabelog / OMAKASE / restaurant sites via your browser sessions.
- **Cancellation** on request.
- **Observability dashboard** — see what each agent is doing, live.
- **In-dashboard settings panel, nothing hardcoded** — budget tiers, taste/preferences, and pace are all configured *visually in the dashboard*, not in a file you edit by hand. Config lives behind a Settings screen; the code reads from it. Easy to use, no file-diving.
- **Agent Control Room** — edit each agent's prompt and run its evals from the dashboard (prompts + evals stored as data, not hardcoded). See "Managing the agents over time" below.

## 6. Agent architecture

You talk to an **Orchestrator**, which owns the dashboard and coordinates:

| Role | Type | Owns |
|---|---|---|
| **Curator** | reasoning agent | *What* to visit — picks from your list, honors pins, matches price-mix, ensures variety. Sole owner of place-selection. |
| **Planner / Router** | reasoning agent | *When & in what order* — sequences across days, reschedules to fix conflicts. Moves things; never adds/drops places. |
| **Booker** | reasoning agent | Executes bookings in the browser; adapts to each site's messy forms; pauses only on hard blocks. |
| **Budget** | deterministic tool | Checks the plan against your price-mix; if it trips, kicks selection back to the **Curator** (no tug-of-war — one agent owns places). |
| **Maps / feasibility** | deterministic tool | Travel-time + opening-hours data the Planner reasons over. Can't hallucinate the math. |

**Design principle:** only *judgment* work is an agent. Arithmetic (budget sums) and lookups (travel time) are tools, so they're cheap, fast, and can't drift.

**Human-in-the-loop gates:** (1) approve the itinerary, (2) say "go book." Everything else is automatic.

### Managing the agents over time — the "Agent Control Room"

Core principle: **an agent's prompt is data, not code.** Each agent's instructions live *outside* the Python, as editable files the app loads at runtime — so changing behavior never means editing code. This is baked in from v1 even though the polished editor comes later; retrofitting it later is painful.

The dashboard includes an **Agent Control Room** — one screen per agent (Curator / Planner / Booker), each with three tabs:

- **Instructions** — edit that agent's prompt in a text box. Saved to a versioned file (`agents/curator.md`, etc.).
- **Model** — a per-agent dropdown to pick which model that agent runs on (defaults to a Claude model; stored as config, not hardcoded). Per-agent because demands differ — the Booker may want the strongest model for messy web pages; Curator/Planner can run lighter/cheaper to save tokens. *Boundary:* swapping within the Claude family (Opus/Sonnet/Haiku) is a trivial dropdown since the Agent SDK is Claude-native; a non-Claude model (GPT/Gemini) would need a separate adapter, not just config.
- **Evals** — your test scenarios + a **Run** button + pass/fail results.
- **Run history** — what the agent did last time (the observability requirement, per-agent).

Edits save to markdown/JSON files behind the scenes, so it's **both** user-friendly (you never open a file) **and** git-tracked (full history, portfolio-friendly).

**How evals work here** (agents are non-deterministic, so you can't assert exact output — you assert on *properties*):

- Property checks in plain code — "did the picks contain 1 splurge + 2 cheap?", "were my pinned places included?", "did the Planner leave any impossible gaps?"
- **LLM-as-judge** for fuzzy qualities — "was the selection well-varied / interesting?" graded by a model against a rubric you write.
- An eval suite is a folder of these scenarios. Loop: change a prompt → run evals → see pass/fail → keep or revert. This is your coding track's *testing* phase applied to agents.

**v1 scope for this:** prompts editable in the dashboard + evals as a simple runnable list. Do **not** build a fancy eval-authoring UI in v1 (rabbit hole) — but store prompts and evals as data from day one so it's all there to grow into.

## 7. Suggested stack

- **Build environment:** Claude Code.
- **Agent framework:** Claude Agent SDK (Python or TypeScript) — orchestrator + sub-agents + tools maps 1:1 to this design.
- **Browser control:** Claude in Chrome (MCP) or Playwright, for reading the list and booking.
- **Data / place-cache:** local JSON (start) or SQLite (if it grows). One cache per trip.
- **Config:** a **Settings screen in the dashboard** (not a hand-edited file) for budget tiers, taste, pace — persisted to local storage/JSON behind the scenes, but always edited through the UI.
- **Model selection:** per-agent, defined in the Agent Control Room (default Claude; swappable within the Claude family). Stored as config, not hardcoded.
- **Google access — two different things, only one is "built in":**
  - *Reading your saved list* → **browser automation** (Claude in Chrome riding your logged-in session). No Google API, no key. Built in via the browser tool.
  - *Hours / price / travel-time enrichment* → **Google Places + Routes API**. NOT automatic — one-time setup: create a Google Cloud project, enable the APIs, get a key, put it in the gitignored `.env`. Free tier, then paid.
- **Dashboard:** a small local web page (plain HTML/JS or Next.js). Build last.

**Security (your privacy/security learning phase, made real):**
- Booker **rides your existing Chrome logins** — never stores site passwords.
- Payment via **Chrome autofill** — your card lives in the browser, *not* in the app or repo.
- All API keys in a **gitignored `.env`** — never committed. (Leaking a key in git history = the #1 rookie mistake to avoid.)

## 8. Design / vibe

**Clean Japanese aesthetic** — calm, spacious, uncluttered; an interior-design feel over an "app dashboard" feel. Inspired by the **Andaz Tokyo** interior (Tony Chi's warm residential Japanese palette — natural woods, washi paper, muted ink and earth tones, brass warmth) paired with **Tokyo Tower's white + international orange** as the signature accent.

Starting palette (tune against real Andaz photos + Tokyo Tower):

| Role | Color | Hex |
|---|---|---|
| Background / paper | Warm washi cream | `#F1EBDD` |
| Surface / card | Clean white (Tokyo Tower) | `#FBFAF6` |
| Structure / text | Ink charcoal | `#2B2622` |
| Warmth / borders | Natural wood brown | `#7A5C3E` |
| Muted accent | Andaz earth-taupe | `#A8977C` |
| Primary accent | Tokyo Tower international orange | `#E8542A` |

Keep white and wood as the base; use the international orange sparingly and deliberately for primary actions and "attention" states (e.g. an urgent booking window).

Layout: your places on a **map + itinerary timeline**, with agents shown as calm status rows you can watch (observability) — not a noisy mission-control readout. Quiet, tactile, confident.

## 9. Future features (post-v1)

- Multi-city (Tokyo → Kyoto → Osaka).
- Sightseeing / non-food places.
- Past-trip memory — stop re-suggesting places you've already done.
- Hotels / flights (there are connectors like Otto Travel for this).
- Proactive booking-window alerts (the "book this 30 days out" nudge you deferred).
- Group trips / sharing.
- Full **eval-authoring UI** in the Agent Control Room (v1 keeps evals a simple runnable list; the rich editor is future).
- Prompt version history / one-click revert in the Control Room.
- Per-trip reservation course preferences and dashboard course comparison;
  v1 automatically selects the cheapest valid course and reports it before
  submission.

---

*Generated as a scoping PRP for the coding-ai portfolio. Next step: open this in Claude Code and scaffold the Agent SDK project + place-cache first, dashboard last.*
