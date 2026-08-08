# Kuidaore portfolio walkthrough

## Five-minute demonstration

1. Run `scripts/start_kuidaore.sh` and open `http://localhost:3000`.
2. Create a trip. Show the automatic Selection Version 1, pin a must-include,
   and show the named added/removed diff in the next version.
3. Approve the selection, run Planner, and show the exact transit matrix,
   feasibility checks, editable schedule, relative map, and approval gate.
4. Start Booker. Explain the separation of discovery, read-only availability
   inspection, profile staging, final submission, and cancellation.
5. Open Agent Control Room. Edit a prompt, run deterministic evals, compare the
   prompt fingerprint to operational runs, then show one-click prompt rollback.
6. Open Settings and create a local backup. Explain integrity validation,
   owner-only permissions, and the automatic pre-restore safety snapshot.

## Engineering story

- Agents propose; deterministic code validates membership, budget, hours,
  transit, party size, and confirmation evidence.
- Every material autonomous decision is logged with rationale and rollback.
- PII stays in a separate local profile and never enters model context.
- External and irreversible actions are narrower than general agent authority.
- Tests combine unit properties, provider contract fixtures, local API contract
  checks, frontend build/lint checks, and live provider evidence.

## Honest boundary

The software can be engineering-complete while live provider coverage remains
an external validation matrix. Tabelog confirmation, Hot Pepper staging, and
OMAKASE exact availability have been observed; future real submissions still
require deliberate user approval and provider-specific evidence.
