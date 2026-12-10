import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { api, ApiError } from "../api";
import type { OutboxEmail, RequestDetail as Detail } from "../types";

export default function RequestDetail() {
  const { reference = "" } = useParams();
  const [detail, setDetail] = useState<Detail | null>(null);
  const [emails, setEmails] = useState<OutboxEmail[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // The outbox only exists in mock mode, so a failure there is not an error.
  const loadEmails = useCallback(() => {
    api<OutboxEmail[]>(`/api/demo/outbox?reference=${encodeURIComponent(reference)}`).then(setEmails).catch(() => setEmails([]));
  }, [reference]);

  useEffect(() => {
    api<Detail>(`/api/requests/${encodeURIComponent(reference)}`).then(setDetail).catch((e: ApiError) => setError(e.message));
    loadEmails();
  }, [reference, loadEmails]);

  // Keep checking while an email is still going out.
  useEffect(() => {
    if (detail?.delivery !== "sending") return;
    const timer = setTimeout(() => {
      api<Detail>(`/api/requests/${encodeURIComponent(reference)}`).then(setDetail).catch(() => setDetail({ ...detail }));
    }, 2000);
    return () => clearTimeout(timer);
  }, [detail, reference]);

  const act = async (action: "simulate-update" | "retry-email") => {
    setBusy(true);
    setError("");
    try {
      setDetail(await api<Detail>(`/api/requests/${encodeURIComponent(reference)}/${action}`, undefined, "POST"));
      loadEmails();
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <Link to="/requests" className="py-2 text-sm text-brand-600 underline">
        ← All requests
      </Link>
      {error && <p role="alert" className="text-red-700">{error}</p>}
      {!detail && !error && <p>Loading…</p>}
      {detail && (
        <div className="grid items-start gap-4 lg:grid-cols-2">
          <div className="space-y-4">
          <section className="card space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h1 className="font-mono text-xl font-bold">{detail.reference}</h1>
              <span className="badge-sim">Simulated</span>
            </div>
            <p>
              {detail.category} · Status: <strong>{detail.status_label}</strong>
            </p>
            <p className="text-sm">{detail.delivery_label}.</p>
            {(detail.delivery === "failed" || detail.delivery === "pending") && (
              <button className="btn-secondary" disabled={busy} onClick={() => act("retry-email")}>
                Retry email
              </button>
            )}
            <dl className="grid grid-cols-[max-content_1fr] gap-x-3 text-sm">
              {detail.details.map((d) => (
                <div key={d.label} className="contents">
                  <dt className="text-muted">{d.label}</dt>
                  <dd>{d.value}</dd>
                </div>
              ))}
            </dl>
          </section>

          <section className="card">
            <h2 className="mb-3 font-bold">Timeline</h2>
            <ol className="space-y-3 border-l-2 border-brand-200 pl-4">
              {detail.timeline.map((e) => (
                <li key={e.status}>
                  <span className="font-semibold">{e.label}</span>
                  <span className="block text-xs text-muted">
                    {new Date(e.at).toLocaleString()}
                    {e.simulated && " · added by the demo simulator"}
                  </span>
                </li>
              ))}
            </ol>
            {detail.can_simulate && (
              <button className="btn-secondary mt-4 w-full sm:w-auto" disabled={busy} onClick={() => act("simulate-update")}>
                Simulate next update (demo): {detail.next_status_label}
              </button>
            )}
            {detail.status === "pending_review" && (
              <p className="mt-3 text-sm text-muted">
                This demo stops at “Pending review”. Only the Academic Office could decide an application.
              </p>
            )}
          </section>

          </div>

          {emails.length > 0 && (
            <section className="card space-y-2">
              <h2 className="font-bold">Demo outbox</h2>
              <p className="text-sm text-muted">These emails were captured for the demo and were not sent.</p>
              {emails.map((m, i) => (
                <details key={i} className="rounded-lg border border-line p-2">
                  <summary className="cursor-pointer text-sm font-semibold break-words">
                    {m.subject} <span className="font-normal text-muted">to {m.to}</span>
                  </summary>
                  <pre className="mt-2 font-sans text-sm whitespace-pre-wrap break-words">{m.body}</pre>
                </details>
              ))}
            </section>
          )}
        </div>
      )}
    </div>
  );
}
