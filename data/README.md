# Synthetic Data

Everything here is invented for the fictional Aurelia Institute of Technology. No real policy or person.

```text
policies/   searched by the assistant (indexed in Pinecone and Neo4j)
  it/         Wi-Fi, accounts and passwords, IT services, acceptable use
  exams/      timetables, exam rules, attendance, results, internal assessment
  fees/       payments, fee structure, refunds, scholarships and certificates
  hostel/     maintenance, rules, mess and laundry, safety
  medical/    medical leave procedure and questions, health centre
seed/       student profiles, departments and sample requests (database only, never indexed)
eval/       test questions for scripts/evaluate.py
```

## Policy file format

```markdown
---
doc_id: HOSTEL-RULES              # stable; shown in citations
title: Hostel Rules
version: "1.0"
effective_from: 2026-07-01        # sections outside these dates are never quoted
effective_to: 2027-12-31
issuing_office: Hostel and Facilities Office
category: hostel                  # it_wifi | exams | fees | hostel | medical_leave
synthetic: true                   # required, or loading fails
---
<!-- page: 1 -->
## 1. Gate timings
<!-- tags: rules | keywords: curfew, in time, night entry | routes_to: facilities -->
Hostel gates close at 22:00 from Sunday to Thursday.
```

## Writing sections that retrieve well

- **One topic per section.** Each section is one search result and one citation.
- **Answer in the first sentence.** The mock mode quotes up to four sentences.
- **Add `keywords`** with the words students actually use ("curfew" for gate timings). They are searched but never quoted.
- **Put figures in one place** where possible, and keep repeated figures identical.
- **Use a table** for amounts and timings. It is copied to the student by code, so it cannot be misquoted.
- To replace a document, add a new file with a higher `version` and `supersedes: "DOC-ID@old"`.

After editing, check the answers, then re-index if Pinecone or Neo4j are connected:

```bash
backend/.venv/bin/python scripts/evaluate.py --verbose
```

```bash
backend/.venv/bin/python scripts/ingest.py --pinecone --neo4j
```
