# Data Model and API

[Back to overview](../../ARCHITECTURE.md)

## 1. Entities

```mermaid
erDiagram
    students ||--o{ conversations : starts
    students ||--o{ requests : owns
    conversations ||--o{ requests : produces
    departments ||--o{ requests : receives
    requests ||--o{ request_events : has
    requests |o--o{ outbound_messages : sends
    conversations ||--o{ audit_events : traces
```

| Table | Key columns |
|---|---|
| `students` | `id` (fake ID), `name`, `email` (reserved `.example` domain), `programme`, `semester`, `hostel`, `room` |
| `departments` | `id`, `name`, `category`, `inbox_key` |
| `conversations` | `id`, `student_id`, `category`, `phase`, timestamps |
| `requests` | `id`, `reference`, `student_id`, `conversation_id`, `kind`, `category`, `department_id`, `status`, `details` (validated JSON), `idempotency_key` (unique), `simulated` (always true) |
| `request_events` | `id`, `request_id`, `seq`, `status`, `actor` (`student`, `system`, `simulator`), `created_at` |
| `outbound_messages` | `id`, `request_id`, `recipient_role`, `template`, `payload_json`, `delivery_status`, `idempotency_key` (unique), `provider_execution_id`, `attempts` |
| `turns` | `conversation_id`, `client_turn_id`, `response_json` |
| `counters` | `name`, `value` (reference sequences) |
| `audit_events` | `id`, `request_id` (the turn), `conversation_id`, `step`, `source_ids`, `tool`, `outcome`, `duration_ms` |

- `kind`: `ticket`, `application` or `information`.
- Reference format: `DEMO-<IT|FAC|ML|INFO>-<year>-<sequence>`.
- Row level security is enabled on every table with no anonymous policies. Only the backend connects, using the database connection string.
- From Render, use the Supabase **session** pooler connection string.

## 2. Status model

Request status and email delivery are tracked **separately**.

```mermaid
stateDiagram-v2
    state "Tickets (IT, facilities)" as T {
        [*] --> submitted
        submitted --> acknowledged
        acknowledged --> in_progress
        in_progress --> completed_simulated
    }
    state "Medical leave" as M {
        [*] --> leave_submitted
        leave_submitted --> pending_review
    }
    state "Information" as I {
        [*] --> prepared
        prepared --> information_sent
    }
```

- `leave_submitted` is shown to students as "Submitted", and `pending_review` as "Pending review".
- The status enum has **no approved or rejected value**, so the system cannot report one.
- `completed_simulated` is shown as "Marked complete (simulated)".
- `information_sent` is set only after n8n confirms the send. In mock mode the request stays `prepared` and delivery shows `captured`.
- Delivery status: `pending`, `sending`, `sent`, `captured` (mock outbox), `failed`. With n8n, a turn answers with `sending` and the screen follows it.

Transitions are enforced in code. The model cannot set a status.

## 3. REST contract

| Method and path | Purpose |
|---|---|
| `GET /api/personas` | List synthetic students |
| `POST /api/session` | Choose a persona, receive a signed token |
| `POST /api/conversations` | Start a conversation |
| `POST /api/conversations/{id}/turns` | Send a message, fix feedback, leave form or email request |
| `GET /api/requests` | The student's requests |
| `GET /api/requests/{reference}` | Detail and timeline |
| `POST /api/requests/{reference}/simulate-update` | Advance a demo status and notify |
| `POST /api/requests/{reference}/retry-email` | Retry a failed notification with the same key |
| `GET /api/requests/{reference}/delivery` | The result card and email step again, polled while email is going out |
| `GET /api/policies/{doc_id}/{version}` | Policy source for citations |
| `GET /api/policies` | Current documents and section titles for the library |
| `GET /api/overview` | The student's upcoming exams from the current timetable |
| `GET /api/demo/outbox` | Mock mode only: the student's captured emails |
| `GET /health` | Mode and dependency status, no secrets |

Every conversation and request route checks that the record belongs to the session's student.

### Turn request

```json
{"type": "message", "client_turn_id": "uuid", "text": "Wi-Fi is not working in Block B"}
```

`type` is `message`, `fix_feedback` (with `fixed`), `leave_form` (with `form`) or `email_request`. A repeated `client_turn_id` returns the stored response.

### Turn response

```json
{
  "reply": {"blocks": [{"text": "...", "citations": ["IT-WIFI@2.0#3"]}]},
  "summary": {"category": "Campus Wi-Fi", "details": [], "planned_action": "..."},
  "citations": [{"id": "IT-WIFI@2.0#3", "title": "...", "version": "2.0", "section": "3", "page": 2}],
  "prompt": {"type": "fix_feedback"},
  "result": null,
  "simulated": true
}
```

`prompt.type`: `clarification`, `fix_feedback`, `leave_form`, `offer_email` or `none`. Reply blocks are `text`, `notice`, `steps` or `table`. `progress` lists what the agent did (read, details, search, check, act, email), each `done`, `waiting`, `pending`, `optional`, `skipped`, `stopped` or `working` (email still going out), derived from workflow state. `result` holds outcome, reference, status and delivery status.

## 4. Frontend

| Route | Screen |
|---|---|
| `/` | Landing page: what the assistant does, its limits, persona picker |
| `/chat` | Chat, scenario starter buttons, summary card, citations, result card |
| `/requests` | Tracker list |
| `/requests/:reference` | Timeline, delivery status, "Simulate next update (demo)" |
| `/policies/:docId/:version` | Cited source viewer |

UI requirements: keyboard operable, visible focus, labelled form fields, `aria-live` for new replies, status shown with text and not colour alone, usable at 360 px width, "Simulated" badge on every reference and timeline.
