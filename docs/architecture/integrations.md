# Integrations and Configuration

[Back to overview](../../ARCHITECTURE.md)

## 1. n8n workflows

| File | Webhook | Does |
|---|---|---|
| `n8n/request-action.json` | `/webhook/triage-request-action` | Maps category to a mock department inbox, sends the request email, returns the result |
| `n8n/student-notification.json` | `/webhook/triage-student-notification` | Sends a receipt or information email to the test recipient |
| `n8n/status-followup.json` | `/webhook/triage-status-followup` | Emails the student about a simulated status change |

The backend owns statuses. The follow-up workflow only notifies, so n8n never writes to the database.

```mermaid
sequenceDiagram
    participant B as FastAPI tool
    participant DB as Postgres
    participant N as n8n
    participant M as Test inbox
    B->>DB: Insert request and outbox rows (unique keys)
    Note over B: The student's answer returns now. A worker does the rest
    B->>N: POST event with secret and idempotency key
    N->>N: Check secret, schema and sent-key ledger
    alt key not seen
        N->>M: Send email
        N->>N: Record key
        N-->>B: sent + execution id
    else key already seen
        N-->>B: duplicate, earlier result
    end
    B->>DB: Update delivery status
```

### Event payload

```json
{
  "event": "request.submitted",
  "idempotency_key": "sha256-value",
  "reference": "DEMO-FAC-2026-0001",
  "category": "hostel",
  "recipient_role": "department",
  "recipient": null,
  "override_recipient": null,
  "department_name": "Hostel and Facilities Office",
  "subject": "[DEMO] New hostel maintenance request DEMO-FAC-2026-0001",
  "body": "...",
  "simulated": true
}
```

`recipient` is set only for student emails. Department addresses are mapped inside n8n. Every email subject starts with `[DEMO]`.

## 2. Security

- Webhook nodes use **Header Auth** with a shared secret (`X-Triage-Secret`) over HTTPS.
- SMTP and header credentials live in n8n's credential store, not in the exported JSON.
- The secret exists only in backend and n8n settings.
- `EMAIL_RECIPIENT_OVERRIDE` sends all mail, student and department, to one test inbox. With no override, only addresses on `ALLOWED_EMAIL_DOMAINS` are accepted. Nothing reaches a real person without explicit configuration.
- The department inbox map in n8n holds placeholder `.example` addresses. Without an override, the workflows refuse any address outside `.example` or `.test`.

## 3. Idempotency

| Layer | Guard |
|---|---|
| Turn | `client_turn_id` stored with its response |
| Request | Unique `idempotency_key` from conversation, action and validated slots |
| Outbox | Unique key per request, recipient role and template. A row is claimed (`pending` to `sending`) before dispatch |
| n8n | Ledger of sent keys in workflow static data (active workflows only), checked before sending |

Retries reuse the same key. This is not strict exactly-once: if n8n stops between sending and recording the key, one email can repeat.

Sending happens on one worker thread after the answer, so emails go in order and the student does not wait. A send cut off by a restart is marked failed at startup and can be retried. If n8n is unreachable, the request is still saved, and once the retries run out the student sees "Email could not be sent" with a retry button.

## 4. Local email

For a local live run, use self-hosted n8n with a mail sink such as Mailpit. Plain mock mode needs neither: emails are stored in the local outbox and shown as "Captured, not sent".

The exports have not yet been imported into a running n8n. Check each node after import.

## 5. Environment variables

Placeholders go in `.env.example`. Real values are never committed.

| Group | Variables |
|---|---|
| App | `APP_MODE`, `SESSION_SECRET`, `CORS_ORIGINS` |
| Providers | `LLM_PROVIDER`, `RETRIEVER_PROVIDER`, `GRAPH_PROVIDER`, `STORE_PROVIDER`, `AUTOMATION_PROVIDER` |
| Groq | `GROQ_API_KEY`, `GROQ_BASE_URL`, `GROQ_MODEL_MAIN`, `GROQ_MODEL_FAST` |
| Pinecone | `PINECONE_API_KEY`, `PINECONE_INDEX`, `PINECONE_NAMESPACE`, `PINECONE_CLOUD`, `PINECONE_REGION`, `PINECONE_EMBED_MODEL`, `PINECONE_EMBED_DIMENSION`, `PINECONE_SPARSE_MODEL`, `PINECONE_RERANK_MODEL`, `RERANK_MIN_SCORE` |
| Neo4j | `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` |
| Supabase | `SUPABASE_DB_URL` |
| n8n | `N8N_BASE_URL`, `N8N_WEBHOOK_SECRET`, `EMAIL_RECIPIENT_OVERRIDE`, `ALLOWED_EMAIL_DOMAINS` |
| Frontend | `VITE_API_BASE_URL` (the only frontend variable) |

Embedding is handled by Pinecone. The Groq docs pages read for this design list no embedding model. A different provider would be a new `Retriever` configuration and a new index.
