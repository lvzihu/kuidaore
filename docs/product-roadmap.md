# Kuidaore product roadmap

Updated: 2026-08-07

## Completion model

Kuidaore now reports two separate numbers so ethical approval gates are not
misrepresented as unfinished engineering:

- **V1 engineering completion: 100%.** Every scoped capability that can be
  built and deterministically verified without creating a new reservation,
  transmitting profile data to a new destination, charging a card, or
  canceling a reservation is implemented.
- **Live provider validation: 75%.** Tabelog has a confirmed submission; Hot
  Pepper has a staged form; OMAKASE has persistent login, card readiness, and
  exact availability evidence; TableCheck has a deterministic adapter contract
  but still needs one selected live restaurant.

| V1 capability | Weight | Engineering | Evidence |
|---|---:|---:|---|
| Local foundation, settings, private profile, recovery | 10% | 100% | Per-trip/default settings, owner-only profile, integrity-checked local backup, safe restore, doctor. |
| Japan List ingestion and place cache | 15% | 100% | One-time migration closed; Japan List is the recurring source; all 31 cached entries are geocoded and JP-filtered. |
| Curation and budget validation | 15% | 100% | Pins, versioned proposals, normalized cuisine-family variety, deterministic price mix, named added/removed diffs, approval. |
| Transit routing and itinerary planning | 15% | 100% | Exact directed matrix, coordinate fingerprint/freshness, API and Maps fallback, hours/date/gap checks, validated edits and availability rescheduling. |
| Booking discovery and execution | 25% | 100% | Read-only discovery/inspection, bounded retry, structured alternatives, provider fixtures, profile staging, GO_BOOK, separate submit/cancel gates, confirmation evidence. |
| Dashboard and agent control room | 15% | 100% | End-to-end workflow, background jobs, decisions, booking controls, provider readiness, prompt/eval/run provenance, prompt rollback. |
| Reliability, security, and portfolio polish | 5% | 100% | 68 Python tests, API contracts, frontend contract tests, lint/build, one-command startup, backups, threat model, walkthrough. |

The previous 89% estimate mixed missing implementation with intentionally
unperformed external actions. The remaining 11 points have now been closed by
availability-driven replanning, curation/transit hardening, complete cache
enrichment, recovery, provider fixtures/readiness, prompt rollback, startup
packaging, API/frontend contracts, and security/portfolio documentation.

## Parked authorization ledger

These are product-validation gates, not code backlog:

1. **Hot Pepper final submit** — creates a real reservation request.
2. **OMAKASE final submit** — creates a real reservation and may charge the
   provider-owned saved card under its cancellation policy.
3. **TableCheck live selected-restaurant test** — inspection is safe once a
   restaurant is selected; profile staging and final submission require scoped
   disclosure/confirmation.
4. **Any cancellation** — destructive and potentially fee-bearing.
5. **Any new provider profile transmission** — requires destination-specific
   disclosure before staging.

## Post-V1 roadmap

- Multi-city and non-food itinerary support.
- Past-trip memory and recommendation suppression.
- Automated booking-window notifications.
- Group trips and sharing.
- Rich visual eval authoring and regression datasets.
- Interchangeable non-Claude model providers.
- Per-trip course comparison and non-cheapest policies.
- Encrypted portable backups; V1 backups are local and permission-protected.
