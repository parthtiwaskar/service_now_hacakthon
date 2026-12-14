import { StrictMode, useCallback, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { loadSession, saveSession, type Session } from "./api";
import Layout from "./components/Layout";
import "./index.css";
import Emails from "./pages/Emails";
import Landing from "./pages/Landing";
import Library from "./pages/Library";
import Policy from "./pages/Policy";
import RequestDetail from "./pages/RequestDetail";
import Requests from "./pages/Requests";
import Workspace from "./pages/Workspace";

function App() {
  const [session, setState] = useState<Session | null>(loadSession);
  const setSession = useCallback((next: Session | null) => {
    saveSession(next);
    setState(next);
  }, []);
  const guard = (page: React.ReactNode) => (session ? page : <Navigate to="/" replace />);

  return (
    <BrowserRouter>
      <Layout session={session} onSignOut={() => setSession(null)}>
        <Routes>
          <Route path="/" element={<Landing session={session} onChoose={setSession} />} />
          <Route path="/workspace" element={guard(<Workspace key={session?.student.id} session={session!} />)} />
          <Route path="/requests" element={guard(<Requests />)} />
          <Route path="/requests/:reference" element={guard(<RequestDetail />)} />
          <Route path="/emails" element={guard(<Emails />)} />
          <Route path="/library" element={guard(<Library />)} />
          <Route path="/policies/:docId/:version" element={<Policy />} />
          <Route path="*" element={<Navigate to={session ? "/workspace" : "/"} replace />} />
        </Routes>
      </Layout>
    </BrowserRouter>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
