# Dashboard service

This package is Kuidaore's local Python data and orchestration service. It
exposes the same file-backed trips, proposals, booking runs, evaluation results,
and agent configuration used by `cli.py` to the dashboard at
`http://localhost:3000`.

Start the complete product from the repository root:

```bash
./scripts/start_kuidaore.sh
```

The service listens only on localhost by default. Private trip data remains in
the ignored `data/` directory and is never bundled into the dashboard build.
