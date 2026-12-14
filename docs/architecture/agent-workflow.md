# Agent Workflow

[Back to overview](../../ARCHITECTURE.md)

## 1. The agent team

```mermaid
flowchart TD
    START(["Student turn"]) --> CO["Coordinator<br/>safety check, understand, route"]
    CO -- "one topic" --> IT["IT and Wi-Fi agent"]
    CO --> EX["Examinations agent"]
    CO --> FE["Fees agent"]
    CO --> HO["Hostel agent"]
    CO --> ML["Medical leave agent"]
    IT --> CK{"Checker"}
    EX --> CK
    FE --> CK
    HO --> CK
    ML --> CK
    CK -- "bad draft, once" --> BACK["back to the same agent"]
    CK -- passed --> AD["Action desk<br/>rules in code, then tools"]
    CK -- "failed again" --> STOP["safe_stop"]
    CO -- "urgent or out of scope" --> STOP
    CO -- "button or form" --> AD
```

| Member | Does | Cannot |
|---|---|---|
| Coordinator | Screens for urgency, classifies, extracts details, picks one agent | Read documents, answer from them or use tools |
| Topic agent (5) | Asks for missing details, searches, drafts a cited answer | Quote another topic's documents or act |
| Checker | Compares each claim with its cited section, using a different model from the writer | See the student's message or add text |
| Action desk | Applies the tool rules, submits and emails | Act without a checked answer or the student's input |

Defined in [`team.py`](../../backend/app/agent/team.py). Each topic agent is its own LangGraph subgraph:

```mermaid
flowchart TD
    S{"details missing?"} -- yes --> ASK["ask_clarification"]
    S -- no --> RPLAN["plan_retrieval"]
    RPLAN --> DENSE["dense_search"]
    RPLAN --> SPARSE["sparse_search"]
    DENSE --> FUSE["fuse (RRF)"]
    SPARSE --> FUSE
    FUSE --> EXP["graph_expand"]
    EXP --> RR["rerank"]
    RR --> ASSESS{"assess_evidence<br/>own documents only"}
    ASSESS -- "weak, no retry used" --> REWRITE["rewrite_query"] --> RPLAN
    ASSESS -- "insufficient or conflicting" --> STOP(["stop safely"])
    ASSESS -- sufficient --> SYN["synthesize_answer"]
```

## Questions and actions

Intake classifies each message by category and by **intent**:

| Intent | Examples | Path |
|---|---|---|
| `information` | "What time does the gate close?", "How is CGPA calculated?" | Search with the student's own words, answer with citations, offer an email. No other tool is allowed |
| `action` | "My fan is not working", "Send my timetable", "I need medical leave" | Collect details, retrieve, then the allowed tool for that category |

A question asked while a Wi-Fi or leave step is pending is answered, and the step stays open.

## 2. Roles to agents

| Required role | Agent and nodes |
|---|---|
| Intake, classification and extraction | Coordinator: `entry_router`, `safety_screen`, `understand` |
| Clarification, retrieval and synthesis | Topic agent: `ask_clarification`, `plan_retrieval`, `dense_search`, `sparse_search`, `fuse`, `graph_expand`, `rerank`, `assess_evidence`, `rewrite_query`, `synthesize_answer` |
| Verification | Checker: `verify_citations` |
| Action planning and execution | Action desk: `plan_action`, `execute_tool` |
| Refusals | Coordinator: `safe_stop` |

## 3. Typed state

```python
class TriageState(TypedDict):
    conversation_id: str
    student_id: str                 # from the session, never from the model
    turn_id: str
    phase: Literal["new", "awaiting_clarification", "awaiting_fix_feedback",
                   "awaiting_leave_form", "done", "stopped"]
    category: Category | None       # it_wifi | exams | fees | hostel | medical_leave | out_of_scope
    slots: dict[str, SlotValue]     # validated per category
    missing_slots: list[str]
    queries: RetrievalQueries | None
    candidates: Annotated[list[Candidate], merge_candidates]   # parallel fan-in
    evidence: list[EvidenceChunk]
    evidence_verdict: Literal["sufficient", "weak", "conflict", "none"] | None
    answer: GroundedAnswer | None
    planned_action: PlannedAction | None
    action_result: ActionResult | None
    retrieval_retries: int          # max 1
    verification_retries: int       # max 1
    clarification_rounds: int       # max 3
```

The raw student message is passed as **run context**, not state, so it is never saved. Only validated slots are stored. Retrieval and answer fields are reset at the start of each new issue.

**Persistence:** the application saves the state to the `conversations` table after each turn (SQLite or Postgres), so no separate LangGraph checkpointer is needed. A recursion limit caps total steps per turn.

## 4. Required details per category

| Category | Required slots | Action |
|---|---|---|
| `it_wifi` | device type, building or area, symptom | Guide steps, then ticket only if not fixed |
| `exams` | programme and semester (prefilled from profile) | Email information |
| `fees` | topic | Answer only, optional information email |
| `hostel` | building, room, issue type, short description | Create facilities request |
| `medical_leave` | from date, to date, courses, demo declaration, demo attachment | Submit application via form |

A message with several issues is handled one at a time: the assistant names the others and offers to continue.

## 5. Tools and policy gate

The model picks a tool with Groq tool calling. Backend code decides whether it may run.

| Tool | Category | Preconditions | Model-supplied arguments |
|---|---|---|---|
| `create_it_request` | `it_wifi` | Troubleshooting shown and student chose "Not fixed" | device, location, symptom |
| `create_facilities_request` | `hostel` | All slots valid | building, room, issue type, description |
| `submit_medical_leave` | `medical_leave` | Form submitted, dates valid, attachment present | none (taken from the validated form) |
| `email_information` | `exams`, `fees` | Verified answer with citations | topic, citation IDs |
| `record_troubleshooting_outcome` | `it_wifi` | Student chose "Fixed" | none |
| `send_email` | all | Student pressed Send on a drafted email | none (the student's own subject and message) |

Rules:

- Only tools allowed for the current category and phase are offered to the model.
- Arguments are validated with Pydantic (`extra="forbid"`, length limits, enums for building and issue type).
- `student_id`, recipient addresses, reference numbers, status and idempotency key are **injected by code**.
- A rejected call gets one repair attempt. After that nothing runs and the student is told so.
- Urgency flags come from fixed rules (for example an exam date within 7 days), not from a model score.

Writing an email runs `understand` → `write_email` (Email writer) → `check_email` (Checker), then waits. Pressing Send goes to `plan_action` → `execute_tool`.

## 6. Groq usage

| Step | Model setting | Mode |
|---|---|---|
| `understand`, `rewrite_query`, claim check | `GROQ_MODEL_FAST=openai/gpt-oss-20b` | Strict JSON schema |
| `synthesize_answer` | `GROQ_MODEL_MAIN=openai/gpt-oss-120b` | Strict JSON schema |
| `plan_action` | `GROQ_MODEL_MAIN` | Tool calling |

Groq does not support tool use together with Structured Outputs in one request, nor streaming with Structured Outputs. These are therefore separate calls, and every result is validated with Pydantic. Base URL: `https://api.groq.com/openai/v1`.

Do not use `llama-3.3-70b-versatile` or `llama-3.1-8b-instant`: Groq's deprecations page lists both as shut down on 2026-08-16, although its models page still showed them on 2026-12-10.

Sources: Groq [models](https://console.groq.com/docs/models), [deprecations](https://console.groq.com/docs/deprecations), [structured outputs](https://console.groq.com/docs/structured-outputs) and [tool use](https://console.groq.com/docs/tool-use).

## 7. Answer shape and verification

```json
{
  "sentences": [{"text": "...", "citation_ids": ["IT-WIFI@2.0#3"]}],
  "steps": [{"text": "...", "citation_ids": ["IT-WIFI@2.0#4"]}],
  "limits": "What the office still has to confirm"
}
```

Verification runs in this order:

1. Every citation ID is in the retrieved evidence set, which holds only the agent's own topic.
2. Dates, times and numbers in a sentence appear in its cited chunk.
3. Blocked claims are rejected, for example any statement that leave is approved or any diagnosis. Numbered steps are kept only when the cited section has a numbered procedure.
4. A near copy of a source sentence that adds or drops "not" is rejected. A sentence that retypes table rows is replaced by a pointer to the table that code copies.
5. A second model that did not write the answer checks that the chunk supports the sentence. In mock mode this is a word overlap check.

Unsupported sentences are dropped, and the student's progress panel says how many. If the core answer does not survive, the same agent rewrites once and then stops safely. These checks reduce made-up answers; they cannot guarantee that none gets through.

## 8. Audit trail

Each node writes one `audit_events` row: turn ID, conversation ID, agent and step name (`hostel_agent/rerank`), source IDs, tool name, outcome, duration. No message text and no form contents.
