# Kuidaore V1 threat model

Updated: 2026-08-07

## Assets and trust boundaries

- Private assets: booking contact profile, provider sessions in Chrome, payment
  methods held by providers, API keys in `.env`, and reservation confirmations.
- Local app boundary: dashboard API binds only to `127.0.0.1`; the browser UI
  may read profile values only through the dedicated editor endpoint.
- Model boundary: prompts receive restaurant/trip facts, never raw contact
  profile values, passwords, payment-card details, or verification codes.
- Provider boundary: contact data is sent only after a per-provider staging
  disclosure. Final reservation submission and cancellation each require their
  own explicit confirmation.

## Primary risks and controls

| Risk | Control | Verification |
|---|---|---|
| Another machine reaches the private API | Loopback-only binding and narrow CORS origins | startup code and API contract tests |
| PII leaks through prompts or logs | local form adapter; redacted status; lifecycle-only run history | profile/redaction tests |
| A stale itinerary is booked | changing an inspected slot archives the booking run and revokes authority | reschedule/reapproval test |
| Incomplete transit matrix is accepted | exact directed-pair and coordinate-fingerprint validation | route matrix tests |
| An irreversible action happens implicitly | distinct confirmation strings for submit, cancel, list access, and restore | API gate tests |
| A backup exposes private data | local-only ZIP, mode `0600`, explicit warning, no `.env` | backup tests |
| A corrupt/malicious backup writes outside data | manifest hashes and traversal rejection | restore validator |
| Provider credentials are copied into Kuidaore | readiness store contains booleans/timestamp only | provider-state tests |
| Provider policy prohibits proxy booking | narrow evidence-based manual-only policy | provider policy test |

## Accepted V1 limitations

- Local backups are permission-protected, not encrypted. Full-disk encryption
  (FileVault) should be enabled on the Mac. Password-protected portable exports
  are a future enhancement.
- Provider HTML and behavior can change without notice. The Booker fails closed
  on ambiguous controls or missing confirmation evidence.
- Live availability and booking correctness cannot be fully proven offline.
  Provider-specific submissions remain intentionally gated and auditable.
- `npm audit --omit=dev` reports zero production dependency findings. The full
  development-tool audit retains two high-severity `image-size` advisories
  inherited through Vinext; no compatible fixed Vinext release exists as of
  this update. Kuidaore has no image upload or untrusted-image parsing path,
  remains loopback-only, and should adopt the fixed Vinext release when one is
  available.
