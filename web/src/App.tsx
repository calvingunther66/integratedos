import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "./auth";
import { hasPerm } from "./types";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Files from "./pages/Files";
import TerminalPage from "./pages/Terminal";
import AiChat from "./pages/AiChat";
import Power from "./pages/Power";
import Gpio from "./pages/Gpio";
import Tasks from "./pages/Tasks";
import Admin from "./pages/Admin";
import Settings from "./pages/Settings";

interface NavEntry {
  path: string;
  label: string;
  icon: string;
  perm: string | null;
  element: React.ReactNode;
}

const NAV: NavEntry[] = [
  { path: "/", label: "Dashboard", icon: "▤", perm: "dashboard.view", element: <Dashboard /> },
  { path: "/files", label: "Files", icon: "🗀", perm: "files.read", element: <Files /> },
  { path: "/ai", label: "AI Chat", icon: "✦", perm: "ai.use", element: <AiChat /> },
  { path: "/terminal", label: "Terminal", icon: "❯", perm: "terminal.use", element: <TerminalPage /> },
  { path: "/power", label: "Power & Services", icon: "⏻", perm: "power.use|services.manage", element: <Power /> },
  { path: "/gpio", label: "GPIO", icon: "⎍", perm: "gpio.use", element: <Gpio /> },
  { path: "/tasks", label: "Scheduled Tasks", icon: "◷", perm: "tasks.manage", element: <Tasks /> },
  { path: "/admin", label: "Admin", icon: "⚙", perm: "admin.users|admin.audit", element: <Admin /> },
  { path: "/settings", label: "Settings", icon: "☰", perm: null, element: <Settings /> },
];

function allowed(perm: string | null, user: ReturnType<typeof useAuth>["user"]): boolean {
  if (perm === null) return true;
  return perm.split("|").some((p) => hasPerm(user, p));
}

export default function App() {
  const { user, loading, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  if (loading) {
    return (
      <div className="login-wrap">
        <div className="muted">Loading…</div>
      </div>
    );
  }

  if (!user) return <Login />;

  const items = NAV.filter((n) => allowed(n.perm, user));
  const fallback = items[0]?.path ?? "/settings";

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="dot" />
          <span>IntegratedOS</span>
        </div>
        {items.map((n) => (
          <div
            key={n.path}
            className={`nav-item ${location.pathname === n.path ? "active" : ""}`}
            onClick={() => navigate(n.path)}
          >
            <span className="icon">{n.icon}</span>
            <span className="label">{n.label}</span>
          </div>
        ))}
        <div className="nav-spacer" />
        <div className="nav-item" onClick={() => logout()}>
          <span className="icon">⏏</span>
          <span className="label">Sign out</span>
        </div>
        <div className="nav-user">
          <b>{user.display_name || user.username}</b>
          {user.role}
        </div>
      </aside>
      <main className="main">
        <Routes>
          {items.map((n) => (
            <Route key={n.path} path={n.path} element={n.element} />
          ))}
          <Route path="*" element={<Navigate to={fallback} replace />} />
        </Routes>
      </main>
    </div>
  );
}
