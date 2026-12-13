# Safety and Operations

[Back to overview](../../ARCHITECTURE.md)

## 1. Guardrails

| Risk | Control |
|---|---|
| Invented policy | Evidence gate, citation verification, safe stop |
| Unauthorised action | Allowlisted tools, per-category preconditions, code-injected identity and recipients |
| Prompt injection | Student text and policy text are passed as data. Prompts, tool permissions, routing and validation are fixed in code |
| False approval | No approval status exists, templated result text, blocked-claim check |
| Sensitive data | No diagnosis field, no uploads, raw chat messages not saved by the backend. Phone, ID and card numbers, emails, passwords and one-time codes are removed by pattern as the message arrives |
| Quota abuse | Messages are limited per address per minute and in total per day |
| Emergency | `safety_screen` uses fixed phrases plus a classifier flag, shows a static message and stops |
| Cross-student access | Ownership check on every record |

## 2. Timeouts and retries

Starting values, all configurable:

| Dependency | Timeout | Retries | If still failing |
|---|---|---|---|
| Groq | 20 s | 2, with backoff, honouring rate-limit delay | Ask the student to try again. No action runs |
| Pinecone | 8 s | 2 | Cannot verify guidance, safe stop |
| Neo4j | 5 s | driver retry within 5 s | Continue without expansion, using chunk version metadata |
| Supabase | 8 s to connect | 2, connecting only | Nothing is reported as submitted |
| n8n | 15 s | 2, same idempotency key | Request saved, email marked failed or pending |

Live mode never silently falls back to mock results.

## 3. Logging

Each step is recorded in `audit_events` with turn ID, conversation ID, step, source IDs, tool name, outcome and latency. Server logs are `key=value` text. Excluded: message text, form values, email addresses, tokens and keys.

## 4. Deployment

| Part | Target | Notes |
|---|---|---|
| Frontend | Vercel | Set `VITE_API_BASE_URL`, rewrite all routes to the app |
| Backend | Render web service | Set secrets, `CORS_ORIGINS`, health check on `/health` |
| Database | Supabase | Run migrations, then `scripts/seed.py` |
| Vectors | Pinecone | Create index, then `scripts/ingest.py` |
| Graph | Neo4j Aura | Filled by the same ingest script |
| Automation | n8n Cloud | Import three workflows, add credentials, activate |

Free tiers can sleep or pause when idle. Warm every service shortly before the demo.

## 5. Testing

| Layer | Covers |
|---|---|
| Unit | Slot validation, policy gate, status transitions, RRF, version and conflict checks |
| Workflow | All four scenarios and the failure paths in mock mode |
| API | Ownership checks, duplicate turn and duplicate submit |
| Evaluation set (`scripts/evaluate.py`) | Synthetic questions: typos, vague text, multiple issues, conflicts, out of scope, manipulation attempts |

Report measured results for category accuracy, routing accuracy, retrieval recall@k and grounded answer rate. Claim no scores before testing.

## 6. Known limitations

Maintained in the [README](../../README.md#known-limitations).
