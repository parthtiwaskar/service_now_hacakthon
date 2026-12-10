import { Link } from "react-router-dom";

import type { Result } from "../types";

export default function ResultCard({ result }: { result: Result }) {
  return (
    <section aria-label="Action result" className="rounded-2xl border-2 border-emerald-300 bg-emerald-50 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-bold text-emerald-950">{result.headline}</h2>
        <span className="badge-sim">Simulated</span>
      </div>
      {result.reference && (
        <p className="mt-1 text-sm">
          Reference <strong className="font-mono">{result.reference}</strong>
          {result.status_label && <> · Status: {result.status_label}</>}
        </p>
      )}
      {result.delivery_label && <p className="text-sm">{result.delivery_label}.</p>}
      <p className="mt-1 text-sm text-slate-700">{result.note}</p>
      {result.reference && (
        <Link to={`/requests/${result.reference}`} className="btn-secondary mt-3">
          {result.delivery === "failed" ? "View request and retry email" : "Track this request"}
        </Link>
      )}
    </section>
  );
}
