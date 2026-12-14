import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { api, ApiError, type Session } from "../api";
import AgentPanel, { agentState } from "../components/AgentPanel";
import AnswerCard from "../components/AnswerCard";
import EmailComposer from "../components/EmailComposer";
import Icon, { type IconName } from "../components/Icon";
import LeaveForm from "../components/LeaveForm";
import type { DeliveryUpdate, Overview, RequestSummary, TurnResponse } from "../types";

type Entry = { role: "student"; text: string } | { role: "assistant"; response: TurnResponse };
type Stored = { conversationId: string; entries: Entry[] };
type Turn = { type: string; client_turn_id: string } & Record<string, unknown>;

const EMPTY: Stored = { conversationId: "", entries: [] };

// What the agent is able to do. Each opens the matching policies; none starts a task for you.
const SKILLS: { topic: string; icon: IconName; tint: string; title: string; text: string }[] = [
  { topic: "it_wifi", icon: "wifi", tint: "bg-blush", title: "IT and Wi-Fi", text: "Troubleshoots, then raises a ticket" },
  { topic: "exams", icon: "exam", tint: "bg-butter", title: "Exams", text: "Fetches your timetable and rules" },
  { topic: "fees", icon: "fees", tint: "bg-brand-100", title: "Fees", text: "Answers with sources, emails them" },
  { topic: "hostel", icon: "hostel", tint: "bg-blush", title: "Hostel", text: "Reports repairs to facilities" },
  { topic: "medical_leave", icon: "leave", tint: "bg-butter", title: "Medical leave", text: "Prepares and submits your form" },
];

// randomUUID needs HTTPS or localhost; a phone opening the dev server by IP address has neither.
const turnId = () => crypto.randomUUID?.() ?? Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");

function Composer({ busy, large, onSend }: { busy: boolean; large: boolean; onSend: (text: string) => void }) {
  const [text, setText] = useState("");
  const submit = () => {
    if (!text.trim() || busy) return;
    onSend(text.trim());
    setText("");
  };
  return (
    <form
      className="rounded-3xl border border-brand-200 bg-white p-2 focus-within:border-brand-500"
      style={{ boxShadow: "0 14px 40px rgb(251 106 40 / 0.14)" }}
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <label htmlFor="task" className="sr-only">
        {large ? "Describe a task or ask a question" : "Add a detail or ask a follow-up"}
      </label>
      <textarea
        id="task"
        rows={large ? 3 : 1}
        maxLength={1000}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            submit();
          }
        }}
        placeholder={large ? "Describe a task, ask about campus rules, or ask me to write an email…" : "Add a detail or ask a follow-up…"}
        enterKeyHint="send"
        className="block w-full resize-none bg-transparent px-3 py-2 text-base outline-none placeholder:text-muted/70"
      />
      <div className="flex items-center justify-between gap-2 pl-3">
        <p className="hidden text-xs text-muted sm:block">Cites campus policy · Shows what it does · Demo details only</p>
        <button className="btn-primary ml-auto" disabled={busy || !text.trim()}>
          {large ? "Run task" : "Send"}
          <Icon name="arrow" className="size-4" />
        </button>
      </div>
    </form>
  );
}

function Home({ session, busy, onSend }: { session: Session; busy: boolean; onSend: (text: string) => void }) {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [requests, setRequests] = useState<RequestSummary[] | null>(null);
  useEffect(() => {
    api<Overview>("/api/overview").then(setOverview).catch(() => setOverview(null));
    api<RequestSummary[]>("/api/requests").then(setRequests).catch(() => setRequests(null));
  }, []);
  const day = (iso: string) => new Date(`${iso}T00:00:00`);
  const away = (iso: string) => Math.round((day(iso).getTime() - day(overview!.today).getTime()) / 86_400_000);

  return (
    <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_20rem]">
      <div className="space-y-6">
        <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">
          Hey {session.student.name.split(" ")[0]},
          <span className="block text-muted">what should I take care of?</span>
        </h1>
        <Composer busy={busy} large onSend={onSend} />

        <section aria-label="What the agent can do">
          <h2 className="eyebrow mb-3">What I can handle</h2>
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
            {SKILLS.map((s) => (
              <li key={s.topic}>
                <Link to={`/library?topic=${s.topic}`} className="card flex h-full flex-col gap-3 !p-4 hover:border-brand-400">
                  <span className={`grid size-11 place-items-center rounded-full text-brand-700 ${s.tint}`}>
                    <Icon name={s.icon} />
                  </span>
                  <span>
                    <span className="block font-semibold">{s.title}</span>
                    <span className="block text-xs text-muted">{s.text}</span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>

        <section className="card">
          <h2 className="eyebrow mb-3">Your agent team</h2>
          <ol className="grid gap-3 text-sm sm:grid-cols-4">
            {[
              ["Coordinator", "Works out what you need and hands it to one topic agent"],
              ["Topic agent", "Reads only its own institute documents and cites them"],
              ["Checker", "Drops anything those documents do not support"],
              ["Action desk", "Submits only what is allowed, never approvals"],
            ].map(([title, text], i) => (
              <li key={title}>
                <span className="mb-1 grid size-7 place-items-center rounded-full bg-ink text-xs font-bold text-white">{i + 1}</span>
                <p className="font-semibold">{title}</p>
                <p className="text-xs text-muted">{text}</p>
              </li>
            ))}
          </ol>
        </section>
      </div>

      <div className="space-y-4">
        <section className="card">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-bold">Upcoming exams</h2>
            {overview?.source && (
              <Link
                to={`/policies/${overview.source.doc_id}/${overview.source.version}#section-${overview.source.section}`}
                className="text-xs font-semibold text-brand-600"
              >
                Timetable
              </Link>
            )}
          </div>
          {overview && overview.exams.length === 0 && <p className="text-sm text-muted">No upcoming exams listed.</p>}
          <ul className="space-y-2">
            {overview?.exams.slice(0, 4).map((e) => (
              <li key={e.course} className="flex items-center gap-3">
                <span className="grid w-12 shrink-0 place-items-center rounded-2xl bg-brand-100 py-1 text-brand-700">
                  <span className="text-base leading-none font-bold">{day(e.date).getDate()}</span>
                  <span className="text-[10px] font-semibold uppercase">{day(e.date).toLocaleString("en", { month: "short" })}</span>
                </span>
                <span className="min-w-0">
                  <span className="block truncate text-sm font-semibold">{e.course}</span>
                  <span className="block text-xs text-muted">
                    {e.room} · in {away(e.date)} days
                  </span>
                </span>
              </li>
            ))}
          </ul>
        </section>

        <section className="card">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-bold">Your requests</h2>
            <Link to="/requests" className="text-xs font-semibold text-brand-600">
              View all
            </Link>
          </div>
          {requests?.length === 0 && <p className="text-sm text-muted">Nothing yet. Tasks that submit something appear here.</p>}
          <ul className="space-y-2">
            {requests?.slice(0, 3).map((r) => (
              <li key={r.reference}>
                <Link to={`/requests/${r.reference}`} className="block rounded-2xl border border-line p-3 hover:border-brand-400">
                  <span className="block font-mono text-sm font-semibold">{r.reference}</span>
                  <span className="text-xs text-muted">
                    {r.category} · {r.status_label}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}

export default function Workspace({ session }: { session: Session }) {
  const key = `demo-task-${session.student.id}`;
  const [task, setTask] = useState<Stored>(() => JSON.parse(sessionStorage.getItem(key) ?? "null") ?? EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [failed, setFailed] = useState<{ turn: Turn; label: string } | null>(null);
  const inFlight = useRef(false);
  const taskRef = useRef(task);
  const latest = useRef<HTMLDivElement>(null);
  const location = useLocation();
  const navigate = useNavigate();

  const store = useCallback(
    (next: Stored) => {
      taskRef.current = next;
      sessionStorage.setItem(key, JSON.stringify(next));
      setTask(next);
    },
    [key],
  );

  // What the student typed into the open email draft, so a follow-up message keeps it.
  const edited = useRef<{ subject: string; body: string } | null>(null);

  const reset = useCallback(() => {
    edited.current = null;
    store(EMPTY);
    setError(null);
    setFailed(null);
    window.scrollTo(0, 0);
  }, [store]);

  // The sidebar's "New task" button arrives here as navigation state.
  useEffect(() => {
    if ((location.state as { newTask?: number } | null)?.newTask && !inFlight.current) {
      reset();
      navigate(location.pathname, { replace: true, state: null });
    }
  }, [location, navigate, reset]);

  const send = useCallback(
    async (turn: Turn, label: string, isRetry = false) => {
      if (inFlight.current) return;
      inFlight.current = true;
      setBusy(true);
      setError(null);
      setFailed(null);
      try {
        let current = taskRef.current;
        if (!current.conversationId) {
          const created = await api<{ conversation_id: string }>("/api/conversations", {});
          current = { ...current, conversationId: created.conversation_id };
        }
        if (!isRetry) current = { ...current, entries: [...current.entries, { role: "student", text: label }] };
        store(current);
        const response = await api<TurnResponse>(`/api/conversations/${current.conversationId}/turns`, turn);
        // Read the entries again: an earlier email may have finished while this turn was running.
        store({ ...current, entries: [...taskRef.current.entries, { role: "assistant", response }] });
      } catch (e) {
        const failure = e instanceof ApiError ? e : new ApiError(0, "Something went wrong.");
        if (failure.status === 404) store(EMPTY);
        setError(failure);
        // Retrying reuses the same turn id, so an action can never run twice.
        if (failure.status !== 422) setFailed({ turn, label });
      } finally {
        inFlight.current = false;
        setBusy(false);
      }
    },
    [store],
  );

  const message = (value: string) => {
    const email = edited.current;
    edited.current = null;
    const keep = email && email.subject.trim().length >= 3 && email.body.trim().length >= 10;
    return send({ type: "message", client_turn_id: turnId(), text: value, ...(keep ? { email } : {}) }, value);
  };

  // Email goes out after the answer arrives, so follow each one until it is sent or has failed.
  const sending = task.entries
    .flatMap((e) => (e.role === "assistant" && e.response.result?.delivery === "sending" ? [e.response.result.reference] : []))
    .join();
  useEffect(() => {
    if (!sending) return;
    const timer = setInterval(() => {
      for (const reference of sending.split(",")) {
        api<DeliveryUpdate>(`/api/requests/${encodeURIComponent(reference)}/delivery`)
          .then(({ result, step }) => {
            if (result.delivery === "sending") return;
            const current = taskRef.current;
            store({
              ...current,
              entries: current.entries.map((e) =>
                e.role === "assistant" && e.response.result?.reference === reference
                  ? {
                      ...e,
                      response: {
                        ...e.response,
                        result,
                        progress: e.response.progress.map((s) => (s.key === "email" ? { ...s, ...step } : s)),
                      },
                    }
                  : e,
              ),
            });
          })
          .catch(() => {}); // the next tick tries again
      }
    }, 2000);
    return () => clearInterval(timer);
  }, [sending, store]);

  // Bring the newest input to the top, so its result is read from the start.
  useEffect(() => {
    if (task.entries.length > 1) latest.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [task.entries.length]);

  const entries = task.entries;
  const last = entries[entries.length - 1];
  const prompt = !busy && last?.role === "assistant" ? last.response.prompt : null;
  const reply = [...entries].reverse().find((e) => e.role === "assistant");
  const response = reply?.role === "assistant" ? reply.response : null;
  // A rejected form adds the student's line without a reply, so keep the form on screen.
  const form = response?.prompt.type === "leave_form" ? response.prompt.form : null;
  const draft = response?.prompt.type === "email_draft" ? response.prompt.draft : null;
  const lastInput = entries.map((e) => e.role).lastIndexOf("student");

  const alert = error && (
    <div role="alert" className="rounded-2xl border border-red-300 bg-red-50 p-3 text-sm text-red-900">
      {error.message}
      {failed && (
        <button className="btn-secondary ml-3" onClick={() => send(failed.turn, failed.label, true)}>
          Try again
        </button>
      )}
    </div>
  );

  if (entries.length === 0) {
    return (
      <div className="space-y-4">
        {alert}
        <Home session={session} busy={busy} onSend={message} />
      </div>
    );
  }

  const first = entries[0];
  return (
    <div className="grid flex-1 items-start gap-6 xl:grid-cols-[minmax(0,1fr)_21rem]">
      <div className="flex min-h-full min-w-0 flex-col gap-4">
        <header className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="eyebrow">Task</p>
            <h1 className="text-lg font-bold tracking-tight break-words sm:text-2xl">{first.role === "student" ? first.text : "Your task"}</h1>
          </div>
          <button className="btn-secondary shrink-0" disabled={busy} onClick={reset}>
            <Icon name="plus" className="size-4" />
            New task
          </button>
        </header>

        {/* Below wide desktop the agent panel folds into the page. */}
        <details className="card xl:hidden">
          <summary className="cursor-pointer text-sm font-bold">Agent progress · {agentState(response, busy)}</summary>
          <div className="mt-4">
            <AgentPanel response={response} busy={busy} />
          </div>
        </details>

        <div role="log" aria-live="polite" aria-label="Task results" className="space-y-4">
          {entries.map((entry, i) =>
            entry.role === "assistant" ? (
              <AnswerCard key={i} response={entry.response} />
            ) : i === 0 ? null : (
              <div key={i} ref={i === lastInput ? latest : undefined} className="flex scroll-mt-4 items-center gap-3 px-1">
                <span className="eyebrow shrink-0">Your input</span>
                <span className="rounded-full border border-line bg-white px-3 py-1 text-sm font-medium break-words">{entry.text}</span>
                <span aria-hidden="true" className="h-px flex-1 bg-line" />
              </div>
            ),
          )}
          {busy && (
            <div className="card flex items-center gap-3">
              <span className="orb size-8 motion-safe:animate-pulse">
                <Icon name="sparkle" className="size-4" />
              </span>
              <p className="text-sm text-muted">Working on it…</p>
            </div>
          )}
        </div>

        {prompt?.type === "clarification" && prompt.options.length > 0 && (
          <section className="card border-brand-200" aria-label="Suggested answers">
            <p className="eyebrow mb-3">Your input is needed</p>
            <div className="flex flex-wrap gap-2">
              {prompt.options.map((option) => (
                <button key={option} className="btn-secondary" onClick={() => message(option)}>
                  {option}
                </button>
              ))}
            </div>
          </section>
        )}
        {prompt?.type === "fix_feedback" && (
          <section className="card border-brand-200">
            <p className="eyebrow mb-1">Your input is needed</p>
            <p className="mb-3 font-bold">Did these steps fix the problem?</p>
            <div className="flex flex-wrap gap-2">
              <button className="btn-primary" onClick={() => send({ type: "fix_feedback", client_turn_id: turnId(), fixed: true }, "Yes, it is fixed")}>
                Yes, it is fixed
              </button>
              <button
                className="btn-secondary"
                onClick={() => send({ type: "fix_feedback", client_turn_id: turnId(), fixed: false }, "No, still not working")}
              >
                No, still not working
              </button>
            </div>
          </section>
        )}
        {prompt?.type === "offer_email" && (
          <button className="btn-secondary self-start" onClick={() => send({ type: "email_request", client_turn_id: turnId() }, "Email this to me")}>
            <Icon name="mail" className="size-4" />
            Email this to me
          </button>
        )}
        {draft && (
          <EmailComposer
            key={draft.subject + draft.body}
            draft={draft}
            busy={busy}
            onSend={(email) => {
              edited.current = null;
              send({ type: "send_email", client_turn_id: turnId(), email }, "Send email");
            }}
            onEdit={(email) => (edited.current = email)}
          />
        )}
        {form && (
          <LeaveForm
            form={form}
            errors={error?.fields ?? {}}
            busy={busy}
            onSubmit={(values) => send({ type: "leave_form", client_turn_id: turnId(), form: values }, "Submitted the application form")}
          />
        )}
        {alert}

        <div className="sticky bottom-[var(--tabbar)] z-10 mt-auto pt-2 pb-2">
          <Composer busy={busy} large={false} onSend={message} />
        </div>
      </div>

      <aside aria-label="Agent progress" className="card sticky top-6 hidden xl:block">
        <AgentPanel response={response} busy={busy} />
      </aside>
    </div>
  );
}
