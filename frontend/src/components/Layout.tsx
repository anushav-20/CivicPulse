import { Link, NavLink, Outlet } from "react-router-dom";
import { useSession } from "../lib/session";

export default function Layout() {
  const { user, role, signOut, compare } = useSession();
  const nav = [
    { to: "/", label: "District Explorer" },
    { to: "/compare", label: `Compare${compare.length ? ` (${compare.length})` : ""}` },
    { to: "/bills", label: "Bills" },
    { to: "/states", label: "Compare States" },
    ...(user ? [{ to: "/dashboard", label: "My Dashboard" }] : []),
  ];
  return (
    <div className="min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-[2000] focus:bg-white focus:p-2">Skip to content</a>
      <header className="sticky top-0 z-[1000] border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center gap-3 px-4 py-2">
          <Link to="/" className="flex items-center gap-2 font-bold text-indigo-800">
            <img src="/favicon.svg" alt="" className="h-7 w-7" /> CivicPulse
          </Link>
          <div className="ml-auto flex items-center gap-2 text-sm">
            {user ? (
              <>
                <span className="hidden text-slate-600 sm:inline">{user.full_name} · <span className="capitalize">{role}</span></span>
                <button onClick={signOut} className="rounded-lg px-3 py-2 text-slate-600 hover:bg-slate-100">Sign out</button>
              </>
            ) : (
              <Link to="/login" className="rounded-lg bg-indigo-700 px-3 py-2 font-medium text-white hover:bg-indigo-800">Sign in</Link>
            )}
          </div>
        </div>
        <nav aria-label="Main" className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-2 pb-1">
          {nav.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === "/"}
              className={({ isActive }) => `whitespace-nowrap rounded-lg px-3 py-2 text-sm font-medium ${isActive ? "bg-indigo-50 text-indigo-800" : "text-slate-600 hover:bg-slate-100"}`}>
              {n.label}
            </NavLink>
          ))}
        </nav>
      </header>
      <main id="main" className="mx-auto max-w-7xl px-3 py-4 sm:px-4"><Outlet /></main>
      <footer className="mx-auto max-w-7xl px-4 pb-6 text-xs text-slate-500">
        Sample data for demonstration: district boundaries are simplified and legislators, bills and votes are fictional.
      </footer>
    </div>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const style: Record<string, string> = {
    introduced: "bg-slate-100 text-slate-700", in_committee: "bg-amber-100 text-amber-800",
    passed_chamber: "bg-sky-100 text-sky-800", passed_legislature: "bg-indigo-100 text-indigo-800",
    signed: "bg-emerald-100 text-emerald-800", vetoed: "bg-red-100 text-red-800", failed: "bg-red-50 text-red-700",
  };
  return <span className={`whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ${style[status] ?? "bg-slate-100"}`}>{status.replace(/_/g, " ")}</span>;
}
