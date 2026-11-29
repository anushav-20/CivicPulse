import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api, download, label, post, type BillRow } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useSession } from "../lib/session";
import { StatusBadge } from "../components/Layout";
import { Alert, Button, Card, Empty, Field, Spinner, inputClass } from "../components/ui";

interface Facets { categories: string[]; statuses: string[]; states: { code: string; name: string }[] }
const PAGE = 20;

export default function Bills() {
  const [params, setParams] = useSearchParams();
  const { data: facets } = useApi<Facets>("/api/bills/facets");
  const [q, setQ] = useState(params.get("q") ?? "");
  const page = Number(params.get("page") ?? 0);
  const query = new URLSearchParams(params);
  query.delete("page");
  query.set("limit", String(PAGE));
  query.set("offset", String(page * PAGE));
  const { data, loading } = useApi<{ total: number; results: BillRow[] }>(`/api/bills?${query}`);

  const setFilter = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value); else next.delete(key);
    next.delete("page");
    setParams(next);
  };

  return (
    <div className="space-y-4">
      <Card>
        <form onSubmit={(e) => { e.preventDefault(); setFilter("q", q); }} className="grid gap-3 md:grid-cols-6">
          <div className="md:col-span-2">
            <Field label="Search title, number or summary">
              <input type="search" className={inputClass} value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. solar, HB 112" />
            </Field>
          </div>
          <Field label="State">
            <select className={inputClass} value={params.get("state") ?? ""} onChange={(e) => setFilter("state", e.target.value)}>
              <option value="">All</option>{facets?.states.map((s) => <option key={s.code} value={s.code}>{s.name}</option>)}
            </select>
          </Field>
          <Field label="Category">
            <select className={inputClass} value={params.get("category") ?? ""} onChange={(e) => setFilter("category", e.target.value)}>
              <option value="">All</option>{facets?.categories.map((c) => <option key={c} value={c}>{label(c)}</option>)}
            </select>
          </Field>
          <Field label="Status">
            <select className={inputClass} value={params.get("status") ?? ""} onChange={(e) => setFilter("status", e.target.value)}>
              <option value="">All</option>{facets?.statuses.map((s) => <option key={s} value={s}>{label(s)}</option>)}
            </select>
          </Field>
          <Field label="Introduced after">
            <input type="date" className={inputClass} value={params.get("start") ?? ""} onChange={(e) => setFilter("start", e.target.value)} />
          </Field>
          <div className="flex gap-2 md:col-span-6">
            <Button type="submit">Search</Button>
            <Button type="button" variant="secondary" onClick={() => { setQ(""); setParams(new URLSearchParams()); }}>Clear</Button>
            <Button type="button" variant="secondary" className="ml-auto"
              onClick={() => download(`/api/reports/bills.csv?${new URLSearchParams([...params].filter(([k]) => k !== "page"))}`, "civicpulse-bills.csv")}>
              Export CSV
            </Button>
          </div>
        </form>
      </Card>

      <Card title={data ? `${data.total} bills` : "Bills"}>
        {loading && !data ? <Spinner /> : data?.results.length ? (
          <>
            <ul className="divide-y divide-slate-100">
              {data.results.map((b) => (
                <li key={b.id} className="flex flex-col gap-1 py-3 sm:flex-row sm:items-center">
                  <div className="flex-1">
                    <Link to={`/bills/${b.id}`} className="font-medium text-indigo-700 hover:underline">{b.state} {b.number} · {b.title}</Link>
                    <p className="text-xs text-slate-500">{label(b.category)} · introduced {b.introduced_on} · {b.sponsors}</p>
                  </div>
                  <StatusBadge status={b.status} />
                </li>
              ))}
            </ul>
            <nav aria-label="Pagination" className="mt-3 flex items-center justify-between text-sm">
              <Button variant="secondary" disabled={page === 0} onClick={() => setFilter("page", String(page - 1))}>Previous</Button>
              <span>Page {page + 1} of {Math.max(1, Math.ceil(data.total / PAGE))}</span>
              <Button variant="secondary" disabled={(page + 1) * PAGE >= data.total} onClick={() => { const n = new URLSearchParams(params); n.set("page", String(page + 1)); setParams(n); }}>Next</Button>
            </nav>
          </>
        ) : <Empty>No bills match these filters.</Empty>}
      </Card>
    </div>
  );
}

interface BillDetailData {
  id: number; state: string; state_name: string; number: string; title: string; summary: string; category: string; status: string;
  session_year: number; introduced_on: string; tracked: boolean;
  sponsors: { id: number; name: string; party: string; district: string; is_primary: boolean }[];
  timeline: { action_date: string; description: string; status: string }[];
  votes: { id: number; vote_date: string; chamber: string; motion: string; yes: number; no: number; passed: boolean;
           records: { name: string; party: string; position: string }[] }[];
}

export function BillDetail() {
  const { id } = useParams();
  const { can } = useSession();
  const { data, reload } = useApi<BillDetailData>(`/api/bills/${id}`);
  const [error, setError] = useState<string | null>(null);
  if (!data) return <Spinner />;

  async function toggleTrack() {
    setError(null);
    try {
      if (data!.tracked) await api(`/api/bills/${id}/track`, { method: "DELETE" });
      else await post(`/api/bills/${id}/track`);
      reload();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_340px]">
      <div className="space-y-4">
        <Card title={`${data.state} ${data.number}: ${data.title}`} actions={<StatusBadge status={data.status} />}>
          <p className="text-sm text-slate-700">{data.summary}</p>
          <p className="mt-2 text-xs text-slate-500">{data.state_name} · {data.session_year} session · {label(data.category)} · introduced {data.introduced_on}</p>
          <div className="mt-3">
            {can("researcher")
              ? <Button variant={data.tracked ? "secondary" : "primary"} onClick={toggleTrack}>{data.tracked ? "Stop tracking" : "Track this bill"}</Button>
              : <Link to="/login" className="text-sm text-indigo-700 underline">Sign in to track this bill and get updates</Link>}
            {error && <div className="mt-2"><Alert>{error}</Alert></div>}
          </div>
        </Card>
        <Card title="Timeline">
          <ol className="relative ml-2 border-l-2 border-indigo-100">
            {data.timeline.map((t, i) => (
              <li key={i} className="mb-3 ml-4">
                <span className="absolute -left-[7px] mt-1.5 h-3 w-3 rounded-full bg-indigo-600" aria-hidden />
                <time className="text-xs text-slate-500">{t.action_date}</time>
                <p className="text-sm">{t.description}</p>
              </li>
            ))}
          </ol>
        </Card>
        <Card title="Voting record">
          {data.votes.length ? data.votes.map((v) => (
            <details key={v.id} className="mb-2 rounded-lg border border-slate-200 p-3" open={data.votes.length === 1}>
              <summary className="cursor-pointer text-sm font-medium">
                {v.chamber} · {v.motion} · {v.vote_date} — <span className={v.passed ? "text-emerald-700" : "text-red-700"}>{v.yes}–{v.no} {v.passed ? "passed" : "failed"}</span>
              </summary>
              <ul className="mt-2 grid gap-1 text-sm sm:grid-cols-2">
                {v.records.map((r) => (
                  <li key={r.name} className="flex justify-between"><span>{r.name} ({r.party[0]})</span>
                    <span className={r.position === "yes" ? "text-emerald-700" : r.position === "no" ? "text-red-700" : "text-slate-500"}>{r.position}</span></li>
                ))}
              </ul>
            </details>
          )) : <Empty>No floor votes recorded yet.</Empty>}
        </Card>
      </div>
      <Card title="Sponsors">
        <ul className="space-y-2 text-sm">
          {data.sponsors.map((s) => (
            <li key={s.id}><span className="font-medium">{s.name}</span> ({s.party}) · {s.district}{s.is_primary && <span className="ml-1 rounded bg-indigo-50 px-1 text-xs text-indigo-800">primary</span>}</li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
