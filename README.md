# Aurelia Student Support (hackathon demo)

A student-facing support and triage agent for a **fictional** institute. A student types a question or a problem. The assistant answers from synthetic policies with citations, or asks for what is missing, takes an allowed demo action, emails through n8n and shows a trackable result. The interface is an agent workspace rather than a chat: each request is a task handled by a coordinator, one topic agent, a checker and an action desk, with their steps shown beside it, a tracker and a policy library. It works on desktops and phones.

**Everything is synthetic.** A submitted demo request is not a resolved issue, and nothing here approves anything.

- Design: [ARCHITECTURE.md](ARCHITECTURE.md) and [docs/architecture/](docs/architecture/)
- Walkthrough: [docs/demo-script.md](docs/demo-script.md)
- [Known limitations](#known-limitations)

## What has been verified

| Part | State |
|---|---|
| Mock mode: backend and UI | Tested (automated tests and in a browser, including a phone-sized screen) |
| Supabase store | Run on a free Supabase project: tables created, requests and statuses saved, the public key can read no rows |
| n8n workflows | Run on n8n Cloud with a Mailtrap test inbox: all three webhooks, wrong secret refused, repeat not sent twice |
| Pinecone adapter | Run on a free account: 114 sections loaded, searched and reranked |
| Groq adapter | Run against Groq on the free tier. With Pinecone and Neo4j also on, 22 of 24 held-out questions pass (the other 2 are refused), after tuning on them. The full set was not run on Groq |
| Neo4j adapter | Run on a free Aura database: policies loaded and queried |
| Vercel and Render | Config provided. **Not deployed** |

## Run locally (mock mode, no accounts)

Needs Python 3.11 or later and Node 20.19 or later. Run all commands from the project folder.

```bash
python3 -m venv backend/.venv
```

```bash
backend/.venv/bin/python -m pip install -r backend/requirements-dev.txt
```

```bash
npm --prefix frontend install
```

Start the API in one terminal:

```bash
backend/.venv/bin/python -m uvicorn app.main:create_app --factory --app-dir backend --port 8010
```

Start the web app in another, then open http://localhost:5173:

```bash
npm --prefix frontend run dev
```

Optional example history for the tracker:

```bash
backend/.venv/bin/python scripts/seed.py --samples
```

To reset the demo, stop the API and delete `backend/var/demo.sqlite3`. After an API restart, choose a student again (mock mode creates a new session secret each time).

### Tests

```bash
backend/.venv/bin/python -m pytest backend/tests
```

```bash
npm --prefix frontend run build
```

### Checking answers

```bash
backend/.venv/bin/python scripts/evaluate.py --verbose
```

`data/eval/questions.yaml` has 87 questions with the expected source, including ones that must be refused. `heldout.yaml` has 24 further wordings. The data is described in [data/README.md](data/README.md): 21 documents, 114 sections, 8 students.

### Open it on a phone

Stop the web app if it is running, then start it so other devices can reach it, and open `http://<your computer's IP>:5173` on a phone on the same Wi-Fi:

```bash
npm --prefix frontend run dev -- --host
```

Anyone on that network can then open the demo, so use a network you trust. This has not been tried on a physical phone.

### What mock mode does

| Service | Stand-in |
|---|---|
| Groq | Rule-based understanding and answers quoted from the documents. Good on the test questions, weaker on new wording |
| Pinecone | Keyword (BM25) plus character-trigram search over the policy files |
| Neo4j | In-memory graph from the same files |
| Supabase | SQLite |
| n8n | Emails are stored in a demo outbox and shown on the request page. Nothing is sent |

The LangGraph workflow, tool gate, citation checks and status rules are the same code in both modes.

## Connect real services

Copy `.env.example` to `.env`. Turn on one service at a time with its `*_PROVIDER` variable, then check `GET /health`. The API refuses to start if a selected service is missing settings, and live services never fall back to mock results.

### 1. Supabase

1. Create a project and copy the **session pooler** connection string (port 5432) into `SUPABASE_DB_URL`. Symbols in the password must be URL-encoded (`@` is `%40`), so letters and numbers are easiest. The "direct connection" string does not work on many networks.
2. Set `STORE_PROVIDER=supabase`.
3. Create the tables and seed:

```bash
backend/.venv/bin/python scripts/seed.py --migrate --samples
```

Row level security is enabled with no policies, so the public API keys can read nothing. Only the backend connects.

### 2. Pinecone

1. Set `PINECONE_API_KEY`. Region and models are configurable.
2. Load the policies. The script creates a document index with integrated dense and sparse embedding if it does not exist:

```bash
backend/.venv/bin/python scripts/ingest.py --pinecone
```

3. Wait about a minute, then set `RETRIEVER_PROVIDER=pinecone`.

An index's schema cannot be changed. To change an embedding model, use a new index name. The default pass mark for Pinecone results (0.007) was measured on a small sample: re-check it if you change the policies or the rerank model.

The free plan allows 500 rerank calls a month, and one full run of `scripts/evaluate.py` uses over 100. To test without spending them, start the command with `RETRIEVER_PROVIDER=mock`.

### 3. Neo4j

1. Create an Aura instance and set `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` (and `NEO4J_DATABASE` if it differs).
2. Load the graph, then set `GRAPH_PROVIDER=neo4j`:

```bash
backend/.venv/bin/python scripts/ingest.py --neo4j
```

### 4. Groq

Set `GROQ_API_KEY` and `LLM_PROVIDER=groq`. Defaults are `openai/gpt-oss-120b` and `openai/gpt-oss-20b`. Check [Groq's deprecations page](https://console.groq.com/docs/deprecations) before demo day.

### 5. n8n

1. In n8n Cloud, or locally with `docker compose up -d`, import the three files in `n8n/`.
2. Create a **Header Auth** credential: name `X-Triage-Secret`, value a long random string. Select it on each Webhook node.
3. Create an **SMTP** credential and select it on each Send email node. For the local stack use host `mailpit`, port `1025`, no authentication, no TLS, and read mail at http://localhost:8025.
4. Set the From address on the Send email nodes to one your SMTP server accepts.
5. **Publish** (activate) all three workflows. Duplicate protection is stored only for active workflows.
6. Set `N8N_BASE_URL`, `N8N_WEBHOOK_SECRET` (the same value) and `AUTOMATION_PROVIDER=n8n`.

Each Send email node retries three times, 5 seconds apart, because Mailtrap's free test inbox refuses messages sent close together. The student does not wait for this: the answer appears first and shows **Sending email** until it has gone. Keep `N8N_TIMEOUT` (default 30 seconds) well above the total retry time.

**Where email goes.** By default every address ends in `.example`, which cannot be delivered. To receive real test mail, set `EMAIL_RECIPIENT_OVERRIDE` to an inbox you own: all messages, including department ones, go only there.

## Deploy

**API on Render.** Create a Blueprint from `render.yaml`. Deploy the whole repository, not just `backend/`, because the policy and seed files are read at runtime. Set `CORS_ORIGINS` and `FRONTEND_BASE_URL` to the Vercel URL, add the service variables, and set `APP_MODE=live` once every service is configured.

**Web on Vercel.** Set the project root to `frontend/`, framework Vite, and `VITE_API_BASE_URL` to the Render URL. `vercel.json` handles page routes.

A mock deployment on Render's temporary disk loses its data on restart, so use Supabase for anything you want to keep. Free tiers can sleep: open the app a few minutes before presenting.

## Project layout

New to the project? Read [TEAM-GUIDE.md](TEAM-GUIDE.md), which explains how it all works.

```text
TEAM-GUIDE.md             the full walkthrough for the team
ARCHITECTURE.md, docs/    design and demo script
backend/app/              API, LangGraph workflow, tools, adapters
backend/tests/            scenarios, guardrails, workflow and adapter checks
data/                     synthetic policies, records and test questions (see data/README.md)
frontend/                 React + TypeScript + Tailwind
n8n/                      importable workflows
scripts/                  ingest.py, seed.py, evaluate.py
supabase/migrations/      schema
```

## Known limitations

- No real authentication. Anyone can pick any synthetic student.
- Phone numbers, ID and card numbers, email addresses, passwords and one-time codes are removed from a typed message by pattern matching. Names, addresses and health details are not, and neither is a password written without the word "password".
- Message limits are simple: 10 a minute from one address and 150 a day in total (`RATE_LIMIT_PER_MINUTE`, `RATE_LIMIT_PER_DAY`). Counts are held in memory, so a restart clears them. A determined visitor could fake their address, which the daily limit still covers.
- No staff side, so every status after submission is simulated by a button.
- No connection to any real campus system.
- Mock mode is rule based. On 24 new wordings it first got 14 right. Those gaps are fixed, so the current 24 of 24 and 87 of 87 are not accuracy figures: expect new phrasing to be misread or declined more often.
- The hosting setup has not been run and may need adjustments on first contact.
- With Groq on, student text is sent to Groq. With Pinecone on, search queries go to Pinecone. Private details are removed first, as far as the patterns above reach. Use made-up details only.
- The application does not store raw chat messages, but a hostel description is saved with its request, and the browser tab keeps the chat until it is closed.
- Safety screening is a short phrase list plus the model's flag. It is not a safety system.
- Email de-duplication can repeat one message if n8n stops between sending and recording. The ledger keeps the latest 500 keys.
- The leave form uses a fixed placeholder instead of file upload.
- The exam timetable fixtures expire on 2027-02-28. After that the assistant correctly refuses to quote them: update the dates, or set `DEMO_TODAY`.
- A plain question is answered from one policy section. A question that needs two sections gets a partial answer.
- English only. No load testing. On Groq only the held-out and hardest questions have been run.
