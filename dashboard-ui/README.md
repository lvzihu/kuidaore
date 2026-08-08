# Kuidaore dashboard

This is the local control room for Kuidaore. It presents trip inputs, curated
places, itinerary proposals, booking approvals, run history, agent instructions,
and evaluation results from the Python service in `../dashboard`.

For normal use, start both halves from the repository root:

```bash
./scripts/start_kuidaore.sh
```

For dashboard development only:

```bash
npm ci
npm run dev
npm run lint
npm test
```

The V1 interface is designed for local use. The retained Vinext/Cloudflare
adapter is build infrastructure; it is not required to publish or use Kuidaore
as a public website.
