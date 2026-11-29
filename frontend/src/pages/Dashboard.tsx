import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, ApiError, fmt, label, post } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useSession } from "../lib/session";
import { StatusBadge } from "../components/Layout";
import { Alert, Button, Card, Empty, Field, inputClass } from "../components/ui";

/** One dashboard whose sections depend on the signed-in user's role. */
export default function Dashboard() {
  const { user, can } = useSession();
  if (!user) return <Navigate to="/login" replace />;
  return (
    <div className="space-y-4">
      <h1 className="text-lg font-semibold">Welcome, {user.full_name} <span className="text-sm font-normal capitalize text-slate-500">· {user.role}</span></h1>
      <div className="grid gap-4 lg:grid-cols-2">
        <TrackedBills />
        <SavedComparisons />
      </div>
      {can("analyst") && <AdvancedData />}
      {can("admin") && <AdminPanel />}
    </div>
  );
}

function TrackedBills() {
  const { data, reload } = useApi<{ id: number; state: string; number: string; title: string; status: string; new_updates: number; latest_action: string }[]>("/api/me/tracked");
  const seen = async (id: number) => { await post(`/api/me/tracked/${id}/seen`); reload(); };
  return (
    <Card title="Tracked bills">
      {data?.length ? (
        <ul className="divide-y divide-slate-100 text-sm">
          {data.map((b) => (
            <li key={b.id} className="py-2">
              <div className="flex items-start justify-between gap-2">
                <Link to={`/bills/${b.id}`} className="font-medium text-indigo-700 hover:underline" onClick={() => seen(b.id)}>{b.state} {b.number} · {b.title}</Link>
                <StatusBadge status={b.status} />
              </div>
              <p className="text-xs text-slate-500">
                {b.new_updates > 0 && <span className="mr-1 rounded-full bg-indigo-600 px-2 py-0.5 text-white">{b.new_updates} new</span>}
                {b.latest_action}
              </p>
            </li>
          ))}
        </ul>
      ) : <Empty>Track bills from the <Link className="text-indigo-700 underline" to="/bills">bill search</Link> to get updates here.</Empty>}
    </Card>
  );
}

function SavedComparisons() {
  const { setCompare } = useSession();
  const navigate = useNavigate();
  const { data, reload } = useApi<{ id: number; name: string; district_ids: number[]; metric: string; created_at: string }[]>("/api/me/comparisons");
  return (
    <Card title="Saved comparisons">
      {data?.length ? (
        <ul className="divide-y divide-slate-100 text-sm">
          {data.map((c) => (
            <li key={c.id} className="flex items-center gap-2 py-2">
              <button className="flex-1 text-left text-indigo-700 hover:underline" onClick={() => { setCompare(c.district_ids); navigate("/compare"); }}>
                {c.name} <span className="text-slate-500">· {c.district_ids.length} districts · {label(c.metric)}</span>
              </button>
              <Button variant="secondary" onClick={async () => { await api(`/api/me/comparisons/${c.id}`, { method: "DELETE" }); reload(); }}>Delete</Button>
            </li>
          ))}
        </ul>
      ) : <Empty>Save a comparison from the Compare page.</Empty>}
    </Card>
  );
}

const ADVANCED = ["energy_burden_pct", "flood_risk_score", "emissions_per_capita", "voter_turnout_pct"];

function AdvancedData() {
  const [metric, setMetric] = useState(ADVANCED[0]);
  const { data } = useApi<{ id: number; code: string; name: string; value: number; unit: string; income: number; population: number }[]>(`/api/advanced/rankings?metric=${metric}`);
  return (
    <Card title="Advanced datasets (policy analysts)" actions={
      <select aria-label="Advanced statistic" className={`${inputClass} w-56`} value={metric} onChange={(e) => setMetric(e.target.value)}>
        {ADVANCED.map((m) => <option key={m} value={m}>{label(m)}</option>)}
      </select>
    }>
      <div className="grid gap-4 lg:grid-cols-2">
        <ResponsiveContainer width="100%" height={320}>
          <BarChart data={data?.slice(0, 10) ?? []} layout="vertical" margin={{ left: 20 }}>
            <XAxis type="number" /><YAxis type="category" dataKey="code" width={80} tick={{ fontSize: 11 }} />
            <Tooltip formatter={(v: number) => fmt(v)} /><Bar dataKey="value" fill="#b45309" />
          </BarChart>
        </ResponsiveContainer>
        <div className="max-h-80 overflow-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-white text-left text-slate-500"><tr><th>District</th><th className="text-right">{label(metric)}</th><th className="text-right">Median income</th></tr></thead>
            <tbody>{data?.map((r) => (
              <tr key={r.id} className="border-t border-slate-100"><td className="py-1">{r.code}</td><td className="text-right tabular-nums">{fmt(r.value)} {r.unit}</td><td className="text-right tabular-nums">${fmt(r.income)}</td></tr>
            ))}</tbody>
          </table>
        </div>
      </div>
    </Card>
  );
}

function AdminPanel() {
  const imports = useApi<{ id: number; dataset_type: string; filename: string; rows_imported: number; created_at: string; imported_by: string }[]>("/api/admin/imports");
  const users = useApi<{ id: number; email: string; full_name: string; role: string; active: boolean }[]>("/api/admin/users");
  const audit = useApi<{ id: number; action: string; entity: string; actor: string | null; created_at: string }[]>("/api/admin/audit");
  const { user } = useSession();
  const [type, setType] = useState("district_stats");
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<{ kind: "success" | "error"; lines: string[] } | null>(null);

  async function submit(e: FormEvent, dry: boolean) {
    e.preventDefault();
    const fd = new FormData();
    fd.append("dataset_type", type);
    fd.append("dry_run", String(dry));
    fd.append("file", file!);
    try {
      const r = await api<{ valid_rows?: number; errors?: string[]; rows_imported?: number }>("/api/admin/imports", { method: "POST", body: fd });
      if (dry) setResult({ kind: r.errors?.length ? "error" : "success", lines: [`${r.valid_rows} valid rows`, ...(r.errors ?? [])] });
      else { setResult({ kind: "success", lines: [`Imported ${r.rows_imported} rows.`] }); imports.reload(); audit.reload(); }
    } catch (err) {
      const ae = err as ApiError;
      setResult({ kind: "error", lines: ae.details?.length ? ae.details : [ae.message] });
    }
  }

  async function update(id: number, change: { role?: string; active?: boolean }) {
    await api(`/api/admin/users/${id}`, { method: "PATCH", body: JSON.stringify(change) });
    users.reload();
    audit.reload();
  }

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="Import data (CSV)">
        <form onSubmit={(e) => submit(e, false)} className="space-y-3">
          <Field label="Dataset type">
            <select className={inputClass} value={type} onChange={(e) => setType(e.target.value)}>
              <option value="district_stats">District statistics</option><option value="bills">Bills</option>
            </select>
          </Field>
          <Field label="CSV file" hint={type === "district_stats"
            ? "Columns: district_code, year, category, metric, value, unit, [tier]"
            : "Columns: state, number, title, summary, category, status, session_year, introduced_on (YYYY-MM-DD)"}>
            <input required type="file" accept=".csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="block text-sm" />
          </Field>
          <div className="flex gap-2">
            <Button type="button" variant="secondary" disabled={!file} onClick={(e) => submit(e as unknown as FormEvent, true)}>Validate only</Button>
            <Button type="submit" disabled={!file}>Import</Button>
          </div>
          {result && <Alert kind={result.kind}><ul className="list-disc pl-4">{result.lines.map((l) => <li key={l}>{l}</li>)}</ul></Alert>}
        </form>
        <h3 className="mb-1 mt-4 text-sm font-semibold">Update history</h3>
        <ul className="space-y-1 text-xs text-slate-600">
          {imports.data?.map((i) => <li key={i.id}>{new Date(i.created_at).toLocaleString()} · {i.filename} · {i.rows_imported} {label(i.dataset_type).toLowerCase()} rows · {i.imported_by}</li>)}
          {!imports.data?.length && <li>No imports yet.</li>}
        </ul>
      </Card>
      <Card title="Users">
        <ul className="divide-y divide-slate-100 text-sm">
          {users.data?.map((u) => (
            <li key={u.id} className="flex flex-wrap items-center gap-2 py-2">
              <div className="min-w-0 flex-1"><p className={u.active ? "" : "text-slate-400 line-through"}>{u.full_name}</p><p className="truncate text-xs text-slate-500">{u.email}</p></div>
              {u.id === user?.id ? <span className="text-xs text-slate-500">you</span> : (
                <>
                  <select aria-label={`Role for ${u.full_name}`} className={`${inputClass} w-32`} value={u.role} onChange={(e) => update(u.id, { role: e.target.value })}>
                    {["researcher", "analyst", "admin"].map((r) => <option key={r}>{r}</option>)}
                  </select>
                  <Button variant="secondary" onClick={() => update(u.id, { active: !u.active })}>{u.active ? "Deactivate" : "Reactivate"}</Button>
                </>
              )}
            </li>
          ))}
        </ul>
        <h3 className="mb-1 mt-4 text-sm font-semibold">Audit log</h3>
        <ul className="max-h-48 space-y-1 overflow-auto text-xs text-slate-600">
          {audit.data?.slice(0, 40).map((a) => <li key={a.id}>{new Date(a.created_at).toLocaleString()} · {a.actor ?? "system"} {a.action} {a.entity}</li>)}
        </ul>
      </Card>
    </div>
  );
}
