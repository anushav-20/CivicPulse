import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { GeoJSON, MapContainer, TileLayer } from "react-leaflet";
import type { Feature, FeatureCollection, Geometry } from "geojson";
import type { Layer, PathOptions } from "leaflet";
import { scaleQuantize } from "d3-scale";
import { schemeBlues } from "d3-scale-chromatic";
import "leaflet/dist/leaflet.css";
import { fmt, label, type Metric, type Stat } from "../lib/api";
import { useApi } from "../lib/hooks";
import { useSession } from "../lib/session";
import { StatusBadge } from "../components/Layout";
import { Button, Card, Empty, Field, Spinner, inputClass } from "../components/ui";

interface Props { id: number; code: string; name: string; state: string; value: number | null; unit: string | null; legislator: string; party: string }
type FC = FeatureCollection<Geometry, Props>;
interface Detail {
  id: number; code: string; name: string; state_name: string; legislator: string; party: string; year: number;
  statistics: Stat[]; sponsored_bills: { id: number; number: string; title: string; status: string }[]; advanced_access: boolean;
}

export default function Explorer() {
  const { data: metrics } = useApi<Metric[]>("/api/metrics");
  const [metric, setMetric] = useState("population");
  const [year, setYear] = useState(2025);
  const [state, setState] = useState("");
  const [selected, setSelected] = useState<number | null>(null);
  const { data: geo, loading } = useApi<FC>(`/api/districts/geojson?metric=${metric}&year=${year}${state ? `&state=${state}` : ""}`);
  const meta = metrics?.find((m) => m.metric === metric);

  const color = useMemo(() => {
    const vals = (geo?.features ?? []).map((f) => f.properties.value).filter((v): v is number => v != null);
    return scaleQuantize<string>().domain([Math.min(...vals), Math.max(...vals)]).range(schemeBlues[6]);
  }, [geo]);

  const style = (f?: Feature<Geometry, Props>): PathOptions => ({
    fillColor: f?.properties.value != null ? color(f.properties.value) : "#e2e8f0",
    fillOpacity: 0.8,
    color: f?.properties.id === selected ? "#111827" : "#ffffff",
    weight: f?.properties.id === selected ? 3 : 1.5,
  });

  const onEach = (f: Feature<Geometry, Props>, layer: Layer) => {
    layer.bindTooltip(`${f.properties.name}<br/>${fmt(f.properties.value)} ${f.properties.unit ?? ""}`);
    layer.on("click", () => setSelected(f.properties.id));
  };

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_380px]">
      <div className="space-y-3">
        <Card>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Statistic">
              <select className={inputClass} value={metric} onChange={(e) => setMetric(e.target.value)}>
                {metrics?.map((m) => <option key={m.metric} value={m.metric}>{label(m.metric)}{m.tier === "advanced" ? " (advanced)" : ""}</option>)}
              </select>
            </Field>
            <Field label="Year">
              <select className={inputClass} value={year} onChange={(e) => setYear(Number(e.target.value))}>
                {Array.from({ length: 10 }, (_, i) => 2025 - i).map((y) => <option key={y}>{y}</option>)}
              </select>
            </Field>
            <Field label="State">
              <select className={inputClass} value={state} onChange={(e) => setState(e.target.value)}>
                <option value="">All states</option>
                <option value="CO">Colorado</option><option value="NM">New Mexico</option><option value="WY">Wyoming</option>
              </select>
            </Field>
          </div>
        </Card>
        <div className="relative h-[55vh] min-h-80 overflow-hidden rounded-xl border border-slate-200 shadow-sm">
          <MapContainer center={[38.5, -106.5]} zoom={5} className="h-full w-full">
            <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
            {/* key forces a re-render when the data or selection changes */}
            {geo && <GeoJSON key={`${metric}-${year}-${state}-${selected}`} data={geo} style={style} onEachFeature={onEach} />}
          </MapContainer>
          {meta && geo && (
            <div className="absolute bottom-3 left-3 z-[500] rounded-lg bg-white/95 p-2 text-xs shadow">
              <div className="mb-1 font-medium">{label(metric)} ({meta.unit})</div>
              <div className="flex">{schemeBlues[6].map((c) => <span key={c} className="h-2 w-6" style={{ background: c }} />)}</div>
              <div className="mt-1 flex justify-between gap-6"><span>{fmt(color.domain()[0])}</span><span>{fmt(color.domain()[1])}</span></div>
            </div>
          )}
        </div>
        <Card title="Districts">
          {loading ? <Spinner /> : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead><tr className="text-left text-slate-500"><th className="py-1">District</th><th>Representative</th><th className="text-right">{label(metric)}</th></tr></thead>
                <tbody>
                  {[...(geo?.features ?? [])].sort((a, b) => (b.properties.value ?? 0) - (a.properties.value ?? 0)).map((f) => (
                    <tr key={f.properties.id} className={`border-t border-slate-100 ${selected === f.properties.id ? "bg-indigo-50" : ""}`}>
                      <td className="py-1"><button className="text-left text-indigo-700 underline-offset-2 hover:underline" onClick={() => setSelected(f.properties.id)}>{f.properties.code}</button></td>
                      <td>{f.properties.legislator} <span className="text-slate-500">({f.properties.party[0]})</span></td>
                      <td className="text-right tabular-nums">{fmt(f.properties.value)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>
      <aside>{selected ? <DistrictPanel id={selected} year={year} /> : <Card><Empty>Select a district on the map or in the table.</Empty></Card>}</aside>
    </div>
  );
}

function DistrictPanel({ id, year }: { id: number; year: number }) {
  const { data } = useApi<Detail>(`/api/districts/${id}?year=${year}`);
  const { compare, toggleCompare } = useSession();
  if (!data) return <Card><Spinner /></Card>;
  const groups = data.statistics.reduce<Record<string, Stat[]>>((acc, s) => ((acc[s.category] ??= []).push(s), acc), {});
  const queued = compare.includes(id);
  return (
    <div className="space-y-3 lg:sticky lg:top-28">
      <Card title={data.name} actions={<Button variant={queued ? "secondary" : "primary"} onClick={() => toggleCompare(id)}>{queued ? "Remove from compare" : "Add to compare"}</Button>}>
        <p className="mb-3 text-sm text-slate-600">{data.code} · Representative {data.legislator} ({data.party})</p>
        {Object.entries(groups).map(([cat, stats]) => (
          <div key={cat} className="mb-3">
            <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{cat}</h3>
            <dl className="divide-y divide-slate-100 text-sm">
              {stats.map((s) => (
                <div key={s.metric} className="flex justify-between gap-2 py-1">
                  <dt className="text-slate-600">{label(s.metric)}{s.tier === "advanced" && <span className="ml-1 rounded bg-amber-100 px-1 text-[10px] text-amber-800">advanced</span>}</dt>
                  <dd className="text-right tabular-nums font-medium">{fmt(s.value)} <span className="text-xs text-slate-500">{s.unit}{s.year !== year ? ` (${s.year})` : ""}</span></dd>
                </div>
              ))}
            </dl>
          </div>
        ))}
        {!data.advanced_access && <p className="text-xs text-slate-500">Policy analysts also see energy burden, flood risk, emissions and turnout data.</p>}
        {compare.length > 1 && <Link to="/compare" className="mt-2 inline-block text-sm text-indigo-700 underline">Compare {compare.length} districts →</Link>}
      </Card>
      <Card title="Bills sponsored by this district's representative">
        {data.sponsored_bills.length ? (
          <ul className="space-y-2 text-sm">
            {data.sponsored_bills.map((b) => (
              <li key={b.id} className="flex items-start justify-between gap-2">
                <Link to={`/bills/${b.id}`} className="text-indigo-700 hover:underline">{b.number} · {b.title}</Link>
                <StatusBadge status={b.status} />
              </li>
            ))}
          </ul>
        ) : <Empty>No sponsored bills.</Empty>}
      </Card>
    </div>
  );
}
