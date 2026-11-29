import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, tokenStore, type Role } from "./api";

interface User { id: number; email: string; full_name: string; role: Exclude<Role, "public"> }
interface Session {
  user: User | null;
  role: Role;
  ready: boolean;
  signIn: (token: string) => Promise<void>;
  signOut: () => void;
  can: (role: Role) => boolean;
  /** District ids queued for comparison, shared across pages. */
  compare: number[];
  toggleCompare: (id: number) => void;
  setCompare: (ids: number[]) => void;
}

const RANK: Record<Role, number> = { public: 0, researcher: 1, analyst: 2, admin: 3 };
const Ctx = createContext<Session | null>(null);
const MAX_COMPARE = 6;

export function SessionProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const [compare, setCompareState] = useState<number[]>(() => {
    try {
      return JSON.parse(sessionStorage.getItem("civicpulse.compare") ?? "[]");
    } catch {
      return [];
    }
  });

  const load = useCallback(async () => {
    if (!tokenStore.get()) {
      setUser(null);
      setReady(true);
      return;
    }
    try {
      setUser(await api<User>("/api/auth/me"));
    } catch {
      tokenStore.clear();
      setUser(null);
    }
    setReady(true);
  }, []);

  useEffect(() => {
    load();
    const off = () => setUser(null);
    window.addEventListener("civicpulse:logout", off);
    return () => window.removeEventListener("civicpulse:logout", off);
  }, [load]);

  const setCompare = (ids: number[]) => {
    const next = ids.slice(0, MAX_COMPARE);
    setCompareState(next);
    try {
      sessionStorage.setItem("civicpulse.compare", JSON.stringify(next));
    } catch {
      /* storage unavailable: keep in memory */
    }
  };

  const role: Role = user?.role ?? "public";
  return (
    <Ctx.Provider
      value={{
        user, role, ready,
        signIn: async (t) => { tokenStore.set(t); await load(); },
        signOut: () => { tokenStore.clear(); setUser(null); },
        can: (r) => RANK[role] >= RANK[r],
        compare,
        toggleCompare: (id) => setCompare(compare.includes(id) ? compare.filter((x) => x !== id) : [...compare, id]),
        setCompare,
      }}
    >
      {children}
    </Ctx.Provider>
  );
}

export function useSession() {
  const s = useContext(Ctx);
  if (!s) throw new Error("useSession outside SessionProvider");
  return s;
}
