import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api, ApiError, type Session } from "../api";
import AssistantMessage from "../components/AssistantMessage";
import LeaveForm from "../components/LeaveForm";
import { SCENARIOS } from "../scenarios";
import type { TurnResponse } from "../types";

type Entry = { role: "student"; text: string } | { role: "assistant"; response: TurnResponse };
type Stored = { conversationId: string; entries: Entry[] };
type Turn = { type: string; client_turn_id: string } & Record<string, unknown>;

const turnId = () => crypto.randomUUID();

export default function Chat({ session }: { session: Session }) {
  const key = `demo-chat-${session.student.id}`;
  const [chat, setChat] = useState<Stored>(() => JSON.parse(sessionStorage.getItem(key) ?? "null") ?? { conversationId: "", entries: [] });
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [failed, setFailed] = useState<{ turn: Turn; label: string } | null>(null);
  const inFlight = useRef(false);
  const chatRef = useRef(chat);
  const end = useRef<HTMLDivElement>(null);
  const [params, setParams] = useSearchParams();

  const store = useCallback(
    (next: Stored) => {
      chatRef.current = next;
      sessionStorage.setItem(key, JSON.stringify(next));
      setChat(next);
    },
    [key],
  );

  const send = useCallback(
    async (turn: Turn, label: string, isRetry = false, fresh = false) => {
      if (inFlight.current) return;
      inFlight.current = true;
      setBusy(true);
      setError(null);
      setFailed(null);
      try {
        let current = fresh ? { conversationId: "", entries: [] } : chatRef.current;
        if (!current.conversationId) {
          const created = await api<{ conversation_id: string }>("/api/conversations", {});
          current = { ...current, conversationId: created.conversation_id };
        }
        if (!isRetry) current = { ...current, entries: [...current.entries, { role: "student", text: label }] };
        store(current);
        const response = await api<TurnResponse>(`/api/conversations/${current.conversationId}/turns`, turn);
        store({ ...current, entries: [...current.entries, { role: "assistant", response }] });
      } catch (e) {
        const failure = e instanceof ApiError ? e : new ApiError(0, "Something went wrong.");
        if (failure.status === 404) store({ conversationId: "", entries: [] });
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

  const message = (value: string, fresh = false) => send({ type: "message", client_turn_id: turnId(), text: value }, value, false, fresh);

  useEffect(() => {
    const scenario = SCENARIOS.find((s) => s.id === params.get("scenario"));
    if (scenario) {
      setParams({}, { replace: true });
      void message(scenario.message, true);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [chat.entries.length, busy]);

  const last = chat.entries[chat.entries.length - 1];
  const prompt = !busy && last?.role === "assistant" ? last.response.prompt : null;
  // A rejected form adds the student's line without a reply, so keep the form on screen.
  const lastReply = [...chat.entries].reverse().find((e) => e.role === "assistant");
  const form = lastReply?.role === "assistant" && lastReply.response.prompt.type === "leave_form" ? lastReply.response.prompt.form : null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-bold">How can I help, {session.student.name.split(" ")[0]}?</h1>
        {chat.entries.length > 0 && (
          <button
            className="btn-secondary"
            disabled={busy}
            onClick={() => {
              store({ conversationId: "", entries: [] });
              setError(null);
              setFailed(null);
            }}
          >
            New conversation
          </button>
        )}
      </div>

      {chat.entries.length === 0 && (
        <div className="grid gap-3 sm:grid-cols-2">
          {SCENARIOS.map((s) => (
            <button key={s.id} className="card text-left hover:border-indigo-400" onClick={() => message(s.message, true)}>
              <span className="block font-semibold">{s.title}</span>
              <span className="text-sm text-slate-600">“{s.message}”</span>
            </button>
          ))}
        </div>
      )}

      <div role="log" aria-live="polite" aria-label="Conversation" className="space-y-3">
        {chat.entries.map((entry, i) =>
          entry.role === "student" ? (
            <p key={i} className="ml-auto w-fit max-w-[85%] rounded-2xl bg-indigo-700 px-4 py-2 text-white">
              <span className="sr-only">You: </span>
              {entry.text}
            </p>
          ) : (
            <AssistantMessage key={i} response={entry.response} />
          ),
        )}
        {busy && <p className="text-sm text-slate-600">Checking the guidance…</p>}
      </div>

      {prompt?.type === "clarification" && prompt.options.length > 0 && (
        <div className="flex flex-wrap gap-2" aria-label="Suggested answers">
          {prompt.options.map((option) => (
            <button key={option} className="btn-secondary" onClick={() => message(option)}>
              {option}
            </button>
          ))}
        </div>
      )}
      {prompt?.type === "fix_feedback" && (
        <div className="card flex flex-wrap items-center gap-2">
          <p className="mr-2 font-semibold">Did these steps fix the problem?</p>
          <button className="btn-primary" onClick={() => send({ type: "fix_feedback", client_turn_id: turnId(), fixed: true }, "Yes, it is fixed")}>
            Yes, it is fixed
          </button>
          <button className="btn-secondary" onClick={() => send({ type: "fix_feedback", client_turn_id: turnId(), fixed: false }, "No, still not working")}>
            No, still not working
          </button>
        </div>
      )}
      {prompt?.type === "offer_email" && (
        <button className="btn-secondary" onClick={() => send({ type: "email_request", client_turn_id: turnId() }, "Email this to me")}>
          Email this to me
        </button>
      )}
      {form && (
        <LeaveForm
          form={form}
          errors={error?.fields ?? {}}
          busy={busy}
          onSubmit={(values) => send({ type: "leave_form", client_turn_id: turnId(), form: values }, "Submitted the application form")}
        />
      )}

      {error && (
        <div role="alert" className="rounded-xl border border-red-300 bg-red-50 p-3 text-sm text-red-900">
          {error.message}
          {failed && (
            <button className="btn-secondary ml-3" onClick={() => send(failed.turn, failed.label, true)}>
              Try again
            </button>
          )}
        </div>
      )}

      <form
        className="sticky bottom-0 flex gap-2 bg-slate-50 py-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (!text.trim() || busy) return;
          void message(text.trim());
          setText("");
        }}
      >
        <label htmlFor="message" className="sr-only">
          Describe your issue
        </label>
        <input
          id="message"
          className="field"
          maxLength={1000}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Describe your issue (demo details only)"
          autoComplete="off"
        />
        <button className="btn-primary" disabled={busy || !text.trim()}>
          Send
        </button>
      </form>
      <div ref={end} />
    </div>
  );
}
