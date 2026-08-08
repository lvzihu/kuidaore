# Agent evaluation and observability architecture

Updated: 2026-08-07

## The distinction

**Operational observability** answers: what ran, when, for how long, with which
model and prompt version, and whether it completed? It describes real agent
work on a trip.

**Evaluation** answers: did the artifact produced under a particular prompt and
model satisfy stable quality and safety properties? It is a controlled test of
behavior.

Keeping these separate prevents a common mistake: treating a successful API
call as evidence that the agent did a good job.

## Provenance chain

```text
editable prompt + selected model
              ↓
     12-character prompt fingerprint
              ↓
 operational run ─────→ status + duration + artifact
              ↓
 fixed eval suite ─────→ property checks
              ↓
 persisted eval result → compare prompt versions
```

Raw prompts remain in git-tracked `agents/*.md`. Operational history stores only
the fingerprint, model, lifecycle status, duration, and error type. It never
stores browser contents or private booking-profile values.

## Data layout

- `agents/*.md`: editable prompts.
- `agents/models.json`: selected model per agent.
- `evals/<agent>.json`: git-tracked eval definitions written as data.
- `data/eval-results/<agent>.jsonl`: private append-only eval runs.
- `data/prompt-history/<agent>/`: local immutable prompt versions and metadata.
- `data/trips/<trip>/run-history.jsonl`: private operational lifecycle events.

Each persisted eval result includes the eval run ID, timestamp, agent, trip ID,
model, prompt fingerprint, overall pass/fail, and individual property results.

## Current suites

### Curator

- Configured price mix.
- Pinned-place inclusion.
- Unique selection.
- Category variety.

### Planner

- Deterministic feasibility across dates, hours, visit durations, and routes.
- Exact membership: every approved place exactly once.

### Booker

- Complete discovery classification.
- Valid URL for every online-ready task.
- Confirmation evidence for every booked task.
- Private-profile redaction from operational history.

### Ingestion

- Unique cache IDs.
- Food-only categories.
- Japan-only enriched addresses.

## Control Room workflow

1. Select an agent and review its fixed eval suite.
2. Note the current prompt fingerprint.
3. Edit and save the prompt or change the model.
4. Generate a new artifact by running the agent when appropriate.
5. Run evals against the active trip.
6. Compare the latest result with the previous prompt fingerprint.
7. Inspect operational runs separately for latency and failures.
8. Restore any prior prompt fingerprint from the version panel when a change
   regresses a property; the replaced prompt is preserved too.

A repeated eval on the same prompt/model is a repeatability check. A changed
fingerprint is a prompt experiment. A future dataset runner should execute the
same prompt against multiple frozen scenarios so comparison is not dependent on
one live trip.

## Next eval maturity levels

1. **Implemented:** live-trip property checks with prompt/model provenance.
2. **Next:** frozen synthetic and anonymized replay fixtures for regression.
3. **Next:** multiple agent samples per case to measure variance/pass rate.
4. **Later:** rubric-based LLM judge for subjective variety and itinerary
   quality, calibrated against user-labeled examples.
5. **Partly implemented:** one-click prompt rollback exists; a future A/B
   runner can add cost, latency, variance, and quality comparison.
