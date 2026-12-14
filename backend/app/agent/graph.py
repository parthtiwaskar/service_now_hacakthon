"""The agent team as LangGraph workflows with typed state, bounded retries and an audit trail.

The coordinator graph routes each turn to one topic specialist (its own subgraph), then to the
checker, then to the action desk. See team.py for what each may touch.

One graph run per student turn. The raw student message travels in the run context, never in
the saved state.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from datetime import date
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from .. import domain, emails, knowledge, safety
from ..adapters.llm import LLMError
from ..adapters.retriever import tokenize
from ..tools import ToolRejected, allowed_tools, validate_call
from .team import SPECIALISTS

log = logging.getLogger("triage.agent")

MAX_RETRIEVAL_RETRIES = 1
MAX_VERIFICATION_RETRIES = 1
MAX_CLARIFICATIONS = 3
RRF_K = 60


class TriageState(TypedDict, total=False):
    conversation_id: str
    student_id: str
    turn_id: str
    phase: str  # new | awaiting_clarification | awaiting_fix_feedback | awaiting_leave_form | done | stopped
    category: str | None
    slots: dict
    missing_slots: list
    flags: dict
    issue_seq: int
    other_categories: list
    intent: str  # information | action
    side: str | None  # phase to return to after a side question
    clarification_rounds: int
    query: str
    dense_hits: list | None
    sparse_hits: list | None
    fused: list
    facts: dict
    ranked: list
    evidence_ids: list
    evidence_verdict: str
    retrieval_retries: int
    verification_retries: int
    draft: dict
    removed_claims: int
    answer: dict | None
    answer_blocks: list
    citations: list
    leave: dict
    email: dict
    planned_action: dict | None
    action_result: dict | None
    stop_reason: str | None
    blocks: list
    prompt: dict
    route: str


TRANSIENT = ("dense_hits", "sparse_hits", "fused", "ranked", "draft", "route", "blocks", "prompt", "action_result", "stop_reason", "side", "removed_claims")


@dataclass
class TurnContext:
    event: str  # message | fix_feedback | leave_form | email_request | send_email
    text: str = ""
    fixed: bool | None = None
    form: dict | None = None
    email: dict | None = None


@dataclass
class Deps:
    llm: object
    retriever: object
    graph: object
    store: object
    runner: object
    settings: object


def text_block(text: str, citations: list | None = None, kind: str = "text") -> dict:
    return {"kind": kind, "text": text, "citations": citations or []}


def fresh_issue(state: dict) -> dict:
    return {
        "category": None, "slots": {}, "missing_slots": [], "flags": {}, "issue_seq": state.get("issue_seq", 0) + 1,
        "clarification_rounds": 0, "retrieval_retries": 0, "verification_retries": 0, "evidence_ids": [],
        "evidence_verdict": "", "answer": None, "answer_blocks": [], "citations": [], "leave": {}, "email": {},
        "planned_action": None, "facts": {}, "query": "", "other_categories": [], "intent": "action",
    }


def citation(chunk) -> dict:
    return {
        "id": chunk.id, "doc_id": chunk.doc_id, "title": chunk.title, "version": chunk.version,
        "section": chunk.section, "section_title": chunk.section_title, "page": chunk.page,
        "issuing_office": chunk.issuing_office, "effective_from": chunk.effective_from,
    }


def markdown_table(text: str) -> tuple[list[str], list[list[str]]] | None:
    rows = [[c.strip() for c in l.strip().strip("|").split("|")] for l in text.splitlines() if l.startswith("|")]
    rows = [r for r in rows if not all(set(c) <= set("-: ") for c in r)]
    return (rows[0], rows[1:]) if len(rows) > 1 else None


def is_question(state: dict) -> bool:
    """True when this turn answers a question and must not start any action."""
    return state.get("intent") == "information" or bool(state.get("side"))


def required_tags(category: str, slots: dict) -> set[str]:
    """Action flows must find a section carrying these tags, so the wrong section is never quoted."""
    if category == "it_wifi":
        return {slots["device"]}
    if category == "exams":
        return {"timetable", slots["programme"].split()[-1].lower(), f"sem{slots['semester']}"}
    if category == "fees":
        return set() if slots["topic"] == "other" else {slots["topic"]}
    if category == "hostel":
        return {slots["issue_type"]}
    return {"procedure"}


TABLE_POINTER = "The details are in the table below, copied from the policy."


FIGURE = r"\d+(?:[:.\-/]\d+)*"


def named_rows(claim: str, source: str) -> list[tuple[str, ...]]:
    """Table rows a sentence talks about, found by their first cell or a code such as CS501."""
    table = markdown_table(source)
    return [tuple(row) for row in (table[1] if table else [])
            if any(key.lower() in claim.lower() for key in [row[0], *re.findall(r"\b[A-Z]{2,}\d{2,}\b", " ".join(row))])]


def replace_retyped_rows(kept: list[tuple[str, dict]], chunks: dict) -> list[tuple[str, dict]]:
    """Rows are shown as the table that code copies. One quoted row is allowed if its figures are that row's own."""
    named = [{row for i in claim["citation_ids"] for row in named_rows(claim["text"], chunks[i].text)} for _, claim in kept]
    listing = len(set().union(*named)) >= 2
    result, pointed = [], False
    for (kind, claim), rows in zip(kept, named):
        own = {f for row in rows for f in re.findall(FIGURE, " ".join(row))}
        if not rows or not listing and set(re.findall(FIGURE, claim["text"])) <= own:
            result.append((kind, claim))
        elif not pointed:
            result.append(("sentences", {"text": TABLE_POINTER, "citation_ids": claim["citation_ids"]}))
            pointed = True
    return result


def find_conflicts(chunks) -> bool:
    seen: dict[tuple, str] = {}
    for c in chunks:
        key = (c.doc_id, c.section)
        if key in seen and seen[key] != c.text:
            return True
        seen[key] = c.text
    return False


NEGATION = re.compile(r"\b(not|no|never|cannot|without|neither|nor)\b|n['\u2019]t\b", re.IGNORECASE)


def flips_meaning(claim: str, source: str) -> bool:
    """A near copy of a source sentence that adds or drops a 'not' says the opposite."""

    def sentences(text: str) -> list[str]:
        # also split joined clauses, so "X may apply, but it is not automatic" is judged as two statements
        return re.split(r"(?<=[.!?;])\s+|,\s+(?:but|and|although|though|while)\s+|\n", text)

    def flipped(said: str) -> bool:
        words, close = set(tokenize(said)), []
        for sentence in sentences(source):
            other = set(tokenize(sentence))
            overlap = len(words & other) / len(words | other) if words and other else 0
            if overlap >= 0.75:
                close.append((overlap, bool(NEGATION.search(sentence))))
        best = max((overlap for overlap, _ in close), default=None)
        negated = bool(NEGATION.search(said))
        return best is not None and all(n != negated for overlap, n in close if overlap == best)

    return any(flipped(s) for s in sentences(claim))


def build_graph(deps: Deps, corpus):
    chunks = {c.id: c for c in corpus}

    def today() -> date:
        return deps.settings.today()

    def superseded() -> set[str]:
        return {c.supersedes for c in chunks.values() if c.supersedes and c.active_on(today())}

    def node(agent: str, name: str, fn):
        def run(state: TriageState, runtime: Runtime[TurnContext]):
            started = time.perf_counter()
            outcome = "error"
            update = {}
            try:
                update = fn(state, runtime.context) or {}
                outcome = update.get("stop_reason") or update.get("evidence_verdict") or "ok"
                return update
            finally:
                deps.store.audit(
                    conversation_id=state["conversation_id"],
                    request_id=state["turn_id"],
                    step=f"{agent}/{name}",
                    source_ids=update.get("evidence_ids") or update.get("fused") or [],
                    tool=(update.get("planned_action") or {}).get("tool", ""),
                    outcome=outcome,
                    duration_ms=int((time.perf_counter() - started) * 1000),
                )
        return run

    # ---------------- intake

    def entry_router(state, ctx):
        phase = state.get("phase", "new")
        base = {"blocks": [], "prompt": {"type": "none"}, "action_result": None, "stop_reason": None, "planned_action": None, "side": None}
        if ctx.event == "message":
            return base | {"route": "safety_screen"}
        flags = dict(state.get("flags", {}))
        if ctx.event == "fix_feedback" and phase == "awaiting_fix_feedback":
            flags["fixed"] = bool(ctx.fixed)
            return base | {"flags": flags, "route": "plan_action"}
        if ctx.event == "leave_form" and phase == "awaiting_leave_form":
            student = knowledge.students()[state["student_id"]]
            form = domain.LeaveForm.model_validate(ctx.form)
            if not form.errors(student, today()):
                names = {c["code"]: f"{c['code']} {c['name']}" for c in student["courses"]}
                leave = {
                    "leave_from": form.leave_from.isoformat(), "leave_to": form.leave_to.isoformat(),
                    "courses": [names[c] for c in form.courses],
                    "attachment": knowledge.campus()["medical_leave"]["attachment"]["label"],
                }
                flags["form_valid"] = True
                return base | {"flags": flags, "leave": leave, "route": "plan_action"}
        if ctx.event == "send_email" and phase == "awaiting_email" and ctx.email:
            flags["email_confirmed"] = True
            return base | {"flags": flags, "email": ctx.email, "route": "plan_action"}
        offered = state.get("intent") == "information" or state.get("category") == "fees"
        if ctx.event == "email_request" and offered and state.get("answer") and not flags.get("email_requested"):
            flags["email_requested"] = True
            return base | {"flags": flags, "route": "plan_action"}
        return base | {"blocks": [text_block("That step has already been handled. Send a message if you need something else.", kind="notice")], "route": "end"}

    def safety_screen(state, ctx):
        if safety.is_urgent(ctx.text):
            return {"stop_reason": "urgent", "route": "safe_stop"}
        return {"route": "understand"}

    def understand(state, ctx):
        student = knowledge.students()[state["student_id"]]
        phase = state.get("phase", "new")
        result = deps.llm.understand(ctx.text, phase=phase, category=state.get("category"),
                                     missing=state.get("missing_slots", []), student=student)
        if result.get("urgent"):
            return {"stop_reason": "urgent", "route": "safe_stop"}
        category = result["category"]
        intent = result.get("intent") if result.get("intent") in domain.INTENTS else "action"
        if phase == "awaiting_email_details":
            if emails.says_cancel(ctx.text):
                return {"stop_reason": "cancelled", "route": "safe_stop"}
            if not emails.asks_question(ctx.text):
                earlier = "" if emails.wants_email(ctx.text) else state["email"]["request"]
                return email_request(state, ctx.text, category, earlier)
        if phase == "awaiting_email" and (handled := review_draft(state, ctx, student, category)):
            return handled
        if emails.wants_email(ctx.text):
            return email_request(state, ctx.text, category)
        if phase == "awaiting_fix_feedback" and result.get("fixed") is not None:
            return {"flags": state["flags"] | {"fixed": result["fixed"]}, "route": "plan_action"}
        if phase in ("awaiting_fix_feedback", "awaiting_leave_form") and category == state["category"] and intent == "information":
            # Answer the question and keep the pending step.
            return {"side": phase, "retrieval_retries": 0, "verification_retries": 0, "route": "specialist"}
        if phase == "awaiting_fix_feedback" and category in (state["category"], "out_of_scope"):
            return {"blocks": [text_block("Did the steps fix the problem? Choose an answer below.")],
                    "prompt": {"type": "fix_feedback"}, "route": "end"}
        if phase == "awaiting_leave_form" and category in ("medical_leave", "out_of_scope"):
            return {"blocks": [text_block("Please use the application form below to continue.")],
                    "prompt": leave_prompt(student), "route": "end"}

        continuing = phase == "awaiting_clarification" and category == state.get("category")
        update = {} if continuing else fresh_issue(state)
        if category not in domain.CATEGORY_LABELS:
            return update | {"stop_reason": "out_of_scope", "route": "safe_stop"}
        others = [c for c in result.get("other_categories", []) if c in domain.CATEGORY_LABELS and c != category]
        if intent == "information" and not continuing:
            return update | {"category": category, "intent": "information", "other_categories": others, "route": "specialist"}

        slots = dict(state.get("slots", {})) if continuing else {}
        for key, value in result.get("slots", {}).items():
            cleaned = domain.clean_slot(key, value)
            if cleaned is not None and key in domain.REQUIRED_SLOTS[category]:
                slots[key] = cleaned
        if category == "exams":
            slots |= {"programme": student["programme"], "semester": student["semester"]}
        if category == "hostel" and "issue_type" in slots and "description" not in slots:
            slots |= {"description": domain.clean_slot("description", ctx.text)}  # the report itself describes it
        missing = [s for s in domain.REQUIRED_SLOTS[category] if slots.get(s) is None]
        return update | {"category": category, "intent": "action", "slots": slots, "missing_slots": missing,
                         "other_categories": others, "route": "specialist"}

    def email_request(state, text, guess, earlier=""):
        """A request to write an email: draft it, or ask for whatever is still missing."""
        request = f"{earlier}\n{text}" if earlier else text
        only_office = bool(earlier) and emails.is_office_answer(text)
        if only_office:
            office = emails.chosen_office(text)
        else:
            office = (state.get("category") if earlier else None) or emails.named_office(text)
        about = emails.says_what_about(earlier if only_office else request)
        if not office and about and guess in domain.CATEGORY_LABELS:
            office = guess
        update = {"clarification_rounds": state.get("clarification_rounds", 0)} if earlier else fresh_issue(state)
        update |= {"intent": "email", "category": office, "email": {"request": request}}
        if office and about:
            return update | {"route": "write_email"}
        if update["clarification_rounds"] >= MAX_CLARIFICATIONS:
            return update | {"stop_reason": "unclear", "route": "safe_stop"}
        departments = knowledge.departments_by_category()
        names = [d["name"] for d in departments.values()]
        listed = f"the {', '.join(names[:-1])} or {names[-1]}"
        if office:
            question = f"What should the email to the {departments[office]['name']} say? One short line is enough."
        elif about:
            question = f"Which office should it go to? I can write to {listed}."
        else:
            question = f"Sure. Who is it for, and what should it say? I can write to {listed}."
        return update | {"clarification_rounds": update["clarification_rounds"] + 1, "phase": "awaiting_email_details",
                         "blocks": [text_block(question)],
                         "prompt": {"type": "clarification", "options": [] if office else names}, "route": "end"}

    def review_draft(state, ctx, student, category):
        """A message typed while a draft is on screen. None means it is about something else."""
        if emails.says_cancel(ctx.text):
            return {"stop_reason": "cancelled", "route": "safe_stop"}
        edited = ctx.email and {"subject": ctx.email["subject"], "body": emails.paragraphs_of(ctx.email["body"], student)}
        keep = {"email": edited or state["email"]}  # what the student typed into the draft stays
        if emails.says_send(ctx.text) or emails.only_acknowledges(ctx.text):  # typing is not enough: sending is the button
            return keep | {"blocks": [text_block("Check the email below, then press Send email.")],
                           "prompt": email_prompt(state | keep), "route": "end"}
        if not emails.about_this_draft(ctx.text):
            if emails.wants_email(ctx.text):
                return None
            if emails.asks_question(ctx.text):
                if category != state["category"]:
                    return None
                # answer it and keep the draft
                return keep | {"side": "awaiting_email", "retrieval_retries": 0, "verification_retries": 0,
                               "route": "specialist"}
            if category not in (state["category"], "out_of_scope") and not emails.wants_change(ctx.text):
                return None
        return keep | {"route": "write_email"}

    def ask_clarification(state, ctx):
        rounds = state.get("clarification_rounds", 0) + 1
        if rounds > MAX_CLARIFICATIONS:
            return {"stop_reason": "unclear", "route": "safe_stop"}
        student = knowledge.students()[state["student_id"]]
        missing = state["missing_slots"]
        questions = {
            "device": "Which device are you using?",
            "location": "Where on campus are you?",
            "symptom": "What happens when you try to connect?",
            "building": "Which hostel building is it?",
            "room": "What is the room number?",
            "issue_type": "What kind of problem is it?",
            "description": "Describe the problem in a few words.",
            "topic": "What is your fee question about? For example a pending payment, a receipt, a late fee or a refund.",
        }
        options = {
            "device": list(domain.DEVICES.values()),
            "location": knowledge.campus()["buildings"],
            "symptom": list(domain.SYMPTOMS.values()),
            "topic": ["My payment is still pending", "I need a fee receipt", "Late fee", "I paid twice, can I get a refund?"],
            "building": knowledge.hostel_buildings(),
        }
        # Offer one answer at a time, plus a shortcut for the student's own room.
        choices = options.get(missing[0], [])
        if missing[0] in ("building", "room"):
            choices = [f"{student['hostel']}, room {student['room']}"]
        return {"clarification_rounds": rounds, "phase": "awaiting_clarification",
                "blocks": [text_block(" ".join(questions[m] for m in missing))],
                "prompt": {"type": "clarification", "options": choices}}

    # ---------------- retrieval

    def plan_retrieval(state, ctx):
        if state.get("retrieval_retries", 0):
            return {}  # keep the rewritten query
        category, slots = state["category"], state["slots"]
        if is_question(state):
            return {"query": ctx.text[:300]}
        if category == "it_wifi":
            query = f"{domain.DEVICES[slots['device']]} {domain.SYMPTOMS[slots['symptom']]} Aurelia-Student wifi steps"
        elif category == "exams":
            query = f"{slots['programme']} Semester {slots['semester']} end semester examination timetable instructions"
        elif category == "fees":
            query = {"payment_pending": "online fee payment pending on student portal", "receipt": "fee receipt download",
                     "late_fee": "late fee due date", "refund": "refund duplicate payment"}.get(slots["topic"]) or ctx.text[:200]
        elif category == "hostel":
            query = f"{domain.ISSUE_TYPES[slots['issue_type']]} hostel maintenance request"
        else:
            query = "apply for medical leave application procedure time limits after submission"
        return {"query": query}

    def search(kind: str):
        def run(state, ctx):
            try:
                hits = getattr(deps.retriever, kind)(state["query"], state["category"], 10)
            except Exception as exc:  # reported to the student as "cannot verify"
                log.warning("retrieval leg=%s error=%s", kind, type(exc).__name__)
                hits = None
            return {f"{kind}_hits": hits}
        return run

    def fuse(state, ctx):
        lists = [state.get("dense_hits"), state.get("sparse_hits")]
        if all(l is None for l in lists):
            return {"stop_reason": "unavailable", "route": "safe_stop"}
        scores: dict[str, float] = {}
        for hits in lists:
            for rank, cid in enumerate(hits or [], 1):
                if cid in chunks:
                    scores[cid] = scores.get(cid, 0) + 1 / (RRF_K + rank)
        return {"fused": sorted(scores, key=lambda i: (-scores[i], i)), "route": "graph_expand"}

    def graph_expand(state, ctx):
        try:
            facts = deps.graph.expand(state["fused"])
        except Exception as exc:  # version checks still work from chunk metadata
            log.warning("graph expansion skipped error=%s", type(exc).__name__)
            facts = {"added": [], "requires": [], "departments": []}
        return {"facts": facts, "fused": state["fused"] + [i for i in facts["added"] if i in chunks]}

    def rerank(state, ctx):
        candidates = [chunks[i] for i in state["fused"]]
        if state["category"] == "exams":  # never offer another programme's timetable as the student's
            mine = required_tags("exams", knowledge.students()[state["student_id"]])
            candidates = [c for c in candidates if "timetable" not in c.tags or mine <= set(c.tags)]
        if not candidates:
            return {"ranked": []}
        try:
            ranked = deps.retriever.rerank(state["query"], candidates, 8)
        except Exception as exc:
            log.warning("rerank skipped error=%s", type(exc).__name__)
            both = set(state.get("dense_hits") or []) & set(state.get("sparse_hits") or [])
            ranked = [(c.id, 1.0 if c.id in both else 0.0) for c in candidates[:8]]
        return {"ranked": ranked}

    def assess_evidence(state, ctx):
        old = superseded()
        usable = [(chunks[i], s) for i, s in state["ranked"]
                  if chunks[i].category == state["category"] and chunks[i].active_on(today()) and f"{chunks[i].doc_id}@{chunks[i].version}" not in old]
        if find_conflicts([c for c, _ in usable]):
            return {"evidence_verdict": "conflict", "stop_reason": "conflict", "route": "safe_stop"}
        tags = set() if is_question(state) else required_tags(state["category"], state["slots"])
        minimum = deps.settings.rerank_min_score
        minimum = deps.retriever.min_score if minimum is None else minimum
        strong = bool(usable) and max(s for _, s in usable) >= minimum and any(tags <= set(c.tags) for c, _ in usable)
        if strong:
            return {"evidence_verdict": "sufficient", "evidence_ids": [c.id for c, _ in usable], "route": "synthesize_answer"}
        if state.get("retrieval_retries", 0) < MAX_RETRIEVAL_RETRIES:
            return {"evidence_verdict": "weak", "route": "rewrite_query"}
        return {"evidence_verdict": "weak", "stop_reason": "insufficient", "route": "safe_stop"}

    def rewrite_query(state, ctx):
        return {"retrieval_retries": state.get("retrieval_retries", 0) + 1,
                "query": deps.llm.rewrite(state["category"], state["query"])}

    # ---------------- answer

    def synthesize_answer(state, ctx):
        evidence = [chunks[i] for i in state["evidence_ids"]]
        asked = is_question(state)
        question = ctx.text if asked or state["category"] in ("exams", "fees") else state["query"]
        details = {} if asked else state["slots"]
        if asked and state["category"] == "exams":
            student = knowledge.students()[state["student_id"]]
            details = {"programme": student["programme"], "semester": student["semester"]}
        draft = deps.llm.synthesize(question=question, category=state["category"], slots=details,
                                    evidence=evidence, intent="information" if asked else "action",
                                    instructions=SPECIALISTS[state["category"]].instructions)
        return {"draft": draft}

    def verify_citations(state, ctx):
        category, draft = state["category"], state["draft"]
        allowed = set(state["evidence_ids"])
        claims = [(kind, c) for kind in ("sentences", "steps") for c in draft.get(kind, [])]
        # 1. citations exist, 2. figures appear in the source, 3. no blocked claims, no invented procedure,
        # 4. no dropped or added "not"
        candidates = []
        for kind, claim in claims:
            ids = claim.get("citation_ids") or []
            if not ids or not set(ids) <= allowed or safety.is_blocked_claim(claim["text"], category):
                continue
            # steps are shown only where the cited policy has a numbered procedure, so none is made up
            if kind == "steps" and not any(re.search(r"(?m)^\d+\.\s", chunks[i].text) for i in ids):
                continue
            source = " ".join(chunks[i].text for i in ids)
            figures = re.findall(FIGURE, claim["text"])
            if any(not re.search(rf"(?<![\d:\-]){re.escape(f)}(?![\d:\-])", source) for f in figures):
                continue
            if flips_meaning(claim["text"], source):
                continue
            candidates.append((kind, claim))
        # 5. support check by a second model that did not write the answer
        supported = deps.llm.check_support([c for _, c in candidates], chunks)
        kept = [(k, c) for (k, c), ok in zip(candidates, supported) if ok]
        removed = len(claims) - len(kept)
        kept = replace_retyped_rows(kept, chunks)  # 6.
        sentences = [c for k, c in kept if k == "sentences"]
        steps = [c for k, c in kept if k == "steps"]

        asked = is_question(state)
        if asked:
            complete = bool(sentences or steps)
        else:
            complete = bool(steps) if category in ("it_wifi", "medical_leave") else bool(sentences)
        if not complete:
            if state.get("verification_retries", 0) < MAX_VERIFICATION_RETRIES:
                return {"verification_retries": 1, "route": "revise"}
            return {"stop_reason": "unverified", "route": "safe_stop"}

        blocks = [text_block(s["text"], s["citation_ids"]) for s in sentences]
        if steps:
            blocks.append({"kind": "steps", "items": [{"text": s["text"], "citations": s["citation_ids"]} for s in steps]})
        cited = [i for _, c in kept for i in c["citation_ids"]]
        # Tables are copied from the source by code, so no model can alter a figure, date or room.
        if asked:
            for chunk in (chunks[i] for i in dict.fromkeys(cited)):
                table = markdown_table(chunk.text)
                if table:
                    blocks.append({"kind": "table", "columns": table[0], "rows": table[1], "citations": [chunk.id]})
        elif category == "exams":
            tags = required_tags(category, state["slots"])
            for chunk in (chunks[i] for i in state["evidence_ids"]):
                table = markdown_table(chunk.text)
                if table and tags <= set(chunk.tags):
                    blocks.append({"kind": "table", "columns": table[0], "rows": table[1], "citations": [chunk.id]})
                    cited.append(chunk.id)
                    upcoming = [(date.fromisoformat(r[0]) - today()).days for r in table[1]]
                    if any(0 <= days <= 7 for days in upcoming):
                        blocks.append(text_block("An exam on this timetable is within 7 days.", [chunk.id], "notice"))
        return {"answer": {"sentences": sentences, "steps": steps}, "answer_blocks": blocks, "blocks": blocks,
                "removed_claims": removed,
                "citations": [citation(chunks[i]) for i in dict.fromkeys(cited)], "route": "plan_action"}

    # ---------------- emails the student asks for

    def email_prompt(state):
        department = knowledge.departments_by_category()[state["category"]]
        student = knowledge.students()[state["student_id"]]
        return {"type": "email_draft", "draft": {
            "to_name": department["name"], "to": department["inbox"], "subject": state["email"]["subject"],
            "body": emails.full_body(state["email"]["body"], department["name"], student)}}

    def write_email(state, ctx):
        office = knowledge.departments_by_category()[state["category"]]["name"]
        email = state.get("email") or {}
        previous = email if "body" in email else None
        request = email.get("request") or ctx.text
        try:
            draft = deps.llm.draft_email(request=request, office=office, category=state["category"], previous=previous)
        except LLMError as exc:  # a plain draft the student can edit is better than an error
            log.warning("email draft made without the model: %s", exc)
            draft = previous or emails.template_draft(request, state["category"])
        return {"draft": draft}

    def check_email(state, ctx):
        email = state.get("email") or {}
        previous = email if "body" in email else None
        request = email.get("request") or ctx.text
        source = " ".join([request, ctx.text, *([previous["subject"], previous["body"]] if previous else [])])
        draft = emails.check_draft(state["draft"], source, state["category"])
        if previous:
            said = "I changed the email." if draft else "I could not make that change safely, so the email is as it was."
            draft = draft or previous
        else:
            said = "I wrote this email for you."
            # the plain draft repeats the student's words, so it is checked like any other
            draft = draft or emails.check_draft(emails.template_draft(request, state["category"]), source, state["category"])
            if not draft:
                draft = emails.plain_draft(state["category"])
                said = "I can't write that something is approved, so this asks about its status instead."
        return {"email": draft, "phase": "awaiting_email",
                "blocks": [text_block(f"{said} Read it, change anything you like, then press Send email.")],
                "prompt": email_prompt(state | {"email": draft})}

    # ---------------- action

    def leave_prompt(student):
        rules = knowledge.campus()["medical_leave"]
        return {"type": "leave_form", "form": {"courses": student["courses"], "attachment": rules["attachment"], "max_days": rules["max_days"]}}

    def pending_prompt(state):
        if state["side"] == "awaiting_email":
            return email_prompt(state)
        if state["side"] == "awaiting_leave_form":
            return leave_prompt(knowledge.students()[state["student_id"]])
        return {"type": "fix_feedback"}

    def plan_action(state, ctx):
        category, flags = state["category"], state.get("flags", {})
        if state.get("intent") == "email" and not state.get("side"):
            # the student pressed Send: the words are theirs now, so no model touches them again
            try:
                validate_call(state, "send_email", state["email"])
            except ToolRejected as exc:
                log.warning("tool call rejected: %s", exc)
                return {"stop_reason": "action_rejected", "route": "safe_stop"}
            return {"planned_action": {"tool": "send_email", "args": state["email"]}, "route": "execute_tool"}
        if state.get("side"):
            return {"phase": state["side"], "prompt": pending_prompt(state), "route": "end"}
        if state.get("intent") == "information" and not flags.get("email_requested"):
            return {"phase": "done", "prompt": {"type": "offer_email"}, "route": "end"}
        if category == "it_wifi" and "fixed" not in flags and state.get("intent") != "information":
            return {"flags": flags | {"troubleshooting_shown": True}, "phase": "awaiting_fix_feedback",
                    "prompt": {"type": "fix_feedback"}, "route": "end"}
        if category == "medical_leave" and not flags.get("form_valid") and state.get("intent") != "information":
            return {"phase": "awaiting_leave_form", "prompt": leave_prompt(knowledge.students()[state["student_id"]]), "route": "end"}
        if category == "fees" and not flags.get("email_requested"):
            return {"phase": "done", "prompt": {"type": "offer_email"}, "route": "end"}
        tools = allowed_tools(state)
        if not tools:
            return {"phase": "done", "route": "end"}
        context = {"category": category, "slots": state.get("slots", {}), "fixed": flags.get("fixed"),
                   "citation_ids": [c["id"] for c in state.get("citations", [])]}
        for _ in range(2):  # one repair attempt
            name, args = deps.llm.choose_tool(context, tools)
            try:
                validate_call(state, name, args)
                return {"planned_action": {"tool": name, "args": args}, "route": "execute_tool"}
            except ToolRejected as exc:
                log.warning("tool call rejected: %s", exc)
        return {"stop_reason": "action_rejected", "route": "safe_stop"}

    def execute_tool(state, ctx):
        action = state["planned_action"]
        result = deps.runner.execute(state, action["tool"], action["args"])
        return {"action_result": result, "phase": "done", "planned_action": action}

    def safe_stop(state, ctx):
        reason = state["stop_reason"]
        messages = {
            "urgent": safety.URGENT_MESSAGE,
            "out_of_scope": "I can only help with IT and Wi-Fi, exams, fees, hostel matters and medical leave in this demo.",
            "unclear": "I could not collect the details I need. Please start again and include them in one message.",
            "insufficient": "I could not find approved guidance that answers this, so I have not taken any action. Please contact the relevant office.",
            "conflict": "The current guidance on this appears to conflict, so I have not taken any action. Please contact the relevant office.",
            "unverified": "I could not confirm an answer against the source documents, so I have not taken any action.",
            "unavailable": "I cannot check the policy documents right now, so I have not taken any action. Please try again shortly.",
            "action_rejected": "I could not safely complete that action, so nothing was submitted.",
            "cancelled": "Okay, I have not sent anything.",
        }
        blocks = [text_block(messages[reason], kind="notice")]
        if state.get("side") and reason != "urgent":
            return {"phase": state["side"], "blocks": blocks, "prompt": pending_prompt(state)}
        return {"phase": "stopped", "blocks": blocks, "prompt": {"type": "none"}}

    # ---------------- the team

    def specialist_start(state):
        if state.get("route") == "revise":  # the checker rejected the draft
            return "synthesize_answer"
        if state.get("missing_slots") and not is_question(state):
            return "ask_clarification"
        return "plan_retrieval"

    def specialist_graph(spec):
        """One topic agent: ask for what is missing, or search its documents and draft an answer."""
        sub = StateGraph(TriageState, context_schema=TurnContext)
        for name, fn in {
            "ask_clarification": ask_clarification, "plan_retrieval": plan_retrieval, "dense_search": search("dense"),
            "sparse_search": search("sparse"), "fuse": fuse, "graph_expand": graph_expand, "rerank": rerank,
            "assess_evidence": assess_evidence, "rewrite_query": rewrite_query, "synthesize_answer": synthesize_answer,
        }.items():
            sub.add_node(name, node(spec.node, name, fn))
        sub.add_conditional_edges(START, specialist_start, ["ask_clarification", "plan_retrieval", "synthesize_answer"])
        sub.add_edge("ask_clarification", END)
        sub.add_edge("plan_retrieval", "dense_search")
        sub.add_edge("plan_retrieval", "sparse_search")
        sub.add_edge(["dense_search", "sparse_search"], "fuse")
        sub.add_conditional_edges("fuse", lambda s: END if s["route"] == "safe_stop" else "graph_expand", ["graph_expand", END])
        sub.add_edge("graph_expand", "rerank")
        sub.add_edge("rerank", "assess_evidence")
        sub.add_conditional_edges("assess_evidence", lambda s: END if s["route"] == "safe_stop" else s["route"],
                                  ["synthesize_answer", "rewrite_query", END])
        sub.add_edge("rewrite_query", "plan_retrieval")
        sub.add_edge("synthesize_answer", END)
        return sub.compile()

    def specialist_of(state) -> str:
        return SPECIALISTS[state["category"]].node

    def after_specialist(state):
        if state.get("stop_reason"):
            return "safe_stop"
        return END if state.get("prompt", {}).get("type") == "clarification" else "checker"

    graph = StateGraph(TriageState, context_schema=TurnContext)
    for agent, name, label, fn in [
        ("coordinator", "entry_router", "entry_router", entry_router),
        ("coordinator", "safety_screen", "safety_screen", safety_screen),
        ("coordinator", "understand", "understand", understand),
        ("checker", "checker", "verify_citations", verify_citations),
        ("email_writer", "write_email", "write_email", write_email),
        ("checker", "check_email", "check_email", check_email),
        ("action_desk", "plan_action", "plan_action", plan_action),
        ("action_desk", "execute_tool", "execute_tool", execute_tool),
        ("coordinator", "safe_stop", "safe_stop", safe_stop),
    ]:
        graph.add_node(name, node(agent, label, fn))
    specialists = [spec.node for spec in SPECIALISTS.values()]
    for spec in SPECIALISTS.values():
        graph.add_node(spec.node, specialist_graph(spec))
        graph.add_conditional_edges(spec.node, after_specialist, ["checker", "safe_stop", END])

    def routed(source: str, targets: list[str]):
        graph.add_conditional_edges(source, lambda s: s["route"], {t: (END if t == "end" else t) for t in targets})

    graph.add_edge(START, "entry_router")
    routed("entry_router", ["safety_screen", "plan_action", "end"])
    routed("safety_screen", ["understand", "safe_stop"])
    graph.add_conditional_edges(
        "understand",
        lambda s: specialist_of(s) if s["route"] == "specialist" else (END if s["route"] == "end" else s["route"]),
        [*specialists, "write_email", "plan_action", "safe_stop", END],
    )
    graph.add_edge("write_email", "check_email")
    graph.add_edge("check_email", END)
    graph.add_conditional_edges("checker", lambda s: specialist_of(s) if s["route"] == "revise" else s["route"],
                                [*specialists, "plan_action", "safe_stop"])
    routed("plan_action", ["execute_tool", "safe_stop", "end"])
    graph.add_edge("execute_tool", END)
    graph.add_edge("safe_stop", END)
    return graph.compile()
