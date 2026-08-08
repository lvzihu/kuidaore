# Autonomous build report — 2026-08-07

## Work completed

- Added an in-process background-job registry for long-running local actions.
- Added deduplication so repeated clicks cannot start two Curator or Planner
  runs for the same trip at once.
- Added job endpoints for Curator, Planner, and the disclosed Google Maps route
  fallback.
- Changed the dashboard to poll job state and show a live activity indicator.
- Kept the Google Maps fallback behind its explicit location-sharing prompt.
- Added a full booking-review section with all discovered tasks, methods,
  dates, times, and statuses.
- Added the visible second human gate. `Authorize Go Book` records permission
  only after a confirmation prompt; it does not submit a reservation.
- Added recent agent activity and latest material decisions to the trip page.
- Added automated tests for job completion and duplicate-run suppression.
- Updated the roadmap and completion estimates.
- Connected the provider-neutral booking lifecycle to the dashboard: inspect
  availability, stage the form, submit one reservation, and capture evidence.
- Added a separate destructive confirmation and evidence requirement for
  cancellation of confirmed online reservations.
- Added support for a-la-carte reservation forms where no priced course exists;
  the cheapest priced course remains the default when courses are offered.
- Captured provider management URLs after successful submission so confirmed
  reservations can be managed later.
- Added a disclosed dashboard action to refresh the configured Google Maps
  saved list in controlled Chrome.
- Fixed re-ingestion so refreshed source records cannot erase existing pins,
  addresses, prices, hours, or coordinates.
- Added a relative itinerary map with numbered stops and direct Google Maps
  links, using already-enriched local coordinates without an additional map
  data request.
- Added pre-approval schedule editing. Every edit is revalidated against exact
  selection membership, trip dates, hours, visit duration, and transit gaps;
  editing locks once itinerary approval or booking preparation begins.
- Added a visible Starred Places → Japan List completeness workflow: read-only
  full scan, persisted candidate counts, checkpointed batches of ten, and
  separate disclosure for Google Maps writes. The controls were live-tested;
  neither external action was run.
- Bound every transit matrix to the selected place IDs and coordinates with a
  seven-day timestamp. Planner and browser fallback now reject or replace a
  stale matrix instead of reusing it after a place or coordinate changes.

## Decisions made

1. **Use in-memory jobs for V1.** The app is single-user and local. Persisted
   job orchestration would add database and recovery complexity before it is
   justified. Agent outputs remain persisted, so completed work survives a
   dashboard restart even though the transient progress indicator does not.
   Reversal: replace `dashboard/jobs.py` with a SQLite-backed queue without
   changing the UI contract.
2. **Do not automate booking discovery during unattended work.** Discovery
   opens external reservation sites and discloses trip details. Code and UI can
   prepare the action, but the user should initiate it after seeing the scope.
3. **Do not expose one-click bulk submission.** The existing `GO_BOOK` gate is
   retained, and each final submission remains a separate controlled action.
4. **Score completion by verified user capability.** Partially implemented
   internals receive partial credit; future ideas do not inflate V1 progress.
5. **Prioritize reliability over map decoration.** Preventing frozen/duplicate
   agent runs and clarifying the booking gate has higher immediate value than
   adding the planned map visualization.
6. **Keep booking authorization granular.** Read-only inspection, profile
   transmission, final submission, and cancellation each have a different
   confirmation token and user-facing disclosure. Authorization for one step
   never silently authorizes the next.
7. **Treat a-la-carte as a valid booking path.** “No course found” is not an
   error. The Booker selects the cheapest course when one exists and otherwise
   stages the reservation without inventing a course.

## Verification

- Python: 41 tests pass.
- Python compile check passes.
- Frontend ESLint passes.
- Frontend production build passes.
- `git diff --check` passes.
- A fresh live-dashboard reload shows the booking queue and per-place
  inspection control with no `failed to fetch` message and no new console error.

## Remaining externally gated checks

- Inspect the current Hot Pepper slot. This sends that restaurant, date, time,
  and party size to Hot Pepper but does not send the private profile.
- Stage the Hot Pepper form after reviewing availability. This sends the saved
  booking profile but does not submit.
- Submit only after reviewing the staged form and exact price/course.
- Validate Tabelog, OMAKASE, and a restaurant-native provider when an approved
  itinerary actually produces those providers.
- Test cancellation only against a reservation the user explicitly selects;
  no test reservation is created solely to exercise cancellation.
