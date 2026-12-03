import { NavLink, Link } from "react-router-dom";
import { UserButton } from "@clerk/react";
import { Link2, Calendar, Clock, LayoutGrid, Settings, Users, ExternalLink, Copy, ArrowLeft } from "lucide-react";
import { toast } from "sonner";
import { useMe, publicUrl } from "@/lib/api";

const NAV = [
  { name: "Event Types", to: "/event-types", icon: Link2, id: "nav-event-types" },
  { name: "Bookings", to: "/bookings/upcoming", match: "/bookings", icon: Calendar, id: "nav-bookings" },
  { name: "Availability", to: "/availability", icon: Clock, id: "nav-availability" },
  { name: "Teams", to: "/teams", icon: Users, id: "nav-teams" },
  { name: "Apps", to: "/apps", icon: LayoutGrid, id: "nav-apps" },
  { name: "Settings", to: "/settings/my-account/profile", match: "/settings", icon: Settings, id: "nav-settings" },
];

const navCls = (active) =>
  `flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm transition-colors duration-150 ${
    active ? "bg-zinc-200/70 font-medium text-zinc-900" : "text-zinc-600 hover:bg-zinc-100 hover:text-zinc-900"
  }`;

function Sidebar({ me }) {
  const copy = () => {
    navigator.clipboard?.writeText(publicUrl(`/${me.username}`));
    toast.success("Link copied!");
  };
  return (
    <aside className="sticky top-0 hidden h-screen w-56 shrink-0 flex-col justify-between border-r border-zinc-200 bg-zinc-50 px-3 py-4 md:flex" data-testid="sidebar">
      <div>
        <div className="mb-6 flex items-center justify-between px-2">
          <Link to="/event-types" className="font-cal text-xl tracking-tight text-zinc-900" data-testid="logo-link">Cal.diy</Link>
          <UserButton />
        </div>
        <nav className="space-y-0.5">
          {NAV.map(({ name, to, match, icon: Icon, id }) => (
            <NavLink key={name} to={to} data-testid={id}
              className={({ isActive }) => navCls(isActive || (match && window.location.pathname.startsWith(match)))}>
              <Icon className="h-4 w-4" />
              {name}
            </NavLink>
          ))}
        </nav>
      </div>
      <div className="space-y-0.5">
        <a href={`/${me.username}`} target="_blank" rel="noreferrer" className={navCls(false)} data-testid="view-public-page-link">
          <ExternalLink className="h-4 w-4" /> View public page
        </a>
        <button onClick={copy} className={`${navCls(false)} w-full`} data-testid="copy-public-page-link">
          <Copy className="h-4 w-4" /> Copy public page link
        </button>
        <div className="truncate px-2.5 pt-3 text-xs text-zinc-400" data-testid="sidebar-user-name">{me.name || me.email}</div>
      </div>
    </aside>
  );
}

function MobileNav() {
  return (
    <nav className="fixed inset-x-0 bottom-0 z-40 flex justify-around border-t border-zinc-200 bg-white/95 py-2 backdrop-blur md:hidden">
      {NAV.map(({ name, to, icon: Icon, id }) => (
        <NavLink key={name} to={to} data-testid={`mobile-${id}`}
          className={({ isActive }) => `flex flex-col items-center gap-0.5 text-[10px] ${isActive ? "text-zinc-900" : "text-zinc-500"}`}>
          <Icon className="h-5 w-5" />
          {name.split(" ")[0]}
        </NavLink>
      ))}
    </nav>
  );
}

export default function Shell({ title, subtitle, actions, backTo, children }) {
  const { data: me } = useMe();
  return (
    <div className="flex min-h-screen bg-white">
      <Sidebar me={me} />
      <div className="min-w-0 flex-1 pb-20 md:pb-0">
        <div className="flex items-center justify-between border-b border-zinc-100 px-4 py-3 md:hidden">
          <span className="font-cal text-lg">Cal.diy</span>
          <UserButton />
        </div>
        <main className="mx-auto w-full max-w-6xl px-4 py-6 md:px-10 md:py-10">
          <header className="mb-8 flex flex-wrap items-start justify-between gap-4 animate-in fade-in duration-300">
            <div className="flex items-start gap-3">
              {backTo && (
                <Link to={backTo} className="mt-1 rounded-md p-1 text-zinc-500 hover:bg-zinc-100 hover:text-zinc-900" data-testid="back-button">
                  <ArrowLeft className="h-5 w-5" />
                </Link>
              )}
              <div>
                <h1 className="font-cal text-2xl tracking-tight text-zinc-900" data-testid="page-title">{title}</h1>
                {subtitle && <p className="mt-1 text-sm text-zinc-500" data-testid="page-subtitle">{subtitle}</p>}
              </div>
            </div>
            {actions && <div className="flex items-center gap-2">{actions}</div>}
          </header>
          {children}
        </main>
      </div>
      <MobileNav />
    </div>
  );
}
