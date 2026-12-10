# Student Support and Triage Agent: Core Architecture

Status: **built**, and verified in mock mode. See the [README](README.md) for which live services are still untested.
Written 2026-12-10 from the team project brief (PDF) and the clarified hackathon scope.

## 1. What the product does

A student describes a problem in plain language. The system works out what it is about, asks for missing details, answers from fictional institute policies with citations, takes an allowed demo action, emails through n8n, and shows a trackable result.

All data, campus systems, departments and inboxes are **synthetic**. A submitted demo request is never presented as a resolved real-world issue.

## 2. Principles

1. **The model handles language. Code holds authority.** Permissions, routing, recipients, reference numbers, statuses and preconditions are decided by backend code.
2. **No evidence, no claim.** Policy statements need a verified citation. Otherwise the assistant says what it cannot answer.
3. **Action results are templated.** Text about what was submitted or sent is built from the tool result, never written by the model.
4. **A coordinated agent team, restricted tools.** A coordinator routes to one topic agent, a checker verifies its answer and code decides every action. No free-roaming agents and no arbitrary API access.
5. **Mock first.** Every external service sits behind an adapter with a local implementation.

## 3. System context

```mermaid
flowchart LR
    S["Student browser<br/>React + TypeScript + Tailwind<br/>(Vercel)"]
    subgraph R["FastAPI backend (Render)"]
        API["REST API<br/>session + validation"]
        ORC["LangGraph coordinator, topic agents and checker"]
        TOOLS["Allowlisted tools<br/>+ policy gate"]
        API --> ORC --> TOOLS
    end
    GROQ["Groq API<br/>LLM"]
    PC["Pinecone<br/>policy chunks"]
    NEO["Neo4j<br/>policy graph"]
    DB["Supabase Postgres<br/>profiles, requests, audit"]
    N8N["n8n<br/>3 workflows"]
    MAIL["Test inbox or<br/>local email sink"]

    S -- HTTPS --> API
    ORC --> GROQ
    ORC --> PC
    ORC --> NEO
    ORC --> DB
    TOOLS --> DB
    TOOLS -- "webhook + secret" --> N8N
    N8N --> MAIL
```

The browser talks only to FastAPI. It holds no service credentials and never connects to Supabase, Pinecone, Neo4j or n8n directly.

## 4. Components

| Component | Responsibility | Must not |
|---|---|---|
| React app | Landing page, chat, summary card, citations, result card, request tracker, simulated labels | Show logs, prompts or raw model output |
| FastAPI | Demo session, input validation, ownership checks, API contract | Trust a `student_id` sent by the client |
| LangGraph agent team | Typed state, routing, per-topic agents, checking, bounded retries, audit trail | Call anything outside its adapters and tools |
| Tool layer | Validate arguments, check preconditions, enforce idempotency | Accept recipients or references from the model |
| Retrieval | Dense and sparse search, fusion, graph expansion, rerank | Index student records or medical documents |
| Postgres | System of record for requests and statuses | Store diagnoses or raw medical text |
| n8n | Map category to mock inbox, send email, report outcome | Decide whether an action is allowed |

## 5. Request lifecycle

```mermaid
flowchart LR
    A["Describe issue"] --> B{"Enough<br/>detail?"}
    B -- no --> Q["Ask a targeted question"] --> A
    B -- yes --> C["Retrieve and check<br/>policy evidence"]
    C --> D{"Evidence<br/>sufficient?"}
    D -- no --> X["Explain the limitation<br/>and stop"]
    D -- yes --> E["Cited answer + summary:<br/>category, details, planned action"]
    E --> F["Run allowed tool"]
    F --> G["n8n sends email"]
    G --> H["Result card + tracker"]
```

## 6. Adapters and mock mode

| Port | Mock implementation (default) | Live implementation | Switch |
|---|---|---|---|
| `LLMClient` | Deterministic rules for the four scenarios | Groq | `LLM_PROVIDER` |
| `Retriever` | BM25 plus character-trigram search over the policy files and their keywords | Pinecone | `RETRIEVER_PROVIDER` |
| `PolicyGraph` | In-memory graph built from the same fixtures | Neo4j | `GRAPH_PROVIDER` |
| `Store` | SQLite | Supabase Postgres | `STORE_PROVIDER` |
| `Automation` | Local outbox, no email leaves the machine | n8n webhooks | `AUTOMATION_PROVIDER` |

`APP_MODE=mock` is the default and needs no credentials. The UI shows a persistent "Demo mode" banner, and also states that mock-mode understanding is rule based, not a live model. The graph, tool gate and validation code are the same in both modes. Services can be switched to live one at a time.

## 7. Repository layout

```text
frontend/               React app
backend/app/api/        FastAPI routes and schemas
backend/app/agent/      LangGraph state, nodes, prompts
backend/app/adapters/   mock and live implementations
backend/app/tools/      allowlisted actions and policy gate
backend/tests/
data/policies/          synthetic policy documents
data/seed/              students, routing, timetable, statuses
scripts/                ingest.py, seed.py
supabase/migrations/
n8n/                    importable workflow JSON
docs/architecture/      detailed design documents
```

## 8. Key decisions

| Decision | Choice | Reason |
|---|---|---|
| Staff features | No dashboard, staff login or approval step | Clarified scope overrides the PDF brief |
| Student confirmation | **No separate "confirm" click.** The summary is shown with the result. Wi-Fi tickets need a "Not fixed" answer and leave applications need the form's Submit button | The scope asks the system to take allowed demo actions automatically. The PDF asks for confirmation, so change this if the team wants it |
| LLM | Groq `openai/gpt-oss-120b` (synthesis, tools), `openai/gpt-oss-20b` (classification, checks) | Production models with strict structured output |
| Vector store | Pinecone with integrated dense and sparse embedding | Required stack, and no separate embedding provider needed |
| Fusion | Reciprocal-rank fusion in the backend | One Pinecone request ranks by one scoring type |
| Graph | Neo4j for relationships, with version metadata also on chunks | Expiry checks still work if the graph is down |
| Clarification loop | One graph run per student turn, with state saved in the `conversations` table | Simple, restart safe |
| Identity | Pick a synthetic student persona, server issues a signed token | No real authentication in a demo |

The PDF brief recommends a smaller stack (pgvector, one database). The required stack is larger, so adapters and mock mode keep it manageable.

## 9. Document map

| Document | Covers |
|---|---|
| [Agent workflow](docs/architecture/agent-workflow.md) | LangGraph state, nodes, routing, tools, Groq usage |
| [Retrieval](docs/architecture/retrieval.md) | Corpus, ingestion, hybrid search, graph RAG, citations |
| [Data and API](docs/architecture/data-and-api.md) | Postgres schema, status model, REST contract, UI routes |
| [Integrations](docs/architecture/integrations.md) | n8n workflows, webhook security, idempotency, configuration |
| [Scenarios](docs/architecture/scenarios.md) | The four demo flows and acceptance checks |
| [Safety and operations](docs/architecture/safety-and-operations.md) | Guardrails, failures, logging, deployment, testing, limitations |
