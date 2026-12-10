import type { Step, TurnResponse } from "../types";
import Icon, { type IconName } from "./Icon";

const MARK: Record<Step["status"], { icon: IconName | null; style: string; word: string }> = {
  done: { icon: "check", style: "bg-emerald-600 text-white", word: "Done" },
  waiting: { icon: "clock", style: "bg-brand-500 text-white", word: "Waiting for you" },
  working: { icon: "mail", style: "bg-brand-500 text-white motion-safe:animate-pulse", word: "In progress" },
  optional: { icon: "mail", style: "border border-brand-400 bg-brand-50 text-brand-700", word: "Optional" },
  pending: { icon: null, style: "border border-dashed border-brand-200 bg-white", word: "Not yet" },
  skipped: { icon: null, style: "border border-line bg-sand", word: "Not needed" },
  stopped: { icon: "stop", style: "bg-ink text-white", word: "Stopped" },
};

export function agentState(response: TurnResponse | null, busy: boolean) {
  if (busy) return "Working on it";
  const statuses = response?.progress?.map((s) => s.status) ?? [];
  if (statuses.includes("waiting")) return "Waiting for you";
  if (statuses.includes("stopped")) return "Stopped safely";
  if (statuses.includes("working")) return "Sending email";
  return response ? "Finished" : "Ready";
}

/** What the agent understood and what it has really done so far. */
export default function AgentPanel({ response, busy }: { response: TurnResponse | null; busy: boolean }) {
  const summary = response?.summary;
  return (
    <div className="space-y-5">
      <div className="flex items-center gap-3">
        <span className={`orb size-10 ${busy ? "motion-safe:animate-pulse" : ""}`}>
          <Icon name="sparkle" />
        </span>
        <div>
          <p className="eyebrow">{response?.agent ?? "Coordinator"}</p>
          <p className="font-bold" aria-live="polite">
            {agentState(response, busy)}
          </p>
        </div>
      </div>

      <ol className="space-y-0">
        {(response?.progress ?? []).map((step, i, all) => {
          const mark = MARK[step.status];
          return (
            <li key={step.key} className="relative flex gap-3 pb-4 last:pb-0">
              {i < all.length - 1 && <span aria-hidden="true" className="absolute top-6 bottom-0 left-3 w-px bg-line" />}
              <span className={`z-10 grid size-6 shrink-0 place-items-center rounded-full ${mark.style}`}>
                {mark.icon && <Icon name={mark.icon} className="size-3.5" />}
              </span>
              <div className="min-w-0">
                {/* name the agent where the work changes hands */}
                {step.agent !== all[i - 1]?.agent && <p className="text-[11px] font-bold tracking-wide text-brand-600 uppercase">{step.agent}</p>}
                <p className={`text-sm font-semibold ${step.status === "pending" || step.status === "skipped" ? "text-muted" : ""}`}>
                  {step.label}
                  <span className="sr-only">: {mark.word}</span>
                </p>
                {step.detail && <p className="text-xs break-words text-muted">{step.detail}</p>}
              </div>
            </li>
          );
        })}
      </ol>

      {summary && (
        <section aria-label="What I understood" className="rounded-2xl bg-sand p-3 text-sm">
          <h2 className="eyebrow">What I understood: {summary.category}</h2>
          {summary.details.length > 0 && (
            <dl className="mt-2 grid grid-cols-[max-content_1fr] gap-x-3 gap-y-0.5">
              {summary.details.map((d) => (
                <div key={d.label} className="contents">
                  <dt className="text-muted">{d.label}</dt>
                  <dd className="break-words">{d.value}</dd>
                </div>
              ))}
            </dl>
          )}
          <p className="mt-2">
            <span className="text-muted">Planned action: </span>
            {summary.planned_action}
          </p>
        </section>
      )}
    </div>
  );
}
