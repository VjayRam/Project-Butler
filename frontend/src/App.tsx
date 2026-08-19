import { BrowserRouter, Routes, Route, Navigate, Link } from "react-router-dom";
import OnboardingPage from "./pages/OnboardingPage";
import DashboardPage from "./pages/DashboardPage";

function AppShell() {
  return (
    <div className="app-shell">
      <header className="app-header">
        <Link to="/onboarding" className="app-header__brand">
          <span className="app-header__mark">B</span>
          Butler
        </Link>
        <nav className="app-header__nav">
          <Link to="/onboarding">Onboarding</Link>
          <Link to="/dashboard">Dashboard</Link>
        </nav>
      </header>
      <main className="app-main">
        <Routes>
          <Route path="/onboarding" element={<OnboardingPage />} />
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="*" element={<Navigate to="/onboarding" replace />} />
        </Routes>
      </main>
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AppShell />
    </BrowserRouter>
  );
}
