"""Policy graph. Fixed, parameterised queries only; the model never writes Cypher."""
from __future__ import annotations

from ..knowledge import Chunk, campus


class MemoryGraph:
    def __init__(self, chunks):
        self.chunks = {c.id: c for c in chunks}

    def expand(self, ids: list[str]) -> dict:
        """One hop: newer versions of old hits, required documents and responsible offices."""
        newer, requires, departments = [], set(), set()
        for cid in ids:
            chunk = self.chunks.get(cid)
            if not chunk:
                continue
            requires.update(chunk.requires)
            departments.update(chunk.routes_to)
            for other in self.chunks.values():
                if other.supersedes == f"{chunk.doc_id}@{chunk.version}" and other.section == chunk.section:
                    newer.append(other.id)
        return {"added": [i for i in newer if i not in ids], "requires": sorted(requires), "departments": sorted(departments)}


class Neo4jGraph:
    EXPAND = (
        "MATCH (s:PolicySection) WHERE s.id IN $ids "
        "OPTIONAL MATCH (n:PolicySection)-[:SUPERSEDES]->(s) "
        "OPTIONAL MATCH (s)-[:REQUIRES]->(r:RequiredDocument) "
        "OPTIONAL MATCH (s)-[:ROUTES_TO]->(d:Department) "
        "RETURN collect(DISTINCT n.id) AS added, collect(DISTINCT r.id) AS requires, collect(DISTINCT d.id) AS departments"
    )

    def __init__(self, settings):
        from neo4j import GraphDatabase

        self.database = settings.neo4j_database
        self.driver = GraphDatabase.driver(
            settings.neo4j_uri,
            auth=(settings.neo4j_user, settings.neo4j_password),
            connection_timeout=settings.neo4j_timeout,
            connection_acquisition_timeout=settings.neo4j_timeout * 2,
            max_transaction_retry_time=settings.neo4j_timeout,
        )

    def expand(self, ids: list[str]) -> dict:
        records, _, _ = self.driver.execute_query(self.EXPAND, ids=ids, database_=self.database)
        row = records[0] if records else {"added": [], "requires": [], "departments": []}
        return {
            "added": [i for i in row["added"] if i not in ids],
            "requires": sorted(row["requires"]),
            "departments": sorted(row["departments"]),
        }

    def load(self, chunks: list[Chunk]) -> None:
        """Idempotent load used by scripts/ingest.py."""
        run = lambda q, **p: self.driver.execute_query(q, database_=self.database, **p)
        for label in ("Document", "PolicySection", "Category", "Department", "RequiredDocument"):
            run(f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS FOR (n:{label}) REQUIRE n.id IS UNIQUE")
        for department in campus()["departments"]:
            run("MERGE (d:Department {id: $id}) SET d.name = $name", id=department["id"], name=department["name"])
        for key, label in campus()["required_documents"].items():
            run("MERGE (r:RequiredDocument {id: $id}) SET r.name = $name", id=key, name=label)
        for c in chunks:
            run(
                "MERGE (d:Document {id: $doc}) SET d.title = $title, d.version = $version, d.synthetic = true "
                "MERGE (s:PolicySection {id: $id}) SET s.section = $section, s.title = $section_title, s.page = $page, "
                "  s.source_file = $source_file, s.issuing_office = $office, s.effective_from = $from, s.effective_to = $to "
                "MERGE (cat:Category {id: $category}) "
                "MERGE (d)-[:CONTAINS]->(s) MERGE (s)-[:APPLIES_TO]->(cat)",
                doc=f"{c.doc_id}@{c.version}", title=c.title, version=c.version, id=c.id, section=c.section,
                section_title=c.section_title, page=c.page, source_file=c.source_file, office=c.issuing_office,
                category=c.category, **{"from": c.effective_from, "to": c.effective_to},
            )
            for dep in c.routes_to:
                run("MATCH (s:PolicySection {id: $id}), (d:Department {id: $dep}) MERGE (s)-[:ROUTES_TO]->(d)", id=c.id, dep=dep)
            for req in c.requires:
                run("MATCH (s:PolicySection {id: $id}), (r:RequiredDocument {id: $req}) MERGE (s)-[:REQUIRES]->(r)", id=c.id, req=req)
        for c in chunks:
            if c.supersedes:
                run(
                    "MATCH (new:PolicySection {id: $id}), (old:PolicySection {id: $old}) MERGE (new)-[:SUPERSEDES]->(old)",
                    id=c.id, old=f"{c.supersedes}#{c.section}",
                )
