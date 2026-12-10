import { useEffect, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";

import { api, ApiError } from "../api";
import type { Policy as PolicyDoc } from "../types";

function Body({ text }: { text: string }) {
  // Policy files use only paragraphs, numbered lists and simple tables.
  const groups = text.split(/\n\s*\n/);
  return (
    <>
      {groups.map((group, i) => {
        const lines = group.split("\n").filter(Boolean);
        if (lines[0]?.startsWith("|")) {
          const rows = lines.filter((l) => !/^\|[-| :]+\|$/.test(l)).map((l) => l.split("|").slice(1, -1));
          return (
            <div key={i} className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <tbody>
                  {rows.map((row, r) => (
                    <tr key={r} className={r === 0 ? "bg-sand font-semibold" : ""}>
                      {row.map((cell, c) => (
                        <td key={c} className="border border-line px-2 py-1">
                          {cell.trim()}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        }
        if (/^\d+\.\s/.test(lines[0] ?? "")) {
          return (
            <ol key={i} className="list-decimal pl-5">
              {lines.map((l) => (
                <li key={l}>{l.replace(/^\d+\.\s+/, "")}</li>
              ))}
            </ol>
          );
        }
        return <p key={i}>{lines.join(" ")}</p>;
      })}
    </>
  );
}

export default function Policy() {
  const { docId = "", version = "" } = useParams();
  const { hash } = useLocation();
  const navigate = useNavigate();
  const [doc, setDoc] = useState<PolicyDoc | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<PolicyDoc>(`/api/policies/${encodeURIComponent(docId)}/${encodeURIComponent(version)}`)
      .then(setDoc)
      .catch((e: ApiError) => setError(e.message));
  }, [docId, version]);

  useEffect(() => {
    if (doc && hash) document.getElementById(hash.slice(1))?.scrollIntoView({ block: "center" });
  }, [doc, hash]);

  return (
    <div className="mx-auto w-full max-w-3xl space-y-4">
      <button className="text-sm text-brand-600 underline" onClick={() => navigate(-1)}>
        ← Back
      </button>
      {error && <p role="alert" className="text-red-700">{error}</p>}
      {doc && (
        <article className="space-y-3">
          <header>
            <h1 className="text-xl font-bold">{doc.title}</h1>
            <p className="text-sm text-muted">
              Version {doc.version} · {doc.issuing_office} · Effective {doc.effective_from} to {doc.effective_to}
            </p>
            <p className="mt-1 flex flex-wrap gap-2">
              <span className="badge-sim">Fictional policy</span>
              {!doc.current && <span className="badge-sim">Not the current version</span>}
            </p>
          </header>
          {doc.sections.map((s) => (
            <section
              key={s.section}
              id={`section-${s.section}`}
              className={`card space-y-2 ${hash === `#section-${s.section}` ? "border-brand-500 ring-2 ring-brand-200" : ""}`}
            >
              <h2 className="font-semibold">
                {s.section}. {s.title} <span className="text-xs font-normal text-muted">page {s.page}</span>
              </h2>
              <Body text={s.text} />
            </section>
          ))}
        </article>
      )}
    </div>
  );
}
