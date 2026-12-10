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

export type Prompt =
  | { type: "none" | "fix_feedback" | "offer_email" }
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

export type TurnResponse = {
  reply: { blocks: Block[] };
  summary: { category: string; details: { label: string; value: string }[]; planned_action: string } | null;
  citations: Citation[];
  prompt: Prompt;
  result: Result | null;
};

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
