# Kuidaore V1

Kuidaore is a local-first AI agent that turns a personal Google Maps food list
into a validated Tokyo itinerary and a safely gated booking workflow.

![Kuidaore V1 fictional demo dashboard](docs/assets/kuidaore-v1-demo.jpg)

## What it demonstrates

- Multi-agent workflow: Ingestion → Curator → Planner → Booker.
- Deterministic validation for pins, budget mix, cuisine variety, opening
  hours, exact transit pairs, party size, and confirmation evidence.
- Human approval before selection, itinerary, profile transmission, final
  reservation submission, or cancellation.
- Agent observability linking each operational run and eval result to a model
  and prompt fingerprint.
- Versioned prompts and plans with rollback instead of silent replacement.
- Local-only profile storage, integrity-checked backups, and recoverable state.

## V1 walkthrough

### Selection versions and must-includes

The Places workspace turns the cached Japan List into a reviewable selection.
Pins are hard constraints, while each refinement creates a new version instead
of silently replacing the prior proposal.

![Kuidaore fictional demo Places workspace](docs/assets/kuidaore-v1-places.jpg)

### Agent instructions, evals, and operational evidence

The Agent Control Room connects editable instructions and model choice to eval
properties, prompt fingerprints, operational runs, and reversible prompt
history.

![Kuidaore Agent Control Room prompt editor](docs/assets/kuidaore-v1-agent-control-room.jpg)

![Kuidaore prompt-linked eval and observability evidence](docs/assets/kuidaore-v1-evals-observability.jpg)

## Try the read-only demo

Requirements: macOS, Python 3.11+, Node.js 22.13+, and npm. The fictional demo
does not need API keys, provider accounts, Google Maps, or Claude login.

```bash
git clone https://github.com/lvzihu/kuidaore.git
cd kuidaore
scripts/setup_kuidaore.sh
scripts/start_kuidaore.sh
```

Open [http://localhost:3000](http://localhost:3000). Keep the launcher Terminal
open while using the dashboard; `Control-C` stops both local services.

The seeded `Tokyo · Demo` trip uses fictional restaurants, synthetic transit
times, an empty contact profile, and `example.com` as its only reservation URL.
The dashboard and API both block demo-trip mutations and all model, Google, and
reservation-provider actions for that trip.

## Use it with your own trip

The real workflow is intentionally more involved because it operates on your
accounts and can eventually create reservations.

1. Run the setup script above.
2. Copy `.env.example` to `.env`.
3. Sign into the local `claude` CLI or configure `ANTHROPIC_API_KEY`.
4. Configure `GOOGLE_MAPS_API_KEY` for Places and Routes enrichment.
5. Sign into Google Maps and reservation providers in Chrome.
6. Start Kuidaore, create a trip, and explicitly approve each disclosed
   browser/provider action.

The recurring saved-list source is **Japan List**. The original Starred Places
migration remains only as a resumable maintenance command.

## Workflow and safety model

```mermaid
flowchart LR
    A["Japan List"] --> B["Ingestion cache"]
    B --> C["Curator proposal"]
    C --> D{"Approve selection"}
    D --> E["Transit + Planner"]
    E --> F{"Approve itinerary"}
    F --> G["Booker discovery"]
    G --> H{"Share profile / GO_BOOK"}
    H --> I{"Submit one reservation"}
```

Agents propose; deterministic code validates. A successful model response is
never treated as sufficient evidence by itself. Booking is split into distinct
steps:

1. Read-only reservation-path discovery.
2. Read-only availability and field inspection.
3. Profile staging after destination-specific disclosure.
4. `GO_BOOK` authorization for the reviewed itinerary.
5. Separate confirmation for each final submission.
6. Confirmation-reference capture; ambiguity becomes `needs_user`.
7. Separate destructive confirmation for cancellation.

For V1, the Booker chooses the cheapest valid course when a course is required.
It never invents profile details, phone numbers, availability, or booking
confirmation.

## Agent Control Room and evals

The dashboard lets you inspect and edit each agent's prompt/model, run fixed
property evals, compare results by prompt fingerprint, review operational
latency/status, and restore a prior prompt version.

Current deterministic suites cover:

- Curator price mix, must-includes, uniqueness, and cuisine-family variety.
- Planner exact membership, hours, dates, durations, and transit feasibility.
- Booker classification, reservation URLs, confirmation evidence, and PII
  redaction.
- Ingestion unique IDs, food-only filtering, and Japan coordinate bounds.

See [eval architecture](docs/evals-and-observability.md) and the
[V1 product roadmap](docs/product-roadmap.md).

## Local data and recovery

Private state lives under gitignored `data/`. Profile files and backups are
owner-readable only. The dashboard Settings tab can create and restore a local
backup; every restore first creates a safety backup.

```bash
python cli.py backup create --label manual
python cli.py backup list
python cli.py backup restore <filename.zip> --confirm RESTORE_LOCAL_BACKUP
```

Backups contain private profile/trip data but never `.env`. They are local and
permission-protected, not encrypted portable exports.

## Development and verification

```bash
.venv/bin/python -m unittest discover -s tests -v
npm --prefix dashboard-ui run lint
npm --prefix dashboard-ui test
scripts/doctor.sh
```

The V1 suite includes Python unit/API/provider-contract tests, frontend
workflow contracts, lint, a production build, a dependency doctor, and live
localhost smoke checks.

## Project layout

- `agents/` — editable agent instructions and model configuration.
- `core/` — domain models, validation, state, backups, and orchestration.
- `dashboard/` — loopback-only Starlette API.
- `dashboard-ui/` — local React dashboard.
- `ingestion/` and `enrichment/` — Google Maps/Places/Routes adapters.
- `evals/` — version-controlled eval definitions.
- `tests/fixtures/providers/` — sanitized provider field contracts.
- `scripts/` — setup, startup, diagnostics, and temporary Chrome profile tools.
- `docs/` — roadmap, threat model, provider matrix, demo script, and walkthrough.

## Security boundary

- The private API binds only to `127.0.0.1` with narrow CORS origins.
- `.env`, `data/`, temporary browser profiles, logs, and backups are not
  committed.
- Raw contact values never enter agent prompts or run history.
- Passwords, OTPs, card numbers, and CVCs remain provider/Chrome-owned.
- Temporary Chrome profile copies are wiped after ingestion or booking work.
- Providers whose terms prohibit proxy booking are forced to manual handoff.

Read the complete [threat model](docs/threat-model.md) before extending browser
permissions or adding a provider adapter.

## V1 scope and limitations

Tabelog has confirmed-submission evidence, Hot Pepper has staging evidence,
OMAKASE has authenticated exact-availability evidence, and TableCheck has a
sanitized adapter contract. Real submissions, profile transmission to a new
provider, payment-bearing actions, and cancellations remain deliberately gated.

Kuidaore is a personal research/portfolio project, not a hosted booking service.
Users are responsible for provider terms, reservation details, cancellation
policies, fees, and all final external actions.

## Documentation

- [Product requirements](PRP.md)
- [V1 closeout report](docs/v1-closeout-report.md)
- [Provider readiness](docs/provider-readiness.md)
- [Threat model](docs/threat-model.md)
- [Portfolio walkthrough](docs/portfolio-walkthrough.md)
- [Demo recording script](docs/demo-recording-script.md)

## License

MIT — see [LICENSE](LICENSE).
