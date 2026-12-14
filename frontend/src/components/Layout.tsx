import { useEffect, useState } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";

import { api, type Session } from "../api";
import Icon, { type IconName } from "./Icon";

type Health = { providers: { llm: string; automation: string } };

const NAV: { to: string; label: string; icon: IconName }[] = [
  { to: "/workspace", label: "Workspace", icon: "workspace" },
  { to: "/requests", label: "Tracker", icon: "tracker" },
  { to: "/emails", label: "Emails", icon: "mail" },
  { to: "/library", label: "Library", icon: "library" },
];

function Brand() {
  return (
    <Link to="/" className="flex items-center gap-3">
      <span className="orb size-9">
        <Icon name="sparkle" />
      </span>
      <span className="leading-tight">
        <span className="block font-bold">Aurelia</span>
        <span className="block text-xs text-muted">Student Agent</span>
      </span>
    </Link>
  );
}

export default function Layout({
  session,
  onSignOut,
  children,
}: {
  session: Session | null;
  onSignOut: () => void;
  children: React.ReactNode;
}) {
  const [health, setHealth] = useState<Health | null>(null);
  useEffect(() => {
    api<Health>("/health").then(setHealth).catch(() => setHealth(null));
  }, []);
  const { pathname } = useLocation();
  const navigate = useNavigate();
  useEffect(() => {
    if (!window.location.hash) window.scrollTo(0, 0);
  }, [pathname]);

  const side = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-3 rounded-full px-4 py-2.5 text-sm font-semibold transition ${isActive ? "bg-brand-100 text-brand-700" : "text-muted hover:bg-white"}`;
  const tab = ({ isActive }: { isActive: boolean }) =>
    `flex min-h-14 flex-1 flex-col items-center justify-center gap-0.5 text-xs font-semibold ${isActive ? "text-brand-600" : "text-muted"}`;
  const student = session?.student;

  return (
    <div className={`min-h-dvh ${session ? "has-tabs lg:grid lg:grid-cols-[16rem_minmax(0,1fr)]" : ""}`}>
      <a href="#main" className="sr-only focus:not-sr-only focus:p-2">
        Skip to content
      </a>

      {student && (
        <aside className="sticky top-0 hidden h-dvh flex-col gap-6 border-r border-line bg-white/60 p-5 backdrop-blur lg:flex">
          <Brand />
          <button className="btn-dark w-full" onClick={() => navigate("/workspace", { state: { newTask: Date.now() } })}>
            <Icon name="plus" className="size-4" />
            New task
          </button>
          <nav aria-label="Main" className="space-y-1">
            {NAV.map((item) => (
              <NavLink key={item.to} to={item.to} className={side}>
                <Icon name={item.icon} />
                {item.label}
              </NavLink>
            ))}
          </nav>
          <div className="mt-auto rounded-2xl border border-line bg-white p-3">
            <div className="flex items-center gap-3">
              <span className="grid size-10 shrink-0 place-items-center rounded-full bg-brand-100 font-bold text-brand-700">
                {student.name.split(" ").map((w) => w[0]).join("")}
              </span>
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold">{student.name}</p>
                <p className="truncate text-xs text-muted">
                  {student.programme} · Sem {student.semester}
                </p>
              </div>
            </div>
            <p className="mt-2 text-xs text-muted">
              {student.hostel}, room {student.room}
            </p>
            <Link to="/" onClick={onSignOut} className="mt-1 inline-block text-xs font-semibold text-brand-600 underline">
              Switch student
            </Link>
          </div>
        </aside>
      )}

      <div className="flex min-h-dvh min-w-0 flex-col">
        <p className="bg-butter/80 px-4 py-1.5 text-center text-xs font-medium text-[#6f5300]">
          Demo with synthetic data. Nothing reaches a real office.
          {health?.providers.llm === "mock" && <span className="hidden sm:inline"> Replies are rule based (no AI model connected).</span>}
          {health?.providers.automation === "mock" && " Emails are captured, not sent."}
        </p>
        <header className={`flex items-center justify-between gap-2 px-4 py-3 ${student ? "lg:hidden" : "mx-auto w-full max-w-6xl"}`}>
          <Brand />
          {student && <span className="truncate text-sm text-muted">{student.name.split(" ")[0]}</span>}
        </header>
        <main
          id="main"
          className="mx-auto flex w-full max-w-7xl flex-1 flex-col px-3 pt-2 pb-[calc(var(--tabbar)+1rem)] sm:px-6 lg:px-8 lg:py-8"
        >
          {children}
        </main>
      </div>

      {student && (
        <nav aria-label="Main (compact)" className="fixed inset-x-0 bottom-0 z-20 flex border-t border-line bg-white pb-[env(safe-area-inset-bottom)] lg:hidden">
          {NAV.map((item) => (
            <NavLink key={item.to} to={item.to} className={tab}>
              <Icon name={item.icon} className="size-6" />
              {item.label}
            </NavLink>
          ))}
          <Link to="/" onClick={onSignOut} className={tab({ isActive: false })}>
            <Icon name="user" className="size-6" />
            Switch
          </Link>
        </nav>
      )}
    </div>
  );
}
