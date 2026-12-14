import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { api, ApiError } from "../api";
import Icon from "../components/Icon";
import type { SentEmail } from "../types";

const STATE: Record<string, { word: string; style: string }> = {
  sent: { word: "Sent", style: "bg-emerald-600 text-white" },
  sending: { word: "Sending…", style: "bg-brand-500 text-white motion-safe:animate-pulse" },
  captured: { word: "Saved, not sent", style: "bg-butter text-[#6f5300]" },
  failed: { word: "Not sent", style: "bg-ink text-white" },
  pending: { word: "Not sent yet", style: "bg-sand text-ink" },
};

/** The stops an email passes, so the automation behind it can be seen. */
function Route({ email }: { email: SentEmail }) {
  const carrier = email.workflow ? `n8n workflow ${email.workflow}${email.run ? ` · run\u00a0${email.run}` : ""}` : "Demo outbox";
  const arrived = email.delivery === "sent";
  const stops = [
    { text: "Written by the agent", done: true },
    { text: "Checked", done: true },
    { text: carrier, done: arrived || email.delivery === "captured" },
    ...(email.workflow ? [{ text: "Test inbox", done: arrived }] : []),
  ];
  return (
    <ol aria-label="How it travelled" className="flex flex-wrap items-center gap-x-1.5 gap-y-2 text-xs font-semibold">
      {stops.map((stop, i) => (
        <li key={stop.text} className="flex items-center gap-1.5">
          {i > 0 && <Icon name="arrow" className="size-3.5 text-muted" />}
          <span
            className={`flex items-center gap-1 rounded-full border px-2.5 py-1 break-words ${stop.done ? "border-emerald-600/40 bg-emerald-50 text-emerald-900" : "border-dashed border-brand-200 bg-white text-muted"}`}
          >
            {stop.done && <Icon name="check" className="size-3" />}
            {stop.text}
          </span>
        </li>
      ))}
    </ol>
  );
}

export default function Emails() {
  const [rows, setRows] = useState<SentEmail[] | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    api<SentEmail[]>("/api/emails")
      .then((next) => {
        setRows(next);
        setError("");
      })
      .catch((e: ApiError) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  // Follow anything still on its way.
  useEffect(() => {
    if (!rows?.some((r) => r.delivery === "sending")) return;
    const timer = setTimeout(load, 2000);
    return () => clearTimeout(timer);
  }, [rows, load]);

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <p className="eyebrow">Emails</p>
          <h1 className="text-2xl font-bold tracking-tight">What the agent wrote and sent</h1>
        </div>
        <span className="badge-sim">Demo inboxes only</span>
      </header>
      {error && <p role="alert" className="text-red-700">{error}</p>}
      {!rows && !error && <p className="text-muted">Loading…</p>}
      {rows?.length === 0 && (
        <p className="card">
          No emails yet. On the <Link to="/workspace" className="font-semibold text-brand-600 underline">Workspace</Link>, ask: “Write an
          email to the hostel office about the leaking tap in my room”.
        </p>
      )}
      <ul className="space-y-3">
        {rows?.map((m, i) => {
          const state = STATE[m.delivery] ?? STATE.pending;
          return (
            <li key={`${m.reference}-${i}`} className="card space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <h2 className="font-bold break-words">{m.subject}</h2>
                  <p className="text-sm break-words">
                    To <strong>{m.to_name}</strong> &lt;{m.to}&gt;
                  </p>
                  <p className="text-xs text-muted">
                    <Link to={`/requests/${m.reference}`} className="font-mono underline">{m.reference}</Link>
                    {" · "}
                    {new Date(m.created_at).toLocaleString()}
                    {m.asked_for ? " · you asked for this" : " · sent automatically"}
                  </p>
                </div>
                <span className={`rounded-full px-3 py-1 text-xs font-bold ${state.style}`}>{state.word}</span>
              </div>
              <Route email={m} />
              <details open={i === 0}>
                <summary className="cursor-pointer text-sm font-semibold text-brand-600">Read the email</summary>
                <pre className="mt-2 rounded-2xl bg-cream px-4 py-3 font-sans text-sm leading-relaxed break-words whitespace-pre-wrap">{m.body}</pre>
              </details>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
