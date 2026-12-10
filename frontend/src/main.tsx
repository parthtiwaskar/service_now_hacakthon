import { StrictMode, useCallback, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { loadSession, saveSession, type Session } from "./api";
import Layout from "./components/Layout";
import "./index.css";
import Chat from "./pages/Chat";
import Landing from "./pages/Landing";
import Policy from "./pages/Policy";
import RequestDetail from "./pages/RequestDetail";
import Requests from "./pages/Requests";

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
          <Route path="/chat" element={guard(<Chat key={session?.student.id} session={session!} />)} />
          <Route path="/requests" element={guard(<Requests />)} />
          <Route path="/requests/:reference" element={guard(<RequestDetail />)} />
          <Route path="/policies/:docId/:version" element={<Policy />} />
          <Route path="*" element={<Navigate to="/" replace />} />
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
