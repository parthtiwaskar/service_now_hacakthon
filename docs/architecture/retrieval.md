# Retrieval and Graph RAG

[Back to overview](../../ARCHITECTURE.md)

## 1. Corpus

Fictional institute documents, each marked **SYNTHETIC**:

| Document | Notes |
|---|---|
| Wi-Fi and IT support guide | Per-device troubleshooting steps and expected outcomes |
| Exam instructions and timetable | Current version plus one superseded version |
| Fee procedures | Answer-only category |
| Hostel maintenance rules | Request fields and categories |
| Medical leave procedure | Required fields and documents, review is by the academic office |

Student records, requests and attachments are **never** part of the corpus.

Front matter on each file: `doc_id`, `title`, `version`, `effective_from`, `effective_to`, `issuing_office`, `category`, `supersedes`, `synthetic: true`. Page numbers come from explicit page markers in the source file.

## 2. Ingestion

```mermaid
flowchart LR
    F["data/policies/*.md"] --> P["Parse front matter,<br/>headings, page markers"]
    P --> C["Chunk by section<br/>about 400 tokens max"]
    C --> V["Validate metadata"]
    V --> PC["Upsert to Pinecone"]
    V --> N["MERGE nodes and edges<br/>in Neo4j"]
```

- Chunk ID: `{doc_id}@{version}#{section}`, one chunk per section. A section can list `keywords`, the words students use for it. They are searched and never quoted. The file format is in [data/README.md](../../data/README.md). It is stable, so re-running ingestion overwrites instead of duplicating.
- A section over the size limit stops ingestion so it can be split by hand.
- Chunk metadata: title, version, effective dates, issuing office, section, section title, page, source file, category, status.
- The script has a `--dry-run` mode. It clears the namespace before upserting, so deleted sections do not linger.
- Search returns chunk IDs only. The backend reads the text from the same policy files, so redeploy after re-ingesting.

## 3. Pinecone index

A document index with integrated embedding (Documents API, API version `2026-07`, Python SDK 10.1.0 or later):

```json
{
  "chunk_text": {
    "type": "string",
    "embed": {"model": "llama-text-embed-v2", "dimension": 1024},
    "sparse_embed": {"model": "pinecone-sparse-english-v0"}
  }
}
```

- Models, dimension, index name, namespace, cloud and region come from environment variables.
- The schema and embedding settings are fixed at creation. Changing them means recreating the index.
- Upserts that embed text are limited to 96 documents per call.
- New documents can take about a minute to become searchable. Ingest well before a demo.
- `SchemaBuilder` with `embed` and `sparse_embed` was confirmed in SDK 10.3.0. Not yet run against an account. The docs pages read did not state GA or preview status, or free-tier request limits.

Sources: Pinecone [hybrid search](https://docs.pinecone.io/guides/search/hybrid-search), [integrated embedding](https://docs.pinecone.io/guides/search/integrated-embedding), [reranking](https://docs.pinecone.io/guides/search/rerank-results) and [models](https://docs.pinecone.io/models/overview).

## 4. Query pipeline

```mermaid
flowchart LR
    Q["Query plan:<br/>semantic + keyword text,<br/>category filter"] --> D["Dense search<br/>top 10"]
    Q --> S["Sparse search<br/>top 10"]
    D --> R["RRF fusion"]
    S --> R
    R --> G["Neo4j expansion"]
    G --> K["bge-reranker-v2-m3<br/>top 5"]
    K --> A["Version, expiry and<br/>strength checks"]
```

**Fusion.** Reciprocal-rank fusion, computed in the backend:

```text
score(chunk) = sum over result lists of 1 / (60 + rank)
```

Rank-based fusion avoids comparing dense and sparse scores, which are on different scales.

**Rerank.** `pc.inference.rerank` with `bge-reranker-v2-m3` (available on the Starter plan, 1024-token input limit). `pinecone-rerank-v0` is deprecated. If reranking fails, the RRF order is used and the strength check uses rank agreement between the two searches. Each section is reranked as its title and text. A section keyword that appears in the question is added as "Also called: …", because the reranker cannot know that a hall ticket is also an admit card. Only used keywords are added, so other scores do not move.

## 5. Neo4j model

```mermaid
flowchart LR
    DOC["Document"] -- CONTAINS --> SEC["PolicySection"]
    SEC -- APPLIES_TO --> CAT["Category"]
    SEC -- ROUTES_TO --> DEP["Department"]
    SEC -- REQUIRES --> REQ["RequiredDocument"]
    SEC -- SUPERSEDES --> OLD["PolicySection (older)"]
```

Expansion starts from the fused section IDs and goes **one hop**:

- Follow `SUPERSEDES` in reverse to pull in the current version of an old hit.
- Fetch `REQUIRES` to list needed documents and fields.
- Fetch `ROUTES_TO` to name the responsible office in the answer.

Only fixed, parameterised Cypher is used. The model never writes queries.

Action routing itself is read from `data/seed/campus.yaml`, which also seeds the database and the graph. The n8n workflows hold their own copy of the mock inbox addresses.

## 6. Evidence assessment

Applied in order:

1. Drop chunks that are expired or not yet effective.
2. Drop chunks superseded by a newer version.
3. **Conflict:** two active versions of the same policy section with different content. Stop and say the guidance conflicts.
4. **Weak:** top rerank score below `RERANK_MIN_SCORE`, or no section tagged for the collected details (for example this programme and semester). Rewrite the query and retry once.
5. Still weak: stop and explain the limitation.

`RERANK_MIN_SCORE` starts as a provisional value and must be calibrated on a labelled test set.

## 7. Citations

Each citation shows document title, version and section, with page where available. Clicking opens `/policies/{doc_id}/{version}#{section}`, a viewer of the synthetic source with that section highlighted.

Citation data is built from chunk metadata, never from model text.
