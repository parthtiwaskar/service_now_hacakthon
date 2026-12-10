import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { api, ApiError } from "../api";
import Icon from "../components/Icon";
import type { RequestSummary } from "../types";

export default function Requests() {
  const [rows, setRows] = useState<RequestSummary[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api<RequestSummary[]>("/api/requests").then(setRows).catch((e: ApiError) => setError(e.message));
  }, []);

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <p className="eyebrow">Tracker</p>
          <h1 className="text-2xl font-bold tracking-tight">What the agent submitted for you</h1>
        </div>
        <span className="badge-sim">All statuses are simulated</span>
      </header>
      {error && <p role="alert" className="text-red-700">{error}</p>}
      {!rows && !error && <p className="text-muted">Loading…</p>}
      {rows?.length === 0 && (
        <p className="card">
          No requests yet. <Link to="/workspace" className="font-semibold text-brand-600 underline">Start a task</Link>.
        </p>
      )}
      <ul className="space-y-3">
        {rows?.map((r) => (
          <li key={r.reference}>
            <Link
              to={`/requests/${r.reference}`}
              className="card grid items-center gap-2 hover:border-brand-400 sm:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_auto_auto] sm:gap-4"
            >
              <span>
                <span className="block font-mono font-semibold">{r.reference}</span>
                <span className="block text-sm text-muted">{r.category}</span>
              </span>
              <span className="text-xs text-muted">Updated {new Date(r.updated_at).toLocaleString()}</span>
              <span className="justify-self-start rounded-full bg-brand-100 px-3 py-1 text-sm font-semibold text-brand-700">{r.status_label}</span>
              <Icon name="arrow" className="hidden size-4 text-muted sm:block" />
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
