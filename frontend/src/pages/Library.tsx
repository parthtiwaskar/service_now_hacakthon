import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { api, ApiError } from "../api";
import type { LibraryDocument } from "../types";

export default function Library() {
  const [documents, setDocuments] = useState<LibraryDocument[] | null>(null);
  const [query, setQuery] = useState("");
  const [error, setError] = useState("");
  const [params, setParams] = useSearchParams();
  const topic = params.get("topic") ?? "";

  useEffect(() => {
    api<LibraryDocument[]>("/api/policies").then(setDocuments).catch((e: ApiError) => setError(e.message));
  }, []);

  const topics = [...new Map((documents ?? []).map((d) => [d.category, d.category_label])).entries()];
  const needle = query.trim().toLowerCase();
  const shown = (documents ?? []).filter(
    (d) => (!topic || d.category === topic) && (!needle || [d.title, ...d.sections.map((s) => s.title)].join(" ").toLowerCase().includes(needle)),
  );
  const chip = (active: boolean) => `btn ${active ? "bg-ink text-white" : "border border-line bg-white text-ink hover:bg-brand-50"}`;

  return (
    <div className="space-y-5">
      <header>
        <p className="eyebrow">Library</p>
        <h1 className="text-2xl font-bold tracking-tight">What the agent reads</h1>
        <p className="text-sm text-muted">Fictional institute documents. Answers come only from these.</p>
      </header>
      <input
        type="search"
        className="field max-w-md"
        placeholder="Search documents and sections"
        aria-label="Search documents and sections"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      <div className="flex flex-wrap gap-2" role="group" aria-label="Topic">
        <button className={chip(!topic)} aria-pressed={!topic} onClick={() => setParams({}, { replace: true })}>
          All
        </button>
        {topics.map(([id, label]) => (
          <button key={id} className={chip(topic === id)} aria-pressed={topic === id} onClick={() => setParams({ topic: id }, { replace: true })}>
            {label}
          </button>
        ))}
      </div>
      {error && <p role="alert" className="text-red-700">{error}</p>}
      {!documents && !error && <p className="text-muted">Loading…</p>}
      {documents && shown.length === 0 && <p className="card">No document matches that search.</p>}
      <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {shown.map((d) => (
          <li key={d.doc_id} className="card flex flex-col gap-2">
            <p className="eyebrow">{d.category_label}</p>
            <h2 className="font-bold">
              <Link to={`/policies/${d.doc_id}/${d.version}`} className="hover:text-brand-600">
                {d.title}
              </Link>
            </h2>
            <p className="text-xs text-muted">
              {d.issuing_office} · {d.sections.length} sections
            </p>
            <ul className="mt-1 flex flex-wrap gap-1.5">
              {d.sections
                .filter((s) => !needle || s.title.toLowerCase().includes(needle))
                .slice(0, 4)
                .map((s) => (
                  <li key={s.section}>
                    <Link to={`/policies/${d.doc_id}/${d.version}#section-${s.section}`} className="block rounded-full bg-sand px-3 py-1 text-xs hover:bg-brand-100">
                      {s.title}
                    </Link>
                  </li>
                ))}
            </ul>
          </li>
        ))}
      </ul>
    </div>
  );
}
