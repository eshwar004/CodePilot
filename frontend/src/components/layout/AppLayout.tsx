import { Activity, BookOpen, Code2, LayoutDashboard, Search, GitBranch } from "lucide-react";
import { NavLink, Outlet } from "react-router-dom";

const navigation = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/repositories", label: "Repositories", icon: GitBranch },
  { to: "/ask", label: "Ask CodePilot", icon: Search },
  { to: "/evaluation", label: "Evaluation", icon: Activity },
];

export default function AppLayout() {
  return (
    <div className="min-h-screen bg-canvas text-ink">
      <aside className="fixed inset-y-0 left-0 z-20 hidden w-60 border-r border-line bg-white lg:flex lg:flex-col">
        <div className="flex h-16 items-center gap-2.5 border-b border-line px-5">
          <span className="flex h-8 w-8 items-center justify-center rounded-md bg-slate-700 text-white"><Code2 size={18} /></span>
          <span className="text-sm font-semibold tracking-tight">CodePilot <span className="text-muted">AI</span></span>
        </div>
        <div className="px-3 pt-6">
          <p className="px-3 pb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">Workspace</p>
          <nav className="space-y-1">
            {navigation.map(({ to, label, icon: Icon, end }) => (
              <NavLink key={to} to={to} end={end} className={({ isActive }) => `flex items-center gap-3 rounded-md px-3 py-2.5 text-sm transition-colors ${isActive ? "bg-slate-100 font-medium text-ink" : "text-muted hover:bg-slate-50 hover:text-ink"}`}>
                <Icon size={17} strokeWidth={1.8} />{label}
              </NavLink>
            ))}
          </nav>
        </div>
        <div className="mt-auto border-t border-line px-5 py-4 text-xs text-slate-400">
          <div className="flex items-center gap-2"><BookOpen size={14} /> Python repository assistant</div>
        </div>
      </aside>

      <div className="lg:pl-60">
        <header className="sticky top-0 z-10 border-b border-line bg-white/95 backdrop-blur-sm">
          <div className="mx-auto flex h-14 max-w-[1440px] items-center justify-between px-4 sm:px-6 lg:px-8">
            <div className="flex items-center gap-2 text-sm font-semibold lg:hidden"><Code2 size={18} /> CodePilot AI</div>
            <div className="hidden text-xs text-muted lg:block">Repository understanding workspace</div>
            <div className="text-xs text-muted">Local workspace</div>
          </div>
          <nav className="flex gap-1 overflow-x-auto border-t border-slate-100 px-3 py-2 lg:hidden">
            {navigation.map(({ to, label, icon: Icon, end }) => (
              <NavLink key={to} to={to} end={end} className={({ isActive }) => `flex shrink-0 items-center gap-2 rounded-md px-3 py-2 text-xs ${isActive ? "bg-slate-100 font-medium text-ink" : "text-muted"}`}>
                <Icon size={15} />{label}
              </NavLink>
            ))}
          </nav>
        </header>
        <main className="mx-auto max-w-[1440px] px-4 py-7 sm:px-6 lg:px-8 lg:py-9"><Outlet /></main>
      </div>
    </div>
  );
}
