export type Student = {
  id: string;
  name: string;
  email: string;
  programme: string;
  semester: number;
  hostel: string;
  room: string;
};

export type Block =
  | { kind: "text" | "notice"; text: string; citations: string[] }
  | { kind: "steps"; items: { text: string; citations: string[] }[] }
  | { kind: "table"; columns: string[]; rows: string[][]; citations: string[] };

export type Citation = {
  id: string;
  doc_id: string;
  title: string;
  version: string;
  section: string;
  section_title: string;
  page: number;
  issuing_office: string;
};

export type EmailDraft = { to_name: string; to: string; subject: string; body: string };

export type SentEmail = EmailDraft & {
  reference: string;
  asked_for: boolean;
  delivery: string;
  delivery_label: string;
  workflow: string;
  run: string;
  created_at: string;
};

export type Prompt =
  | { type: "none" | "fix_feedback" | "offer_email" }
  | { type: "email_draft"; draft: EmailDraft }
  | { type: "clarification"; options: string[] }
  | {
      type: "leave_form";
      form: { courses: { code: string; name: string }[]; attachment: { id: string; label: string }; max_days: number };
    };

export type Result = {
  outcome: string;
  headline: string;
  note: string;
  reference: string | null;
  status_label: string | null;
  delivery: string | null;
  delivery_label: string | null;
};

export type Step = {
  key: string;
  label: string;
  status: "done" | "waiting" | "pending" | "optional" | "skipped" | "stopped" | "working";
  detail: string;
  agent: string;
};

export type TurnResponse = {
  reply: { blocks: Block[] };
  summary: { category: string; details: { label: string; value: string }[]; planned_action: string } | null;
  citations: Citation[];
  prompt: Prompt;
  result: Result | null;
  progress: Step[];
  agent: string;
};

export type DeliveryUpdate = { result: Result; step: Pick<Step, "status" | "detail"> };

export type RequestSummary = {
  reference: string;
  category: string;
  status: string;
  status_label: string;
  delivery: string;
  delivery_label: string;
  created_at: string;
  updated_at: string;
};

export type RequestDetail = RequestSummary & {
  details: { label: string; value: string }[];
  timeline: { status: string; label: string; at: string; simulated: boolean }[];
  can_simulate: boolean;
  next_status_label: string | null;
};

export type OutboxEmail = { reference: string; to: string; subject: string; body: string };

export type Policy = {
  title: string;
  version: string;
  issuing_office: string;
  effective_from: string;
  effective_to: string;
  current: boolean;
  sections: { section: string; title: string; page: number; text: string }[];
};

export type Overview = {
  today: string;
  exams: { date: string; time: string; course: string; room: string }[];
  source: { doc_id: string; version: string; section: string } | null;
};

export type LibraryDocument = {
  doc_id: string;
  version: string;
  title: string;
  category: string;
  category_label: string;
  issuing_office: string;
  sections: { section: string; title: string }[];
};
