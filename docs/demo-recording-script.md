# Kuidaore V1 demo recording script

Target length: 75–90 seconds. Use only the fictional `Tokyo · Demo` trip. Do
not open Booking Profile while recording a personal workspace.

## Before recording

1. Run `python cli.py demo-seed` and `scripts/start_kuidaore.sh`.
2. Select `Tokyo · Demo`.
3. Close unrelated tabs and notifications.
4. Confirm the green read-only demo banner is visible.

## Narration and clicks

**0:00–0:12 — Product goal**

> Kuidaore is a local-first AI agent that turns a saved Tokyo food list into a
> validated itinerary and safely gated booking workflow.

Show the Trip tab and its three-stage workflow.

**0:12–0:27 — Planning output**

> The Curator owns selection, deterministic checks enforce pins, variety, and
> budget, and the Planner validates every visit against hours and exact transit
> pairs before approval.

Scroll through the itinerary and map.

**0:27–0:43 — Booking safety**

> Booking is deliberately separated into discovery, availability inspection,
> profile staging, GO_BOOK authorization, and a final per-reservation submit.
> Ambiguous outcomes never count as booked.

Show the booking queue and fictional availability evidence. Do not click a
disabled booking action.

**0:43–1:03 — Agent Control Room**

> Every agent run records its model, prompt fingerprint, duration, and status.
> Evals test stable properties, and prompt changes are versioned and reversible.

Open Agent Control Room, show the prompt, eval suite, latest result, run history,
and prompt versions. Do not edit or run anything in the demo.

**1:03–1:18 — Reliability and privacy**

> Private profile data stays on the local machine and out of prompts and logs.
> The project includes provider contracts, local backups, a threat model, and a
> full automated test suite.

Return to Trip and finish on the demo banner.

**1:18–1:28 — Close**

> The repository includes a no-key fictional demo, while real provider and
> irreversible actions remain explicitly gated.

## Repository presentation

- Use `docs/assets/kuidaore-v1-demo.jpg` as the README hero image. The Places,
  Agent Control Room, and eval-observability screenshots provide the supporting
  walkthrough visuals.
- Export the recording at 1080p.
- Host the full video on Loom, YouTube, or a portfolio site; link it near the
  screenshot instead of committing a large video binary to Git.
