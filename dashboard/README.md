# Dashboard

Not built yet — per the PRP, this is deliberately last. Everything up to
this point (settings, trips, place-cache, ingestion) is reachable through
`cli.py` in the repo root so the rest of the system can be exercised and
tested before any UI exists.

When this gets built: a small local web page reading/writing the same
`data/` files and `agents/` prompt files `cli.py` already uses — no new
storage layer, just a UI on top of what's there.
