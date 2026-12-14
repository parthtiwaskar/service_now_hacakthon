import { useEffect, useRef, useState } from "react";

import type { EmailDraft } from "../types";
import Icon from "./Icon";

const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** The email the agent wrote: typed out on screen, then the student's to change and send. */
export default function EmailComposer({
  draft,
  busy,
  onSend,
  onEdit,
}: {
  draft: EmailDraft;
  busy: boolean;
  onSend: (email: { subject: string; body: string }) => void;
  onEdit: (email: { subject: string; body: string }) => void;
}) {
  const [shown, setShown] = useState(() => (reducedMotion() ? draft.body.length : 0));
  const [subject, setSubject] = useState(draft.subject);
  const [body, setBody] = useState(draft.body);
  const typing = shown < draft.body.length;
  const card = useRef<HTMLElement>(null);

  // Start at the top of the email, so the writing is seen and Send is not under the follow-up box.
  useEffect(() => {
    // braces matter: newer Chrome returns a promise here, which React would try to run as a clean-up
    card.current?.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "start" });
  }, []);

  useEffect(() => {
    if (!typing) return;
    const timer = setTimeout(() => setShown((n) => n + 3), 16);
    return () => clearTimeout(timer);
  }, [shown, typing]);

  return (
    <section ref={card} aria-label="Email draft" className="card scroll-mt-4 overflow-hidden !border-brand-200 !p-0">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-brand-50 px-4 py-3">
        <h2 className="flex items-center gap-2 font-bold">
          <Icon name="mail" />
          New email
        </h2>
        <p className="text-xs font-semibold text-muted" role="status">
          {typing ? "The agent is writing…" : "Ready for you to check"}
        </p>
      </header>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onSend({ subject: subject.trim(), body: body.trim() });
        }}
      >
        <p className="flex gap-3 border-b border-line px-4 py-2 text-sm">
          <span className="w-16 shrink-0 text-muted">To</span>
          <span className="min-w-0 break-words">
            <strong>{draft.to_name}</strong> &lt;{draft.to}&gt;
          </span>
        </p>
        <label className="flex items-center gap-3 border-b border-line px-4 py-1 text-sm">
          <span className="w-16 shrink-0 text-muted">Subject</span>
          <input
            className="w-full min-w-0 rounded-lg bg-transparent py-2 text-base font-semibold sm:text-sm"
            value={subject}
            maxLength={150}
            onChange={(e) => {
              setSubject(e.target.value);
              onEdit({ subject: e.target.value, body });
            }}
          />
        </label>
        <textarea
          aria-label="Message"
          rows={11}
          maxLength={2000}
          readOnly={typing}
          onFocus={() => setShown(draft.body.length)} // a click shows the rest at once
          value={typing ? draft.body.slice(0, shown) : body}
          onChange={(e) => {
            setBody(e.target.value);
            onEdit({ subject, body: e.target.value });
          }}
          className="block w-full resize-y bg-transparent px-4 py-3 text-base leading-relaxed sm:text-sm"
        />
        <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-3">
          <p className="text-xs text-muted">Change anything you like. It goes to a demo inbox only.</p>
          <button className="btn-primary ml-auto" disabled={busy || typing || subject.trim().length < 3 || body.trim().length < 10}>
            Send email
            <Icon name="arrow" className="size-4" />
          </button>
        </footer>
      </form>
    </section>
  );
}
