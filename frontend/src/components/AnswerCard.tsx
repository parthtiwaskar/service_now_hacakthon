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
            className="ml-1 inline-block min-w-6 rounded-full bg-brand-100 px-1.5 py-0.5 text-center text-xs font-bold text-brand-700 hover:bg-brand-200"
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
      <ol className="space-y-2">
        {block.items.map((item, i) => (
          <li key={i} className="flex gap-3 rounded-2xl bg-cream px-3 py-2">
            <span className="grid size-6 shrink-0 place-items-center rounded-full bg-white text-xs font-bold text-brand-600">{i + 1}</span>
            <span>
              {item.text}
              <Marks ids={item.citations} citations={citations} />
            </span>
          </li>
        ))}
      </ol>
    );
  }
  if (block.kind === "table") {
    return (
      <div>
        <p className="mb-2 text-xs text-muted">
          Copied from the source document
          <Marks ids={block.citations} citations={citations} />
        </p>
        {/* Narrow screens: one card per row, so nothing scrolls sideways. */}
        <ul className="space-y-2 sm:hidden">
          {block.rows.map((row) => (
            <li key={row.join()} className="rounded-2xl border border-line p-3 text-sm">
              <dl className="grid grid-cols-[minmax(5rem,max-content)_1fr] gap-x-3">
                {row.map((cell, i) => (
                  <div key={i} className="contents">
                    <dt className="text-muted">{block.columns[i]}</dt>
                    <dd className="break-words">{cell}</dd>
                  </div>
                ))}
              </dl>
            </li>
          ))}
        </ul>
        <div className="hidden overflow-hidden rounded-2xl border border-line sm:block">
          <table className="w-full border-collapse text-left text-sm">
            <thead>
              <tr className="bg-sand">
                {block.columns.map((c) => (
                  <th key={c} scope="col" className="px-3 py-2 font-semibold">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {block.rows.map((row) => (
                <tr key={row.join()} className="border-t border-line">
                  {row.map((cell, i) => (
                    <td key={i} className="px-3 py-2">
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  }
  return (
    <p className={block.kind === "notice" ? "rounded-2xl bg-sand px-4 py-3 font-medium" : undefined}>
      {block.text}
      <Marks ids={block.citations} citations={citations} />
    </p>
  );
}

/** One piece of work the agent returned: what it found, with sources, and any action receipt. */
export default function AnswerCard({ response }: { response: TurnResponse }) {
  const { reply, citations, result } = response;
  return (
    <div className="space-y-3">
      {reply.blocks.length > 0 && (
        <article className="card space-y-3 text-[15px] leading-relaxed">
          {citations.length > 0 && <p className="eyebrow">What the {response.agent ?? "agent"} found</p>}
          {reply.blocks.map((block, i) => (
            <BlockView key={i} block={block} citations={citations} />
          ))}
          {citations.length > 0 && (
            <div className="border-t border-line pt-3">
              <p className="mb-2 text-xs font-semibold text-muted">Sources (fictional policies)</p>
              <ol className="flex flex-wrap gap-2">
                {citations.map((c, i) => (
                  <li key={c.id} className="max-w-full">
                    <Link
                      to={sourceUrl(c)}
                      title={`${c.title} v${c.version}, page ${c.page}, ${c.issuing_office}`}
                      className="block rounded-xl border border-line bg-white px-3 py-1.5 text-xs break-words hover:border-brand-400"
                    >
                      <strong className="text-brand-600">{i + 1}</strong> {c.title} · §{c.section} {c.section_title}
                    </Link>
                  </li>
                ))}
              </ol>
            </div>
          )}
        </article>
      )}
      {result && <ResultCard result={result} />}
    </div>
  );
}
