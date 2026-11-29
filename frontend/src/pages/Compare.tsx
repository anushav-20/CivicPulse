import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { schemeTableau10 } from "d3-scale-chromatic";
import { download, fmt, label, post, type Metric } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useSession } from "../lib/session";
import { Alert, Button, Card, Empty, Field, inputClass } from "../components/ui";

interface Row { district_id: number; code: string; name: string; metric: string; category: string; value: number; unit: string; tier: string }
interface Point { district_id: number; code: string; year: number; value: number }

export default function Compare() {
  const { compare, toggleCompare, can } = useSession();
  const { data: metrics } = useApi<Metric[]>("/api/metrics");
  const [metric, setMetric] = useState("ev_registrations");
  const [range, setRange] = useState<[number, number]>([2016, 2025]);
  const ids = compare.join(",");
  const table = useApi<Row[]>(compare.length ? `/api/districts/compare/table?district_ids=${ids}` : null, [ids]);
  const trend = useApi<Point[]>(compare.length ? `/api/districts/compare/trend?district_ids=${ids}&metric=${metric}&start=${range[0]}&end=${range[1]}` : null, [ids]);
  const [name, setName] = useState("");
  const [msg, setMsg] = useState<{ kind: "success" | "error"; text: string } | null>(null);

  const codes = useMemo(() => [...new Set((table.data ?? []).map((r) => r.code))], [table.data]);
  const series = useMemo(() => {
    const m = new Map<number, Record<string, number>>();
    for (const p of trend.data ?? []) m.set(p.year, { ...(m.get(p.year) ?? { year: p.year }), [p.code]: p.value });
    return [...m.values()];
  }, [trend.data]);
  const allMetrics = useMemo(() => [...new Set((table.data ?? []).map((r) => r.metric))], [table.data]);
  const cell = (code: string, m: string) => table.data?.find((r) => r.code === code && r.metric === m);
  const unit = metrics?.find((m) => m.metric === metric)?.unit;

  async function save() {
    try {
      await post("/api/me/comparisons", { name, district_ids: compare, metric });
      setMsg({ kind: "success", text: "Saved to your dashboard." });
      setName("");
    } catch (e) {
      setMsg({ kind: "error", text: (e as Error).message });
    }
  }

  if (!compare.length) {
    return <Card><Empty>No districts selected. Open the <Link className="text-indigo-700 underline" to="/">District Explorer</Link> and choose “Add to compare”.</Empty></Card>;
  }

  return (
    <div className="space-y-4">
      <Card title={`Comparing ${compare.length} districts`} actions={
        <Button variant="secondary" onClick={() => download(`/api/reports/districts.csv?district_ids=${ids}`, "civicpulse-comparison.csv")}>Download report (CSV)</Button>
      }>
        <div className="flex flex-wrap gap-2">
          {codes.map((c) => {
            const id = table.data!.find((r) => r.code === c)!.district_id;
            return <button key={c} onClick={() => toggleCompare(id)} className="rounded-full bg-indigo-50 px-3 py-1 text-sm text-indigo-800 hover:bg-indigo-100" aria-label={`Remove ${c}`}>{c} ✕</button>;
          })}
        </div>
      </Card>

      <Card title="Historical trend">
        <div className="mb-3 grid gap-3 sm:grid-cols-3">
          <Field label="Statistic">
            <select className={inputClass} value={metric} onChange={(e) => setMetric(e.target.value)}>
              {metrics?.map((m) => <option key={m.metric} value={m.metric}>{label(m.metric)}</option>)}
            </select>
          </Field>
          <Field label="From">
            <select className={inputClass} value={range[0]} onChange={(e) => setRange([Number(e.target.value), range[1]])}>
              {Array.from({ length: 10 }, (_, i) => 2016 + i).map((y) => <option key={y}>{y}</option>)}
            </select>
          </Field>
          <Field label="To">
            <select className={inputClass} value={range[1]} onChange={(e) => setRange([range[0], Number(e.target.value)])}>
              {Array.from({ length: 10 }, (_, i) => 2016 + i).map((y) => <option key={y}>{y}</option>)}
            </select>
          </Field>
        </div>
        {series.length ? (
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={series}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="year" /><YAxis tickFormatter={(v) => fmt(v)} width={64} />
              <Tooltip formatter={(v: number) => `${fmt(v)} ${unit ?? ""}`} /><Legend />
              {codes.map((c, i) => <Line key={c} dataKey={c} stroke={schemeTableau10[i]} strokeWidth={2} dot={false} />)}
            </LineChart>
          </ResponsiveContainer>
        ) : <Empty>No data for this statistic (it may be advanced-tier).</Empty>}
      </Card>

      <Card title={`${label(metric)} – latest`}>
        <ResponsiveContainer width="100%" height={220}>
          <BarChart data={(table.data ?? []).filter((r) => r.metric === metric)}>
            <XAxis dataKey="code" /><YAxis tickFormatter={(v) => fmt(v)} width={64} />
            <Tooltip formatter={(v: number) => fmt(v)} />
            <Bar dataKey="value" fill="#4338ca" radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </Card>

      <Card title="All statistics">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[560px] text-sm">
            <thead><tr className="border-b text-left text-slate-500"><th className="py-2">Statistic</th>{codes.map((c) => <th key={c} className="text-right">{c}</th>)}</tr></thead>
            <tbody>
              {allMetrics.map((m) => (
                <tr key={m} className="border-b border-slate-100">
                  <th scope="row" className="py-1.5 text-left font-normal">{label(m)}</th>
                  {codes.map((c) => <td key={c} className="text-right tabular-nums">{fmt(cell(c, m)?.value)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {can("researcher") ? (
        <Card title="Save this comparison">
          <div className="flex flex-col gap-2 sm:flex-row">
            <input className={inputClass} value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. EV adoption – Front Range" aria-label="Comparison name" />
            <Button disabled={!name.trim()} onClick={save}>Save</Button>
          </div>
          {msg && <div className="mt-2"><Alert kind={msg.kind}>{msg.text}</Alert></div>}
        </Card>
      ) : <Alert kind="info"><Link to="/login" className="underline">Sign in</Link> as a researcher to save comparisons.</Alert>}
    </div>
  );
}
