-- Student support demo schema. All rows are synthetic.
-- Written to run unchanged on Postgres (Supabase) and, minus the RLS lines, on SQLite.

CREATE TABLE IF NOT EXISTS students (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  email TEXT NOT NULL,
  programme TEXT NOT NULL,
  semester INTEGER NOT NULL,
  hostel TEXT NOT NULL,
  room TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS departments (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  category TEXT NOT NULL,
  inbox_key TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conversations (
  id TEXT PRIMARY KEY,
  student_id TEXT NOT NULL,
  category TEXT,
  phase TEXT NOT NULL,
  state_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS turns (
  conversation_id TEXT NOT NULL,
  client_turn_id TEXT NOT NULL,
  response_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (conversation_id, client_turn_id)
);

CREATE TABLE IF NOT EXISTS counters (
  name TEXT PRIMARY KEY,
  value INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS requests (
  id TEXT PRIMARY KEY,
  reference TEXT NOT NULL UNIQUE,
  student_id TEXT NOT NULL,
  conversation_id TEXT,
  kind TEXT NOT NULL CHECK (kind IN ('ticket','application','information')),
  category TEXT NOT NULL,
  department_id TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('submitted','acknowledged','in_progress','completed_simulated',
                                         'leave_submitted','pending_review','prepared','information_sent')),
  details TEXT NOT NULL,
  idempotency_key TEXT NOT NULL UNIQUE,
  simulated INTEGER NOT NULL DEFAULT 1 CHECK (simulated = 1),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS request_events (
  id TEXT PRIMARY KEY,
  request_id TEXT NOT NULL REFERENCES requests(id),
  seq INTEGER NOT NULL,
  status TEXT NOT NULL,
  actor TEXT NOT NULL CHECK (actor IN ('student','system','simulator')),
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS outbound_messages (
  id TEXT PRIMARY KEY,
  request_id TEXT REFERENCES requests(id),
  recipient_role TEXT NOT NULL,
  template TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  delivery_status TEXT NOT NULL CHECK (delivery_status IN ('pending','sending','sent','captured','failed')),
  idempotency_key TEXT NOT NULL UNIQUE,
  provider_execution_id TEXT,
  attempts INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_events (
  id TEXT PRIMARY KEY,
  request_id TEXT NOT NULL,
  conversation_id TEXT NOT NULL,
  step TEXT NOT NULL,
  source_ids TEXT NOT NULL,
  tool TEXT NOT NULL,
  outcome TEXT NOT NULL,
  duration_ms INTEGER NOT NULL,
  created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS requests_by_student ON requests (student_id);
CREATE INDEX IF NOT EXISTS audit_by_conversation ON audit_events (conversation_id);

-- No policies are created, so the anon and authenticated API roles can read nothing.
ALTER TABLE students ENABLE ROW LEVEL SECURITY;
ALTER TABLE departments ENABLE ROW LEVEL SECURITY;
ALTER TABLE conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE turns ENABLE ROW LEVEL SECURITY;
ALTER TABLE counters ENABLE ROW LEVEL SECURITY;
ALTER TABLE requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE request_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE outbound_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY;
