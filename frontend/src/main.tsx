import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import "./index.css";
import { AuthProvider, useAuth } from "./lib/auth";
import Layout from "./components/Layout";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import ExamPage from "./pages/ExamPage";
import CapturePage from "./pages/CapturePage";
import MarkingPage from "./pages/MarkingPage";
import ReportPage from "./pages/ReportPage";
import AuditPage from "./pages/AuditPage";
import UsersPage from "./pages/UsersPage";
import ResultsPage from "./pages/ResultsPage";
import RescansPage from "./pages/RescansPage";
import SettingsPage from "./pages/SettingsPage";
import ReviewPage from "./pages/ReviewPage";
import TryQuestionPage from "./pages/TryQuestionPage";
import SheetTesterPage from "./pages/SheetTesterPage";

function Routed() {
  const { user, ready } = useAuth();
  if (!ready) return <div className="p-8 text-slate-500">Loading…</div>;
  if (!user) return <Login />;
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="exams/:id" element={<ExamPage />} />
        <Route path="booklets/:id/capture" element={<CapturePage />} />
        <Route path="booklets/:id/mark" element={<MarkingPage />} />
        <Route path="booklets/:id/report" element={<ReportPage />} />
        <Route path="booklets/:id/review" element={<ReviewPage />} />
        <Route path="try" element={<TryQuestionPage />} />
        <Route path="sheet-tester" element={<SheetTesterPage />} />
        <Route path="audit" element={<AuditPage />} />
        <Route path="users" element={<UsersPage />} />
        <Route path="results" element={<ResultsPage />} />
        <Route path="rescans" element={<RescansPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" />} />
      </Route>
    </Routes>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AuthProvider>
      <BrowserRouter><Routed /></BrowserRouter>
    </AuthProvider>
  </StrictMode>,
);
