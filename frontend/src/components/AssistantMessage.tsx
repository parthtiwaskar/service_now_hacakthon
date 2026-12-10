import { Link } from "react-router-dom";

import type { Block, Citation, TurnResponse } from "../types";
import ResultCard from "./ResultCard";

const sourceUrl = (c: Citation) => `/policies/${c.doc_id}/${c.version}#section-${c.section}`;

function Marks({ ids, citations }: { ids: string[]; citations: Citation[] }) {
  return (
    <>
      {ids.map((id) => {
        const index = citations.findIndex((c) => c.id === id);
        if (index < 0) return null;
        const c = citations[index];
        return (
          <Link
            key={id}
            to={sourceUrl(c)}
            aria-label={`Source ${index + 1}: ${c.title}, section ${c.section}`}
            className="ml-1 rounded bg-indigo-100 px-1.5 text-xs font-bold text-indigo-900 hover:bg-indigo-200"
          >
            {index + 1}
          </Link>
        );
      })}
    </>
  );
}

function BlockView({ block, citations }: { block: Block; citations: Citation[] }) {
  if (block.kind === "steps") {
    return (
      <ol className="list-decimal space-y-1 pl-5">
        {block.items.map((item, i) => (
          <li key={i}>
            {item.text}
            <Marks ids={item.citations} citations={citations} />
          </li>
        ))}
      </ol>
    );
  }
  if (block.kind === "table") {
    return (
      <div className="overflow-x-auto">
        <table className="w-full min-w-md border-collapse text-left text-sm">
          <caption className="mb-1 text-left text-xs text-slate-600">
            Copied from the source document
            <Marks ids={block.citations} citations={citations} />
          </caption>
          <thead>
            <tr className="bg-slate-100">
              {block.columns.map((c) => (
                <th key={c} scope="col" className="border border-slate-200 px-2 py-1">
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {block.rows.map((row) => (
              <tr key={row.join()}>
                {row.map((cell, i) => (
                  <td key={i} className="border border-slate-200 px-2 py-1">
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }
  return (
    <p className={block.kind === "notice" ? "rounded-lg bg-slate-100 px-3 py-2 font-medium" : undefined}>
      {block.text}
      <Marks ids={block.citations} citations={citations} />
    </p>
  );
}

export default function AssistantMessage({ response }: { response: TurnResponse }) {
  const { reply, summary, citations, result } = response;
  return (
    <div className="space-y-3">
      {reply.blocks.length > 0 && (
        <div className="card space-y-2 text-[15px] leading-relaxed">
          {reply.blocks.map((block, i) => (
            <BlockView key={i} block={block} citations={citations} />
          ))}
          {citations.length > 0 && (
            <div className="border-t border-slate-200 pt-2 text-xs text-slate-600">
              <p className="font-semibold">Sources (fictional policies)</p>
              <ol className="list-decimal pl-5">
                {citations.map((c) => (
                  <li key={c.id}>
                    <Link to={sourceUrl(c)} className="text-indigo-800 underline">
                      {c.title} v{c.version}, section {c.section}: {c.section_title}
                    </Link>{" "}
                    (page {c.page}, {c.issuing_office})
                  </li>
                ))}
              </ol>
            </div>
          )}
        </div>
      )}
      {summary && (
        <section aria-label="What I understood" className="rounded-xl border border-indigo-200 bg-indigo-50 p-3 text-sm">
          <h2 className="font-semibold text-indigo-950">What I understood: {summary.category}</h2>
          {summary.details.length > 0 && (
            <dl className="mt-1 grid grid-cols-[max-content_1fr] gap-x-3">
              {summary.details.map((d) => (
                <div key={d.label} className="contents">
                  <dt className="text-slate-600">{d.label}</dt>
                  <dd>{d.value}</dd>
                </div>
              ))}
            </dl>
          )}
          <p className="mt-1">
            <span className="text-slate-600">Planned action: </span>
            {summary.planned_action}
          </p>
        </section>
      )}
      {result && <ResultCard result={result} />}
    </div>
  );
}
