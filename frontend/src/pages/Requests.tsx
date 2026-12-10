import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { api, ApiError } from "../api";
import type { RequestSummary } from "../types";

export default function Requests() {
  const [rows, setRows] = useState<RequestSummary[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api<RequestSummary[]>("/api/requests").then(setRows).catch((e: ApiError) => setError(e.message));
  }, []);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-bold">My requests</h1>
        <span className="badge-sim">All statuses are simulated</span>
      </div>
      {error && <p role="alert" className="text-red-700">{error}</p>}
      {!rows && !error && <p>Loading…</p>}
      {rows?.length === 0 && (
        <p className="card">
          No requests yet. <Link to="/chat" className="text-indigo-800 underline">Ask the assistant</Link>.
        </p>
      )}
      <ul className="space-y-2">
        {rows?.map((r) => (
          <li key={r.reference}>
            <Link to={`/requests/${r.reference}`} className="card flex flex-wrap items-center justify-between gap-2 hover:border-indigo-400">
              <span>
                <span className="font-mono font-semibold">{r.reference}</span>
                <span className="block text-sm text-slate-600">
                  {r.category} · {new Date(r.created_at).toLocaleString()}
                </span>
              </span>
              <span className="rounded-full bg-indigo-100 px-3 py-1 text-sm font-semibold text-indigo-900">{r.status_label}</span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
