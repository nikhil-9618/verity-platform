import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  Activity,
  BadgeCheck,
  BarChart3,
  FileSearch,
  FileText,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  Mic,
  Radio,
  Search,
  Settings,
  ShieldCheck,
  Video,
  X,
  type LucideIcon,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { Badge, cn } from './ui';

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
}

const NAV_GROUPS: Array<{ title: string; items: NavItem[] }> = [
  {
    title: 'Overview',
    items: [{ to: '/', label: 'Dashboard', icon: LayoutDashboard }],
  },
  {
    title: 'Media analysis',
    items: [
      { to: '/audio', label: 'Audio analyzer', icon: Mic },
      { to: '/video', label: 'Video analyzer', icon: Video },
      { to: '/realtime', label: 'Live monitoring', icon: Radio },
    ],
  },
  {
    title: 'Verification',
    items: [{ to: '/verification', label: 'Communication check', icon: BadgeCheck }],
  },
  {
    title: 'Records',
    items: [
      { to: '/history', label: 'Investigation history', icon: History },
      { to: '/evidence', label: 'Evidence explorer', icon: FileSearch },
      { to: '/reports', label: 'Reports', icon: FileText },
    ],
  },
  {
    title: 'System',
    items: [
      { to: '/models', label: 'Model performance', icon: BarChart3 },
      { to: '/settings', label: 'Settings', icon: Settings },
    ],
  },
];

function initialsFor(name?: string | null, email?: string): string {
  const source = (name || email || '?').trim();
  const parts = source.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return source.slice(0, 2).toUpperCase();
}

function roleTone(role?: string): string {
  if (role === 'ADMIN') return 'VIOLET';
  if (role === 'ANALYST') return 'CYAN';
  return 'NEUTRAL';
}

function currentPageLabel(pathname: string): string {
  for (const group of NAV_GROUPS) {
    for (const item of group.items) {
      if (pathname === item.to || (item.to !== '/' && pathname.startsWith(`${item.to}/`))) return item.label;
    }
  }
  return 'Forensic console';
}

function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-3 px-5 py-5">
        <div className="relative flex h-10 w-10 items-center justify-center rounded-xl border border-cyan-400/40 bg-gradient-to-br from-cyan-400/25 to-teal-400/5 text-cyan-300 shadow-glow">
          <ShieldCheck className="h-5 w-5" aria-hidden />
        </div>
        <div className="min-w-0">
          <p className="text-[15px] font-semibold tracking-[0.16em] text-white">SENTINEL</p>
          <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-slate-500">Forensic console</p>
        </div>
      </div>

      <nav className="scroll-thin flex-1 overflow-y-auto px-3 pb-4" aria-label="Main navigation">
        {NAV_GROUPS.map((group) => (
          <div key={group.title} className="mb-4">
            <p className="mb-1.5 px-2.5 font-mono text-[9px] font-semibold uppercase tracking-[0.2em] text-slate-500">
              {group.title}
            </p>
            <ul className="space-y-0.5">
              {group.items.map((item) => {
                const Icon = item.icon;
                const isActive =
                  item.to === '/'
                    ? location.pathname === '/'
                    : location.pathname === item.to || location.pathname.startsWith(`${item.to}/`);
                return (
                  <li key={item.to}>
                    <NavLink
                      to={item.to}
                      onClick={onNavigate}
                      className={cn(
                        'group relative flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] font-medium transition',
                        isActive
                          ? 'bg-cyan-400/10 text-cyan-100 shadow-[inset_0_0_0_1px_rgba(34,211,238,0.22)]'
                          : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-100',
                      )}
                    >
                      {isActive && <span className="absolute left-0 top-1/2 h-4 w-0.5 -translate-y-1/2 rounded-full bg-cyan-300" aria-hidden />}
                      <Icon className={cn('h-4 w-4 shrink-0', isActive ? 'text-cyan-300' : 'text-slate-500 group-hover:text-slate-300')} aria-hidden />
                      {item.label}
                    </NavLink>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      <div className="border-t border-slate-800/80 p-3">
        <div className="flex items-center gap-2.5 rounded-xl border border-slate-800 bg-ink-950/60 px-3 py-2.5">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-slate-700 bg-slate-800 font-mono text-[11px] font-semibold text-cyan-200">
            {initialsFor(user?.full_name, user?.email)}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-xs font-medium text-slate-200">{user?.full_name || 'User'}</p>
            <div className="mt-1">
              <Badge value={user?.role ?? 'VIEWER'} tone={roleTone(user?.role)} className="px-1.5 py-0 text-[9px]" />
            </div>
          </div>
          <button
            type="button"
            title="Sign out"
            aria-label="Sign out"
            onClick={async () => {
              await logout();
              navigate('/login', { replace: true });
            }}
            className="rounded-lg p-2 text-slate-400 transition hover:bg-slate-800 hover:text-white"
          >
            <LogOut className="h-4 w-4" aria-hidden />
          </button>
        </div>
        <p className="mt-2 px-1 font-mono text-[9px] leading-relaxed tracking-wide text-slate-600">
          Audio and video findings are independent. No merged score.
        </p>
      </div>
    </div>
  );
}

export function Layout() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  const { user } = useAuth();
  const pageLabel = currentPageLabel(location.pathname);

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  return (
    <div className="min-h-screen">
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-64 border-r border-slate-800/80 bg-ink-900/80 backdrop-blur-xl lg:block">
        <SidebarContent />
      </aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation menu">
          <button
            type="button"
            aria-label="Close navigation"
            className="absolute inset-0 bg-black/70 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <div className="absolute inset-y-0 left-0 w-[280px] max-w-[85vw] border-r border-slate-800 bg-ink-900 shadow-2xl">
            <button
              type="button"
              aria-label="Close navigation"
              className="absolute right-3 top-5 rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
              onClick={() => setMobileOpen(false)}
            >
              <X className="h-4 w-4" aria-hidden />
            </button>
            <SidebarContent onNavigate={() => setMobileOpen(false)} />
          </div>
        </div>
      )}

      <div className="lg:pl-64">
        <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-ink-950/80 backdrop-blur-xl">
          <div className="mx-auto flex h-16 max-w-[1500px] items-center justify-between gap-3 px-4 md:px-8">
            <div className="flex min-w-0 items-center gap-3">
              <button
                type="button"
                className="rounded-lg border border-slate-800 bg-ink-900 p-2 text-slate-300 transition hover:border-slate-600 hover:text-white lg:hidden"
                aria-label="Open navigation"
                onClick={() => setMobileOpen(true)}
              >
                <Menu className="h-4 w-4" aria-hidden />
              </button>
              <div className="min-w-0">
                <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-slate-500">Forensic console / Workspace</p>
                <p className="truncate text-sm font-medium text-slate-200">{pageLabel}</p>
              </div>
            </div>
            <div className="flex items-center gap-2 sm:gap-4">
              <div className="hidden items-center gap-2 rounded-lg border border-slate-800 bg-ink-900/70 px-2.5 py-1.5 sm:flex">
                <span className="relative flex h-2 w-2">
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-60" />
                  <span className="relative inline-flex h-2 w-2 rounded-full bg-emerald-400" />
                </span>
                <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-slate-400">Local processing</span>
              </div>
              <NavLink
                to="/verification"
                className="hidden items-center gap-1.5 rounded-lg border border-slate-800 bg-ink-900/70 px-2.5 py-1.5 text-xs text-slate-300 transition hover:border-cyan-500/40 hover:text-cyan-200 md:inline-flex"
              >
                <Search className="h-3.5 w-3.5" aria-hidden />
                Verify a request
              </NavLink>
              <div className="flex items-center gap-2 rounded-lg border border-slate-800 bg-ink-900/70 px-2.5 py-1.5">
                <Activity className="h-3.5 w-3.5 text-cyan-300" aria-hidden />
                <span className="hidden text-xs text-slate-300 sm:inline">{user?.full_name || user?.email}</span>
                <span className="font-mono text-[10px] text-slate-500 sm:hidden">{initialsFor(user?.full_name, user?.email)}</span>
              </div>
            </div>
          </div>
        </header>

        <main className="mx-auto max-w-[1500px] px-4 py-6 md:px-8 md:py-8">
          <Outlet />
          <footer className="mt-10 flex flex-col gap-1 border-t border-slate-800/60 pt-5 font-mono text-[10px] uppercase tracking-[0.12em] text-slate-600 sm:flex-row sm:justify-between">
            <span>Sentinel forensic console · Research prototype</span>
            <span>Model outputs are evidence for review, not proof</span>
          </footer>
        </main>
      </div>
    </div>
  );
}
