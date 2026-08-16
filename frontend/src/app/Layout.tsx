import { NavLink, Outlet } from "react-router-dom";
import { useBackendStatus } from "@/shared/hooks/useBackendStatus";
import { StatusBadge } from "@/shared/ui/StatusBadge";

const NAV_ITEMS = [
  { to: "/alerts", label: "Alert Stream" },
  { to: "/incidents", label: "Incident Timeline" },
  { to: "/mitre-heatmap", label: "MITRE Heatmap" },
  { to: "/agent-reasoning", label: "Agent Reasoning" },
] as const;

export function Layout() {
  const backendStatus = useBackendStatus();

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="flex items-center justify-between border-b border-slate-800 px-6 py-4">
        <div>
          <h1 className="text-lg font-semibold tracking-tight">SOC Intelligence Platform</h1>
          <p className="text-xs text-slate-400">Enterprise Agentic AI SOC Intelligence Platform</p>
        </div>
        <StatusBadge status={backendStatus} />
      </header>

      <div className="flex">
        <nav className="w-56 shrink-0 border-r border-slate-800 px-3 py-4">
          <ul className="space-y-1">
            {NAV_ITEMS.map((item) => (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  className={({ isActive }) =>
                    `block rounded-md px-3 py-2 text-sm font-medium transition-colors ${
                      isActive
                        ? "bg-slate-800 text-white"
                        : "text-slate-400 hover:bg-slate-900 hover:text-slate-200"
                    }`
                  }
                >
                  {item.label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>

        <main className="flex-1 px-8 py-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
