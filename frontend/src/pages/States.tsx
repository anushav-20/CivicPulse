import { useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { label } from "../lib/api";
import { useApi } from "../lib/hooks";
import { StatusBadge } from "../components/Layout";
import { Card, Field, Spinner, inputClass } from "../components/ui";

interface StateSummary { state: string; name: string; total: number; enacted: number; enactment_rate: number; by_status: Record<string, number> }
interface Data { states: StateSummary[]; bills: { state: string; id: number; number: string; title: string; status: string }[] }
const STATUSES = ["introduced", "in_committee", "passed_chamber", "passed_legislature", "signed", "vetoed", "failed"];
const COLORS = ["#cbd5e1", "#fbbf24", "#38bdf8", "#818cf8", "#10b981", "#ef4444", "#fca5a5"];

export default function States() {
  const { data: facets } = useApi<{ categories: string[] }>("/api/bills/facets");
  const [category, setCategory] = useState("");
  const { data } = useApi<Data>(`/api/bills/compare-states${category ? `?category=${category}` : ""}`);
  const chart = data?.states.map((s) => ({ state: s.name, ...s.by_status }));

  return (
    <div className="space-y-4">
      <Card>
        <Field label="Policy area">
          <select className={`${inputClass} sm:w-72`} value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">All climate legislation</option>
            {facets?.categories.map((c) => <option key={c} value={c}>{label(c)}</option>)}
          </select>
        </Field>
      </Card>
      {!data ? <Spinner /> : (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            {data.states.map((s) => (
              <Card key={s.state}>
                <p className="text-sm text-slate-500">{s.name}</p>
                <p className="text-2xl font-semibold">{s.total} bills</p>
                <p className="text-sm text-slate-600">{s.enacted} signed into law · {Math.round(s.enactment_rate * 100)}% enactment rate</p>
              </Card>
            ))}
          </div>
          <Card title="Where bills are in the process">
            <ResponsiveContainer width="100%" height={280}>
              <BarChart data={chart}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="state" /><YAxis allowDecimals={false} /><Tooltip /><Legend formatter={(v) => label(String(v))} />
                {STATUSES.map((s, i) => <Bar key={s} dataKey={s} stackId="a" fill={COLORS[i]} />)}
              </BarChart>
            </ResponsiveContainer>
          </Card>
          <div className="grid gap-4 lg:grid-cols-3">
            {data.states.map((s) => (
              <Card key={s.state} title={s.name}>
                <ul className="space-y-2 text-sm">
                  {data.bills.filter((b) => b.state === s.state).map((b) => (
                    <li key={b.id} className="flex items-start justify-between gap-2">
                      <Link to={`/bills/${b.id}`} className="text-indigo-700 hover:underline">{b.number} · {b.title}</Link>
                      <StatusBadge status={b.status} />
                    </li>
                  ))}
                </ul>
              </Card>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
