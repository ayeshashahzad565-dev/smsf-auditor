"use client";

import {
  Bar, BarChart, CartesianGrid, Cell, LabelList, Legend, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis,
  ZAxis,
} from "recharts";
import { moneyCompact, money, titleCase } from "@/lib/format";
import { OUTCOME, OUTCOME_ORDER, SERIES_BLUE, STATUS } from "@/lib/theme";
import type { Summary, Transaction } from "@/lib/types";

const AXIS = { stroke: "#6f6f74", fontSize: 12 };
const GRID = "#26262a";
const tooltipStyle = {
  contentStyle: { background: "#1d1d20", border: "1px solid #3a3a40", borderRadius: 12, fontSize: 12 },
  labelStyle: { color: "#efefef" },
  itemStyle: { color: "#d9d9d9" },
};

export function OutcomesChart({ byModule }: { byModule: Summary["checks"]["by_module"] }) {
  const names = { financial: "Financial (Part A)", compliance: "Compliance (Part B)", anomaly: "Analytics" } as const;
  const data = (["financial", "compliance", "anomaly"] as const).map((m) => ({
    module: names[m],
    ...Object.fromEntries(OUTCOME_ORDER.map((o) => [o, byModule[m]?.[o] ?? 0])),
  }));
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart data={data} layout="vertical" margin={{ left: 0, right: 12, top: 4, bottom: 0 }} barCategoryGap="35%">
        <CartesianGrid horizontal={false} stroke={GRID} />
        <XAxis type="number" allowDecimals={false} tick={AXIS} axisLine={false} tickLine={false} />
        <YAxis type="category" dataKey="module" width={160} tick={{ ...AXIS, fill: "#d9d9d9" }} axisLine={false} tickLine={false} />
        <Tooltip cursor={{ fill: "#ffffff08" }} {...tooltipStyle} />
        <Legend iconType="circle" wrapperStyle={{ fontSize: 12, color: "#d9d9d9" }} />
        {OUTCOME_ORDER.map((o) => (
          <Bar key={o} dataKey={o} name={OUTCOME[o].label} stackId="a" fill={OUTCOME[o].color} stroke="#161618" strokeWidth={2} />
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}

export function AssetMixChart({ mix }: { mix: Record<string, number> }) {
  const total = Object.values(mix).reduce((a, b) => a + b, 0) || 1;
  const data = Object.entries(mix)
    .sort((a, b) => b[1] - a[1])
    .map(([k, v]) => ({ name: titleCase(k), value: v, share: `${Math.round((v / total) * 100)}%` }));
  return (
    <ResponsiveContainer width="100%" height={40 + 36 * data.length}>
      <BarChart data={data} layout="vertical" margin={{ left: 0, right: 48, top: 4, bottom: 0 }} barCategoryGap="30%">
        <CartesianGrid horizontal={false} stroke={GRID} />
        <XAxis type="number" tickFormatter={moneyCompact} tick={AXIS} axisLine={false} tickLine={false} />
        <YAxis type="category" dataKey="name" width={140} tick={{ ...AXIS, fill: "#d9d9d9" }} axisLine={false} tickLine={false} />
        <Tooltip cursor={{ fill: "#ffffff08" }} formatter={(v) => money(Number(v))} {...tooltipStyle} />
        <Bar dataKey="value" name="Reported value" fill={SERIES_BLUE} radius={[0, 6, 6, 0]}>
          <LabelList dataKey="share" position="right" fill="#d9d9d9" fontSize={12} />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Each bank transaction by date and amount; ones the anomaly tests selected are ringed in red. */
export function TransactionsScatter({ transactions, flagged }: { transactions: Transaction[]; flagged: Set<number> }) {
  const points = transactions.map((t) => ({
    x: new Date(`${t.txn_date}T00:00:00`).getTime(), y: t.amount, id: t.id, description: t.description,
    category: t.category, flagged: flagged.has(t.id),
  }));
  const fmtDate = (ms: number) => new Date(ms).toLocaleDateString("en-AU", { month: "short", year: "2-digit" });
  return (
    <div>
    <ResponsiveContainer width="100%" height={320}>
      <ScatterChart margin={{ left: 8, right: 16, top: 8, bottom: 0 }}>
        <CartesianGrid stroke={GRID} />
        <XAxis type="number" dataKey="x" domain={["dataMin", "dataMax"]} scale="time" tickFormatter={fmtDate} tick={AXIS} />
        <YAxis type="number" dataKey="y" tickFormatter={moneyCompact} tick={AXIS} width={64} />
        <ZAxis range={[60, 60]} />
        <Tooltip {...tooltipStyle} cursor={{ strokeDasharray: "3 3" }}
          content={({ payload }) => {
            const p = payload?.[0]?.payload as (typeof points)[number] | undefined;
            if (!p) return null;
            return (
              <div className="rounded-xl border border-line-strong bg-card-2 px-3 py-2 text-xs">
                <div className="text-text">{new Date(p.x).toLocaleDateString("en-AU")} · {money(p.y)}</div>
                <div className="text-soft">{p.description}</div>
                <div className="text-muted">{titleCase(p.category)}{p.flagged ? " · flagged for follow-up" : ""}</div>
              </div>
            );
          }} />
        <Scatter data={points} isAnimationActive={false}>
          {points.map((p) => (
            <Cell key={p.id} fill={p.flagged ? STATUS.critical : "#6b6b70"} stroke="#161618" strokeWidth={2} />
          ))}
        </Scatter>
      </ScatterChart>
    </ResponsiveContainer>
    <div className="mt-2 flex justify-center gap-5 text-xs text-soft">
      <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-neutral" />Not flagged</span>
      <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-critical" />Flagged for follow-up</span>
    </div>
    </div>
  );
}
