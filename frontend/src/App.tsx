import { BrowserRouter, Routes, Route, Navigate, Link, useLocation, useNavigate } from "react-router-dom";
import LandingPage from "./pages/LandingPage";
import OnboardingPage from "./pages/OnboardingPage";
import DashboardPage from "./pages/DashboardPage";
import SignupPage from "./pages/SignupPage";
import LoginPage from "./pages/LoginPage";
import SettingsPage from "./pages/SettingsPage";
import RequireAuth from "./components/RequireAuth";
import { useSession } from "./lib/useSession";
import { supabase } from "./lib/supabaseClient";
import logoIcon from "./assets/logo-icon.png";

function BackLink() {
  const navigate = useNavigate();

  function handleBack() {
    if (window.history.length > 2) {
      navigate(-1);
    } else {
      navigate("/dashboard");
    }
  }

  return (
    <button type="button" className="app-header__back" onClick={handleBack}>
      ← Back
    </button>
  );
}

function AppShell() {
  const { session, loading } = useSession();
  const location = useLocation();

  async function handleLogout() {
    await supabase.auth.signOut();
  }

  return (
    <div className="app-shell">
      <header className="app-header">
        <Link to="/" className="app-header__brand">
          <img src={logoIcon} className="app-header__mark" alt="" />
          Butler
        </Link>
        <nav className="app-header__nav">
          {loading ? null : session ? (
            location.pathname === "/" ? (
              <>
                <Link to="/dashboard">Dashboard</Link>
                <button type="button" className="app-header__logout" onClick={handleLogout}>
                  Log out
                </button>
              </>
            ) : location.pathname === "/settings" ? (
              <BackLink />
            ) : (
              <Link to="/settings">Settings</Link>
            )
          ) : (
            <>
              <Link to="/login">Log in</Link>
              <Link to="/signup" className="btn btn-primary btn-sm">Sign up</Link>
            </>
          )}
        </nav>
      </header>
      <main className="app-main">
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/signup" element={<SignupPage />} />
          <Route path="/onboarding" element={<RequireAuth><OnboardingPage /></RequireAuth>} />
          <Route path="/dashboard" element={<RequireAuth><DashboardPage /></RequireAuth>} />
          <Route path="/settings" element={<RequireAuth><SettingsPage /></RequireAuth>} />
          <Route path="*" element={<Navigate to="/" replace />} />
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
