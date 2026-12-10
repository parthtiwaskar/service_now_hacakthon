"""Chunk the synthetic policies and load them into Pinecone and Neo4j. Safe to re-run.

    python scripts/ingest.py --dry-run
    python scripts/ingest.py --pinecone --neo4j
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app import knowledge  # noqa: E402
from app.adapters.graph import Neo4jGraph  # noqa: E402
from app.config import get_settings  # noqa: E402


def records(chunks) -> list[dict]:
    """Only policy text is indexed. Student records and attachments never are."""
    return [
        {
            "_id": c.id,
            "chunk_text": "\n".join([f"{c.title}. {c.section_title}.", c.text, ", ".join(c.keywords)]).strip(),
            "category": c.category,
            "doc_id": c.doc_id,
            "version": c.version,
            "title": c.title,
            "section": c.section,
            "page": c.page,
            "issuing_office": c.issuing_office,
            "effective_from": c.effective_from,
            "effective_to": c.effective_to,
            "source_file": c.source_file,
        }
        for c in chunks
    ]


def load_pinecone(settings, chunks) -> None:
    from pinecone import Pinecone, SchemaBuilder

    pc = Pinecone(api_key=settings.pinecone_api_key)
    if not pc.indexes.exists(settings.pinecone_index):
        schema = (
            SchemaBuilder()
            .add_string_field(
                "chunk_text",
                embed={"model": settings.pinecone_embed_model, "dimension": settings.pinecone_embed_dimension},
                sparse_embed={"model": settings.pinecone_sparse_model},
            )
            .build()
        )
        # "category" is a filter field: Pinecone indexes it from the documents and rejects it in the schema.
        pc.indexes.create(
            name=settings.pinecone_index,
            schema=schema,
            deployment={"deployment_type": "managed", "cloud": settings.pinecone_cloud, "region": settings.pinecone_region},
        )
        print(f"Created index {settings.pinecone_index}")
    index = pc.index(name=settings.pinecone_index)
    try:  # clear first so removed sections do not linger
        index.documents.delete(namespace=settings.pinecone_namespace, delete_all=True)
    except Exception as exc:
        print(f"Nothing to clear yet ({type(exc).__name__})")
    docs = records(chunks)
    for start in range(0, len(docs), 96):
        index.documents.upsert(namespace=settings.pinecone_namespace, documents=docs[start : start + 96])
    print(f"Upserted {len(docs)} chunks. They can take about a minute to become searchable.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pinecone", action="store_true")
    parser.add_argument("--neo4j", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="parse and list chunks without contacting any service")
    args = parser.parse_args()

    chunks = knowledge.load_chunks()
    if args.dry_run or not (args.pinecone or args.neo4j):
        for c in chunks:
            print(f"{c.id:18} {c.category:14} page {c.page}  {c.section_title}")
        print(f"{len(chunks)} chunks. Pass --pinecone and/or --neo4j to load them.")
        return
    settings = get_settings()
    if args.pinecone:
        if not settings.pinecone_api_key:
            sys.exit("Set PINECONE_API_KEY first.")
        load_pinecone(settings, chunks)
    if args.neo4j:
        if not (settings.neo4j_uri and settings.neo4j_password):
            sys.exit("Set NEO4J_URI and NEO4J_PASSWORD first.")
        graph = Neo4jGraph(settings)
        graph.load(list(chunks))
        graph.driver.execute_query("MATCH (s:PolicySection) WHERE NOT s.id IN $ids DETACH DELETE s",
                                   ids=[c.id for c in chunks], database_=settings.neo4j_database)
        print(f"Loaded {len(chunks)} policy sections into Neo4j.")


if __name__ == "__main__":
    main()
