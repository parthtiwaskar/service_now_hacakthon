"""Wires adapters from configuration and runs one student turn."""
from __future__ import annotations

import logging
import threading
from collections import defaultdict
from dataclasses import asdict

from . import domain, knowledge
from .adapters.automation import MockAutomation, N8nAutomation
from .adapters.graph import MemoryGraph, Neo4jGraph
from .adapters.llm import GroqLLM, MockLLM
from .adapters.retriever import LocalRetriever, PineconeRetriever
from .agent import present
from .agent.graph import TRANSIENT, Deps, TurnContext, build_graph
from .config import Settings
from .store import SqlStore, new_id
from .tools import ToolRunner

log = logging.getLogger("triage")


class Services:
    def __init__(self, settings: Settings):
        settings.check()
        self.settings = settings
        self.providers = settings.providers()
        corpus = knowledge.load_chunks()

        self.store = (SqlStore(sqlite_path=settings.sqlite_path) if self.providers["store"] == "sqlite"
                      else SqlStore(postgres_url=settings.supabase_db_url))
        if self.providers["store"] == "sqlite":
            self.seed_reference_data()
        self.automation = (MockAutomation() if self.providers["automation"] == "mock"
                           else N8nAutomation(settings.n8n_base_url, settings.n8n_webhook_secret, settings.n8n_timeout))
        self.runner = ToolRunner(self.store, self.automation, settings)
        deps = Deps(
            llm=MockLLM() if self.providers["llm"] == "mock" else GroqLLM(settings),
            retriever=LocalRetriever(corpus) if self.providers["retriever"] == "mock" else PineconeRetriever(settings),
            graph=MemoryGraph(corpus) if self.providers["graph"] == "mock" else Neo4jGraph(settings),
            store=self.store,
            runner=self.runner,
            settings=settings,
        )
        self.deps = deps
        self.graph = build_graph(deps, corpus)
        self._locks: dict[str, threading.Lock] = defaultdict(threading.Lock)

    def seed_reference_data(self) -> None:
        for student in knowledge.students().values():
            self.store.upsert_student(student)
        for department in knowledge.campus()["departments"]:
            self.store.upsert_department(department)

    def run_turn(self, conversation: dict, turn: domain.TurnRequest) -> dict:
        cid = conversation["id"]
        # Serialise turns per conversation so a double click cannot run an action twice.
        with self._locks[cid]:
            stored = self.store.get_turn(cid, turn.client_turn_id)
            if stored:
                return stored
            current = self.store.get_conversation(cid)
            state = current["state"] | {
                "conversation_id": cid,
                "student_id": current["student_id"],
                "turn_id": new_id(),
                "phase": current["phase"],
            }
            context = TurnContext(
                event=turn.type,
                text=turn.text.strip(),
                fixed=turn.fixed,
                form=turn.form.model_dump(mode="json") if turn.form else None,
                email=turn.email.model_dump() if turn.email else None,
            )
            final = self.graph.invoke(state, context=context, config={"recursion_limit": 40})
            response = present.response(final)
            self.store.save_conversation(cid, {k: v for k, v in final.items() if k not in TRANSIENT})
            self.store.save_turn(cid, turn.client_turn_id, response)
            log.info("turn=%s conversation=%s category=%s phase=%s", state["turn_id"], cid, final.get("category"), final.get("phase"))
            return response
