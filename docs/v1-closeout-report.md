# Kuidaore V1 closeout report

Date: 2026-08-07

## Outcome

All V1 work that does not itself create, modify, charge, or cancel an external
reservation is implemented and verified. The local dashboard is running at
`http://localhost:3000`.

## Work completed in the 89% → 100% engineering pass

- Provider availability now retains alternative date/time and party-size
  ranges, booking-window ends, and next-release evidence.
- Choosing an observed alternative revalidates dates, hours, visit duration,
  and transit, archives the stale Booker run, revokes GO_BOOK, versions the
  Planner schedule, and requires approval again.
- Curator evals normalize cuisine families; selection versions show named
  additions and removals.
- Route caches require the exact directed pair set and coordinate fingerprint;
  negative/missing durations fail closed.
- All 31 current Japan List cache entries are JP-filtered and geocoded. Missing
  price/hours on five entries reflects absent provider data, not failed lookup.
- Read-only Booker discovery/inspection retries once after invalid/transient
  output without changing form state.
- Provider fixtures cover Tabelog, Hot Pepper, OMAKASE, and TableCheck field
  contracts. Provider readiness stores only booleans and timestamps.
- Agent prompts have immutable local versions and one-click rollback. Eval
  results and operational runs remain linked by prompt fingerprint.
- Local backups use manifests, SHA-256 integrity checks, traversal protection,
  mode `0600`, and a pre-restore safety backup.
- `scripts/doctor.sh` and `scripts/start_kuidaore.sh` provide a verified
  one-command local startup.
- Threat model, product roadmap, provider matrix, and portfolio walkthrough are
  current.

## Decisions and rollback notes

| Decision | Why | Reversal |
|---|---|---|
| Treat ethical external actions as a separate validation axis | Avoid calling intentionally unperformed submissions “unfinished code” | Resume each item from the authorization ledger after explicit approval |
| Keep backups local and permission-protected, not portable/encrypted | Delivers recovery without inventing a key-management workflow | Delete the local ZIP or replace with encrypted export post-V1 |
| Store provider readiness, never credentials | Session state is useful; passwords/cards do not belong in Kuidaore | Toggle readiness off; provider data remains provider-owned |
| Restored Planner versions always become proposed | Old itinerary approval and GO_BOOK authority must not revive together | Review and approve, then create a fresh Booker run |
| Retry only read-only discovery/inspection, at most once | Recovers transient model/provider output without duplicating writes | Remove bounded retry; prepared queue remains unchanged on failure |
| Keep cheapest-course policy for V1 | Previously chosen product rule and deterministic behavior | Add per-trip course policy after V1 |

## Verification evidence

- 68 Python unit/API/provider-contract tests pass.
- Frontend lint, production build, and 3 workflow/observability/recovery
  contract tests pass.
- A clean clone installs and seeds the fictional demo successfully; the
  production-only npm audit reports zero findings.
- Dependency doctor passes.
- One-command launcher starts both services and passes local health checks.
- Live browser inspection found all new panels and zero console warnings/errors.
- No saved booking-profile values appear outside gitignored `data/`.
- Recoverable closeout backup: `kuidaore-20260808T000333Z-v1-closeout.zip`.

## Parked external actions

- Submit the staged Hot Pepper request.
- Submit an OMAKASE reservation with the provider-owned saved card.
- Select and validate one real TableCheck restaurant; staging/submission gates
  remain separate.
- Cancel any confirmed reservation.
- Stage profile data to any newly encountered provider.

Every parked item requires a narrow destination/action disclosure at the time
it is resumed. No parked item blocks local planning, evaluation, observability,
backup, or dashboard use.
