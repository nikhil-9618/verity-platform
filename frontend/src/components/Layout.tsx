import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  BadgeCheck,
  ChevronDown,
  FileText,
  LayoutDashboard,
  LogOut,
  Menu,
  Mic,
  Radio,
  Settings,
  ShieldCheck,
  UserCog,
  Video,
  X,
  type LucideIcon,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { api } from '../services/api';
import { cn } from './ui';

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  end?: boolean;
}

const NAV_GROUPS: Array<{ title: string; items: NavItem[] }> = [
  {
    title: 'Analysis',
    items: [
      { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
      { to: '/audio', label: 'Audio', icon: Mic },
      { to: '/video', label: 'Video', icon: Video },
      { to: '/realtime', label: 'Real-time', icon: Radio },
    ],
  },
  {
    title: 'Verify',
    items: [
      { to: '/verification', label: 'Communication', icon: BadgeCheck },
      { to: '/reports', label: 'Reports', icon: FileText },
    ],
  },
  {
    title: 'System',
    items: [{ to: '/settings', label: 'Settings', icon: Settings }],
  },
];

function initialsFor(name?: string | null, code?: string | null): string {
  const source = (name || code || '?').trim();
  const parts = source.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return source.slice(0, 2).toUpperCase();
}

function currentPageLabel(pathname: string): string {
  for (const group of NAV_GROUPS) {
    for (const item of group.items) {
      if (pathname === item.to || (item.to !== '/' && pathname.startsWith(`${item.to}/`))) return item.label;
    }
  }
  return 'Workspace';
}

function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  const location = useLocation();
  const { user } = useAuth();
  const groups =
    user?.role === 'ADMIN'
      ? [
          ...NAV_GROUPS.slice(0, 2),
          { title: 'Administration', items: [{ to: '/admin', label: 'Users & audit', icon: UserCog }] },
          ...NAV_GROUPS.slice(2),
        ]
      : NAV_GROUPS;
  return (
    <div className="flex h-full flex-col">
      <div className="flex h-12 items-center gap-2 border-b border-slate-800 px-3">
        <ShieldCheck className="h-4 w-4 shrink-0 text-cyan-300" aria-hidden />
        <div className="min-w-0">
          <p className="truncate text-[13px] font-semibold leading-tight text-white">Deepfake Detection</p>
          <p className="font-mono text-[9px] uppercase tracking-[0.08em] text-slate-500">Workbench</p>
        </div>
      </div>

      <nav className="scroll-thin flex-1 overflow-y-auto px-2 py-3" aria-label="Main navigation">
        {groups.map((group) => (
          <div key={group.title} className="mb-4">
            <p className="mb-1 px-2 font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-slate-500">
              {group.title}
            </p>
            <ul className="space-y-px">
              {group.items.map((item) => {
                const Icon = item.icon;
                const isActive = item.end
                  ? location.pathname === item.to
                  : location.pathname === item.to || location.pathname.startsWith(`${item.to}/`);
                return (
                  <li key={item.to}>
                    <NavLink
                      to={item.to}
                      onClick={onNavigate}
                      className={cn(
                        'relative flex items-center gap-2 rounded-sm px-2 py-1.5 text-[13px] transition-colors duration-100',
                        isActive
                          ? 'bg-cyan-400/10 font-medium text-cyan-200'
                          : 'text-slate-400 hover:bg-ink-850 hover:text-slate-100',
                      )}
                    >
                      {isActive && <span className="absolute bottom-1 left-0 top-1 w-[3px] bg-cyan-400" aria-hidden />}
                      <Icon className={cn('ml-0.5 h-3.5 w-3.5 shrink-0', isActive ? 'text-cyan-300' : 'text-slate-500')} aria-hidden />
                      {item.label}
                    </NavLink>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      <div className="border-t border-slate-800 px-3 py-2.5">
        <p className="text-[11px] leading-snug text-slate-500">
          Audio and video results are separate. No merged score.
        </p>
      </div>
    </div>
  );
}

export function Layout() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [activeJobs, setActiveJobs] = useState(0);
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const pageLabel = currentPageLabel(location.pathname);
  const jobParam = new URLSearchParams(location.search).get('job');
  const contextLabel = jobParam ? `Investigation #${jobParam} ▸ ${pageLabel}` : pageLabel;

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    let cancelled = false;
    const loadJobs = async () => {
      try {
        const summary = await api.get<{ by_status: Record<string, number> }>('/analysis/summary');
        if (!cancelled) setActiveJobs((summary.by_status.QUEUED ?? 0) + (summary.by_status.RUNNING ?? 0));
      } catch {
        // Keep the last known count when the request fails.
      }
    };
    void loadJobs();
    const timer = window.setInterval(() => void loadJobs(), 15000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [location.pathname]);

  return (
    <div className="min-h-screen">
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-[220px] border-r border-slate-800 bg-ink-900 lg:block">
        <SidebarContent />
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation menu">
          <button
            type="button"
            aria-label="Close navigation"
            className="absolute inset-0 bg-black/50"
            onClick={() => setMobileOpen(false)}
          />
          <div className="absolute inset-y-0 left-0 w-[220px] max-w-[85vw] border-r border-slate-800 bg-ink-900 shadow-xl">
            <button
              type="button"
              aria-label="Close navigation"
              className="absolute right-2 top-3 rounded-sm p-1 text-slate-400 hover:bg-ink-800 hover:text-slate-100"
              onClick={() => setMobileOpen(false)}
            >
              <X className="h-4 w-4" aria-hidden />
            </button>
            <SidebarContent onNavigate={() => setMobileOpen(false)} />
          </div>
        </div>
      )}

      <div className="lg:pl-[220px]">
        <header className="sticky top-0 z-30 h-12 border-b border-slate-800 bg-ink-900">
          <div className="flex h-12 items-center justify-between gap-3 px-4 md:px-6">
            <div className="flex min-w-0 items-center gap-2">
              <button
                type="button"
                className="rounded-sm border border-slate-800 bg-ink-850 p-1.5 text-slate-400 transition-colors duration-100 hover:text-slate-100 lg:hidden"
                aria-label="Open navigation"
                onClick={() => setMobileOpen(true)}
              >
                <Menu className="h-4 w-4" aria-hidden />
              </button>
              <ShieldCheck className="hidden h-3.5 w-3.5 shrink-0 text-slate-500 lg:block" aria-hidden />
              <span className="hidden font-mono text-[11px] text-slate-600 lg:inline">/</span>
              <p className="truncate text-[13px] font-medium text-slate-200" title={contextLabel}>{contextLabel}</p>
            </div>
            <div className="flex items-center gap-3">
              <span className="hidden items-center gap-1.5 font-mono text-[11px] text-slate-400 sm:inline-flex">
                <span className={cn('h-1.5 w-1.5 rounded-[1px]', activeJobs > 0 ? 'bg-cyan-400' : 'bg-slate-600')} aria-hidden />
                Jobs: {activeJobs} active
              </span>
              <details className="relative">
                <summary className="flex cursor-pointer list-none items-center gap-1.5 rounded-sm border border-slate-800 bg-ink-850 px-2 py-1 text-xs text-slate-300 hover:bg-ink-800">
                  <span className="flex h-4 w-4 items-center justify-center rounded-sm bg-ink-700 font-mono text-[9px] text-slate-200">
                    {initialsFor(user?.full_name, user?.login_code)}
                  </span>
                  <span className="hidden max-w-[140px] truncate sm:inline">{user?.full_name || user?.login_code}</span>
                  <ChevronDown className="h-3 w-3 text-slate-500" aria-hidden />
                </summary>
                <div className="absolute right-0 top-full z-50 mt-1 w-48 rounded-sm border border-slate-800 bg-ink-900 p-1 shadow-lg">
                  <p className="truncate px-2 py-1 font-mono text-[10px] text-slate-500">
                    {user?.login_code ? `Code ${user.login_code}` : user?.email}
                  </p>
                  <button
                    type="button"
                    onClick={() => navigate('/settings')}
                    className="flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-xs text-slate-300 hover:bg-ink-850"
                  >
                    Settings
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      await logout();
                      navigate('/login', { replace: true });
                    }}
                    className="flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-xs text-slate-300 hover:bg-ink-850"
                  >
                    <LogOut className="h-3.5 w-3.5" aria-hidden />
                    Sign out
                  </button>
                </div>
              </details>
            </div>
          </div>
        </header>

        <main className="mx-auto max-w-[1440px] px-4 py-4 md:px-6 md:py-5">
          <div key={location.pathname} className="page-enter">
            <Outlet />
          </div>
          <footer className="mt-8 flex flex-col gap-1 border-t border-slate-800 pt-3 font-mono text-[10px] text-slate-600 sm:flex-row sm:justify-between">
            <span>Deepfake Detection</span>
            <span>Detection is not proof of manipulation. Results are for review.</span>
          </footer>
        </main>
      </div>
    </div>
  );
}
