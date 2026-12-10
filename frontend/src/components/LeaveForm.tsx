import { useState } from "react";

import type { Prompt } from "../types";

export type LeaveValues = {
  leave_from: string;
  leave_to: string;
  courses: string[];
  demo_declaration: boolean;
  attachment_id: string;
};

type Props = {
  form: Extract<Prompt, { type: "leave_form" }>["form"];
  errors: Record<string, string>;
  busy: boolean;
  onSubmit: (values: LeaveValues) => void;
};

const isoDay = (offset: number) => {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

export default function LeaveForm({ form, errors, busy, onSubmit }: Props) {
  const [values, setValues] = useState<LeaveValues>({
    leave_from: "",
    leave_to: "",
    courses: [],
    demo_declaration: false,
    attachment_id: "",
  });
  const set = (patch: Partial<LeaveValues>) => setValues((v) => ({ ...v, ...patch }));
  const error = (name: string) => errors[name] && <p className="text-sm text-red-700">{errors[name]}</p>;
  const ready = values.leave_from && values.leave_to && values.courses.length > 0 && values.attachment_id && values.demo_declaration;

  return (
    <form
      className="card space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit(values);
      }}
    >
      <p className="eyebrow">Your input is needed</p>
      <h2 className="text-lg font-bold">Medical leave application (demo)</h2>
      <p className="rounded-2xl bg-butter px-3 py-2 text-sm text-[#6f5300]">
        Do not enter real health information. This form never asks for a diagnosis or reason.
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-sm font-medium">
          First day of leave
          <input type="date" required className="field" value={values.leave_from} onChange={(e) => set({ leave_from: e.target.value })} />
          {error("leave_from")}
        </label>
        <label className="text-sm font-medium">
          Last day of leave
          <input type="date" required className="field" value={values.leave_to} onChange={(e) => set({ leave_to: e.target.value })} />
          {error("leave_to")}
        </label>
      </div>
      <button type="button" className="min-h-11 text-left text-sm text-brand-600 underline" onClick={() => set({ leave_from: isoDay(-4), leave_to: isoDay(-2) })}>
        Use sample dates (up to {form.max_days} days allowed)
      </button>
      <fieldset>
        <legend className="text-sm font-medium">Courses affected</legend>
        {form.courses.map((c) => (
          <label key={c.code} className="flex min-h-11 items-center gap-3 text-sm">
            <input
              className="size-5 shrink-0 accent-brand-600"
              type="checkbox"
              checked={values.courses.includes(c.code)}
              onChange={(e) =>
                set({ courses: e.target.checked ? [...values.courses, c.code] : values.courses.filter((x) => x !== c.code) })
              }
            />
            {c.code} {c.name}
          </label>
        ))}
        {error("courses")}
      </fieldset>
      <div>
        <p className="text-sm font-medium">Attachment</p>
        {values.attachment_id ? (
          <p className="text-sm">
            {form.attachment.label}{" "}
            <button type="button" className="text-brand-600 underline" onClick={() => set({ attachment_id: "" })}>
              Remove
            </button>
          </p>
        ) : (
          <button type="button" className="btn-secondary" onClick={() => set({ attachment_id: form.attachment.id })}>
            Attach demo certificate
          </button>
        )}
        {error("attachment_id")}
      </div>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-0.5 size-5 shrink-0 accent-brand-600" checked={values.demo_declaration} onChange={(e) => set({ demo_declaration: e.target.checked })} />
        I confirm this application uses demo data only.
      </label>
      {error("demo_declaration")}
      <button type="submit" className="btn-primary w-full sm:w-auto" disabled={busy || !ready}>
        Submit demo application
      </button>
      {!ready && <p className="text-xs text-muted">Fill in the dates, courses, attachment and confirmation to submit.</p>}
    </form>
  );
}
