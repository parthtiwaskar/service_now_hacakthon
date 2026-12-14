import { Link } from "react-router-dom";

import type { Result } from "../types";
import Icon from "./Icon";

export default function ResultCard({ result }: { result: Result }) {
  // A failed email is retried from its request page; otherwise an email is best read in Emails.
  const email = result.outcome === "email_dispatched" && result.delivery !== "failed";
  return (
    <section aria-label="Action result" className="card border-brand-200 bg-gradient-to-br from-white to-brand-50">
      <div className="flex items-start gap-3">
        <span className="grid size-10 shrink-0 place-items-center rounded-full bg-emerald-600 text-white">
          <Icon name="check" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-bold">{result.headline}</h2>
            <span className="badge-sim">Simulated</span>
          </div>
          {result.reference && (
            <p className="mt-1 text-sm">
              Reference <strong className="font-mono">{result.reference}</strong>
              {result.status_label && <> · Status: {result.status_label}</>}
            </p>
          )}
          {result.delivery_label && <p className="text-sm">{result.delivery_label}.</p>}
          <p className="mt-1 text-sm text-muted">{result.note}</p>
          {result.reference && (
            <Link to={email ? "/emails" : `/requests/${result.reference}`} className="btn-dark mt-3 w-full sm:w-auto">
              {result.delivery === "failed" ? "View request and retry email" : email ? "See it in Emails" : "Track this request"}
              <Icon name="arrow" className="size-4" />
            </Link>
          )}
        </div>
      </div>
    </section>
  );
}
