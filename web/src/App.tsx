import { Navigate, NavLink, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import { hasPerm } from "./types";
import { Skeleton, SkeletonCards } from "./components/Skeleton";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Files from "./pages/Files";
import TerminalPage from "./pages/Terminal";
import AiChat from "./pages/AiChat";
import OpenClaw from "./pages/OpenClaw";
import SmartHome from "./pages/SmartHome";
import DevStudio from "./pages/DevStudio";
import Power from "./pages/Power";
import Gpio from "./pages/Gpio";
import Tasks from "./pages/Tasks";
import Network from "./pages/Network";
import Tracker from "./pages/Tracker";
import Games from "./pages/Games";
import Automations from "./pages/Automations";
import Sensors from "./pages/Sensors";
import StatusPage from "./pages/StatusPage";
import DataBackups from "./pages/DataBackups";
import Containers from "./pages/Containers";
import Backups from "./pages/Backups";
import Update from "./pages/Update";
import Admin from "./pages/Admin";
import Settings from "./pages/Settings";

interface NavEntry {
  path: string;
  label: string;
  icon: string;
  perm: string | null;
  /** Module key this nav entry belongs to (must be enabled). */
  module: string | null;
  element: React.ReactNode;
}

const NAV: NavEntry[] = [
  { path: "/", label: "Dashboard", icon: "▤", perm: "dashboard.view", module: "dashboard", element: <Dashboard /> },
  { path: "/files", label: "Files", icon: "🗀", perm: "files.read", module: "files", element: <Files /> },
  { path: "/ai", label: "AI Chat", icon: "✦", perm: "ai.use", module: "ai", element: <AiChat /> },
  { path: "/openclaw", label: "OpenClaw", icon: "🦞", perm: "openclaw.use|openclaw.manage", module: "openclaw", element: <OpenClaw /> },
  { path: "/smart-home", label: "Smart Home & Apps", icon: "⌂", perm: "apps.use|apps.manage", module: "apps", element: <SmartHome /> },
  { path: "/terminal", label: "Terminal", icon: "❯", perm: "terminal.use", module: "terminal", element: <TerminalPage /> },
  { path: "/dev", label: "Dev Studio", icon: "⟨⟩", perm: "dev.use", module: "dev", element: <DevStudio /> },
  { path: "/power", label: "Power & Services", icon: "⏻", perm: "power.use|services.manage", module: "power", element: <Power /> },
  { path: "/gpio", label: "GPIO", icon: "⎍", perm: "gpio.use", module: "gpio", element: <Gpio /> },
  { path: "/tasks", label: "Scheduled Tasks", icon: "◷", perm: "tasks.manage", module: "tasks", element: <Tasks /> },
  { path: "/network", label: "Network", icon: "⇄", perm: "network.manage", module: "network", element: <Network /> },
  { path: "/tracker", label: "Device Tracker", icon: "◎", perm: "tracker.use", module: "tracker", element: <Tracker /> },
  { path: "/games", label: "Game Servers", icon: "◱", perm: "games.use|games.manage", module: "games", element: <Games /> },
  { path: "/automations", label: "Automations", icon: "⚡", perm: "automations.manage", module: "automations", element: <Automations /> },
  { path: "/sensors", label: "Sensors", icon: "🌡", perm: "sensors.use|sensors.manage", module: "sensors", element: <Sensors /> },
  { path: "/status", label: "Status Page", icon: "◉", perm: "status.manage", module: "status", element: <StatusPage /> },
  { path: "/data-backups", label: "Data Backups", icon: "⛁", perm: "datavault.manage", module: "vault", element: <DataBackups /> },
  { path: "/containers", label: "Containers", icon: "⬢", perm: "containers.use|containers.manage", module: "containers", element: <Containers /> },
  { path: "/backups", label: "Backups", icon: "⛃", perm: "backups.manage", module: "backup", element: <Backups /> },
  { path: "/update", label: "System Update", icon: "⭯", perm: "system.update", module: "update", element: <Update /> },
  { path: "/admin", label: "Admin", icon: "⚙", perm: "admin.users|admin.audit|admin.modules", module: "admin", element: <Admin /> },
  { path: "/settings", label: "Settings", icon: "☰", perm: null, module: null, element: <Settings /> },
];

function allowed(perm: string | null, user: ReturnType<typeof useAuth>["user"]): boolean {
  if (perm === null) return true;
  return perm.split("|").some((p) => hasPerm(user, p));
}

export default function App() {
  const { user, modules, loading, logout } = useAuth();

  if (loading) {
    // Draw the real app frame while the session check runs, so a signed-in
    // hard reload doesn't flash a bare page and repaint the whole frame twice.
    return (
      <div className="shell">
        <aside className="sidebar">
          <div className="brand">
            <div className="dot" />
            <span>IntegratedOS</span>
          </div>
          {Array.from({ length: 9 }, (_, i) => (
            <div key={i} className="nav-item" style={{ cursor: "default" }}>
              <Skeleton h={13} w={[62, 48, 74, 55, 68, 44, 58, 70, 50][i] + "%"} />
            </div>
          ))}
        </aside>
        <main className="main">
          <Skeleton h={30} w={200} style={{ marginBottom: 22 }} />
          <SkeletonCards count={4} h={120} minWidth={186} />
        </main>
      </div>
    );
  }

  if (!user) return <Login />;

  const items = NAV.filter(
    (n) => allowed(n.perm, user) && (n.module === null || modules[n.module] !== false)
  );
  const fallback = items[0]?.path ?? "/settings";

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="dot" />
          <span>IntegratedOS</span>
        </div>
        {items.map((n) => (
          <NavLink
            key={n.path}
            to={n.path}
            end
            className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
          >
            <span className="icon">{n.icon}</span>
            <span className="label">{n.label}</span>
          </NavLink>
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
