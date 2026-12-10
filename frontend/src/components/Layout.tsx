import { useEffect, useState } from "react";
import { Link, NavLink } from "react-router-dom";

import { api, type Session } from "../api";

type Health = { providers: { llm: string; automation: string } };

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

  const link = ({ isActive }: { isActive: boolean }) =>
    `rounded-lg px-3 py-2 text-sm font-semibold ${isActive ? "bg-indigo-100 text-indigo-900" : "text-slate-700 hover:bg-slate-100"}`;

  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:p-2">
        Skip to content
      </a>
      <p className="bg-amber-100 px-4 py-1.5 text-center text-xs font-medium text-amber-950">
        Demo with a fictional institute and synthetic data. Nothing here reaches a real office.
        {health?.providers.llm === "mock" && " Replies are rule based (no AI model connected)."}
        {health?.providers.automation === "mock" && " Emails are captured, not sent."}
      </p>
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-4xl flex-wrap items-center justify-between gap-2 px-4 py-3">
          <Link to="/" className="font-bold text-indigo-900">
            Aurelia Student Support
          </Link>
          {session && (
            <nav aria-label="Main" className="flex flex-wrap items-center gap-1">
              <NavLink to="/chat" className={link}>
                Assistant
              </NavLink>
              <NavLink to="/requests" className={link}>
                My requests
              </NavLink>
              <Link to="/" onClick={onSignOut} className="px-3 py-2 text-sm text-slate-600 underline">
                Switch student ({session.student.name.split(" ")[0]})
              </Link>
            </nav>
          )}
        </div>
      </header>
      <main id="main" className="mx-auto w-full max-w-4xl flex-1 px-4 py-6">
        {children}
      </main>
    </div>
  );
}
