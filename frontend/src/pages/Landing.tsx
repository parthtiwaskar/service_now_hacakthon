import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { api, ApiError, saveSession, type Session } from "../api";
import Icon from "../components/Icon";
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

  const start = async () => {
    try {
      const next = await api<Session>("/api/session", { persona_id: selected });
      saveSession(next);
      onChoose(next);
      navigate("/workspace");
    } catch (e) {
      setError((e as ApiError).message);
    }
  };

  return (
    <div className="grid flex-1 content-center items-center gap-10 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
      <section className="space-y-5">
        <p className="eyebrow">Built for students</p>
        <h1 className="text-4xl font-bold tracking-tight lg:text-6xl">
          Campus tasks,
          <span className="block text-muted">handled for you.</span>
        </h1>
        <p className="max-w-xl text-base text-muted sm:text-lg">
          An agent for IT and Wi-Fi, exams, fees, hostel life and medical leave. It checks institute policy, asks only for
          what is missing, submits the request and keeps you updated.
        </p>
        <ul className="flex flex-wrap gap-2 text-sm font-semibold">
          {["Answers with sources", "Takes the next step", "Never approves anything"].map((t) => (
            <li key={t} className="rounded-full border border-line bg-white px-4 py-2">
              {t}
            </li>
          ))}
        </ul>
      </section>

      <section className="card space-y-4 text-center lg:p-8">
        <span className="orb mx-auto size-24">
          <Icon name="sparkle" className="size-10" />
        </span>
        <h2 className="text-xl font-bold">Open your workspace</h2>
        <label className="block text-left text-sm font-medium">
          Fictional student
          <select className="field mt-1" value={selected} onChange={(e) => setSelected(e.target.value)}>
            {students.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} · {s.programme}, semester {s.semester}
              </option>
            ))}
          </select>
        </label>
        <button className="btn-primary w-full" disabled={!selected} onClick={() => start()}>
          Let’s go
          <Icon name="arrow" className="size-4" />
        </button>
        {error && (
          <p role="alert" className="text-sm text-red-700">
            {error}
          </p>
        )}
      </section>
    </div>
  );
}
