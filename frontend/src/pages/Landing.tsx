import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { api, ApiError, saveSession, type Session } from "../api";
import { SCENARIOS } from "../scenarios";
import type { Student } from "../types";

export default function Landing({ session, onChoose }: { session: Session | null; onChoose: (s: Session) => void }) {
  const [students, setStudents] = useState<Student[]>([]);
  const [selected, setSelected] = useState("");
  const [error, setError] = useState("");
  const navigate = useNavigate();

  useEffect(() => {
    api<Student[]>("/api/personas")
      .then((list) => {
        setStudents(list);
        setSelected((s) => s || session?.student.id || list[0]?.id || "");
      })
      .catch((e: ApiError) => setError(e.message));
  }, [session?.student.id]);

  const start = async (scenario?: string) => {
    try {
      const next = await api<Session>("/api/session", { persona_id: selected });
      saveSession(next);
      onChoose(next);
      navigate(scenario ? `/chat?scenario=${scenario}` : "/chat");
    } catch (e) {
      setError((e as ApiError).message);
    }
  };

  return (
    <div className="space-y-8">
      <section className="space-y-3">
        <h1 className="text-3xl font-bold tracking-tight text-indigo-950 sm:text-4xl">Tell us the problem. We will point the way.</h1>
        <p className="max-w-2xl text-lg text-slate-700">
          One place to ask about campus Wi-Fi, exams, fees, hostel maintenance and medical leave. The assistant asks for
          what is missing, answers from institute policy with sources, and submits requests you can track.
        </p>
        <ul className="grid gap-3 text-sm sm:grid-cols-3">
          <li className="card">
            <strong>Answers with sources.</strong> Every policy statement links to the document and section.
          </li>
          <li className="card">
            <strong>Takes the next step.</strong> It can email information or submit a request for you.
          </li>
          <li className="card">
            <strong>Honest about limits.</strong> Submitted does not mean resolved, and it never approves anything.
          </li>
        </ul>
      </section>

      <section className="card space-y-3">
        <h2 className="font-bold">Choose a fictional student</h2>
        <label className="block text-sm">
          <span className="sr-only">Demo student</span>
          <select className="field max-w-md" value={selected} onChange={(e) => setSelected(e.target.value)}>
            {students.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} · {s.programme}, semester {s.semester}
              </option>
            ))}
          </select>
        </label>
        <button className="btn-primary" disabled={!selected} onClick={() => start()}>
          Start chatting
        </button>
        {error && (
          <p role="alert" className="text-sm text-red-700">
            {error}
          </p>
        )}
      </section>

      <section className="space-y-3">
        <h2 className="font-bold">Or try a demo scenario</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          {SCENARIOS.map((s) => (
            <button key={s.id} className="card text-left hover:border-indigo-400" disabled={!selected} onClick={() => start(s.id)}>
              <span className="block font-semibold">{s.title}</span>
              <span className="text-sm text-slate-600">“{s.message}”</span>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
