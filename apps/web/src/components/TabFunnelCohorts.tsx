"use client";

import React, { useMemo } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { FunnelCohortsPayload } from "@/types/marginlens";
import { fmtInt, fmtPct, fmtUsd } from "@/lib/format";

interface Props {
  data: FunnelCohortsPayload;
}

export function TabFunnelCohorts({ data }: Props) {
  const { rees46_funnel, thelook_cohorts } = data;
  const s = rees46_funnel.summary;

  const funnelStages = useMemo(
    () => [
      { stage: "Human Store Visits", count: s.total_sessions, pct: 100.0, accent: false },
      {
        stage: "Viewed a Product",
        count: s.view_sessions,
        pct: (s.view_sessions / s.total_sessions) * 100,
        accent: false,
      },
      {
        stage: "Added to Cart",
        count: s.cart_after_view_sessions,
        pct: (s.cart_after_view_sessions / s.total_sessions) * 100,
        accent: false,
      },
      {
        stage: "Bought After Cart",
        count: s.purchase_after_cart_sessions,
        pct: (s.purchase_after_cart_sessions / s.total_sessions) * 100,
        accent: false,
      },
      {
        stage: "1-Click Instant Buy (Skipped Cart)",
        count: s.express_purchase_sessions,
        pct: (s.express_purchase_sessions / s.total_sessions) * 100,
        accent: true,
      },
    ],
    [s]
  );

  const cohortMatrixRows = useMemo(() => {
    const byMonth = new Map<string, { cohortUsers: number; cells: Record<number, number> }>();
    for (const c of thelook_cohorts.heatmap_cells) {
      if (!byMonth.has(c.cohort_month)) {
        byMonth.set(c.cohort_month, { cohortUsers: c.cohort_users, cells: {} });
      }
      const entry = byMonth.get(c.cohort_month)!;
      entry.cells[c.month_offset] = c.retention_pct;
    }
    return Array.from(byMonth.entries()).map(([month, info]) => ({
      month,
      cohortUsers: info.cohortUsers,
      cells: info.cells,
    }));
  }, [thelook_cohorts.heatmap_cells]);

  function heatCellClass(pct: number | undefined, offset: number): string {
    if (pct === undefined) return "bg-slate-50 text-slate-400";
    if (offset === 0) return "bg-[#0F172A] text-white";
    if (pct >= 6) return "bg-emerald-100 text-emerald-900";
    if (pct >= 3) return "bg-emerald-50 text-emerald-800";
    if (pct >= 1.5) return "bg-slate-100 text-[#0F172A]";
    return "bg-white text-slate-600";
  }

  return (
    <div className="space-y-8">
      {/* Flush 4-Metric Funnel Summary Strip */}
      <div className="grid grid-cols-1 gap-6 border-b border-slate-200 pb-7 sm:grid-cols-2 lg:grid-cols-4 lg:gap-0 lg:divide-x lg:divide-slate-200">
        <div className="lg:pr-6">
          <div className="text-xs font-medium text-slate-500">Human Store Visits</div>
          <div className="mt-1.5 font-mono text-[26px] font-semibold text-[#0F172A] tabular-nums">
            {fmtInt(s.total_sessions)}
          </div>
          <div className="mt-1 text-xs text-slate-500">Automated bots stripped out</div>
        </div>
        <div className="lg:px-6">
          <div className="text-xs font-medium text-slate-500">View → Add to Cart</div>
          <div className="mt-1.5 font-mono text-[26px] font-semibold text-red-600 tabular-nums">
            {fmtPct(s.view_to_cart_pct)}
          </div>
          <div className="mt-1 text-xs text-slate-500 tabular-nums">
            {(100 - s.view_to_cart_pct).toFixed(1)}% leave before adding to cart
          </div>
        </div>
        <div className="lg:px-6">
          <div className="text-xs font-medium text-slate-500">Cart → Purchase</div>
          <div className="mt-1.5 font-mono text-[26px] font-semibold text-emerald-600 tabular-nums">
            {fmtPct(s.cart_to_purchase_pct)}
          </div>
          <div className="mt-1 text-xs text-slate-500">
            {fmtInt(s.purchase_after_cart_sessions)} completed cart orders
          </div>
        </div>
        <div className="lg:pl-6">
          <div className="text-xs font-medium text-slate-500">Overall Visit → Buy</div>
          <div className="mt-1.5 font-mono text-[26px] font-semibold text-[#0F172A] tabular-nums">
            {fmtPct(s.overall_conversion_pct)}
          </div>
          <div className="mt-1 text-xs text-slate-500 tabular-nums">
            {fmtPct(s.express_share_of_purchases_pct)} via 1-Click Buy · {fmtUsd(s.total_purchase_gmv_usd, 0)}
          </div>
        </div>
      </div>

      {/* Funnel Progression + Hourly Store Visits */}
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
        <div className="lg:col-span-6">
          <div className="mb-4 flex items-baseline justify-between">
            <h2 className="text-sm font-semibold text-[#0F172A]">Checkout Funnel Progression</h2>
            <span className="text-xs text-slate-500">3M Clickstream Events</span>
          </div>
          <div className="space-y-4">
            {funnelStages.map((st) => (
              <div key={st.stage}>
                <div className="mb-1.5 flex justify-between text-xs">
                  <span className="font-medium text-[#0F172A]">{st.stage}</span>
                  <span className="font-mono text-slate-600 tabular-nums">
                    {fmtInt(st.count)} ({fmtPct(st.pct)})
                  </span>
                </div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
                  <div
                    className={`h-full rounded-full ${st.accent ? "bg-emerald-600" : "bg-[#2563EB]"}`}
                    style={{ width: `${Math.max(1.5, Math.min(100, st.pct))}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="lg:col-span-6">
          <div className="mb-4 flex items-baseline justify-between">
            <h2 className="text-sm font-semibold text-[#0F172A]">48-Hour Store Traffic vs Buyers</h2>
            <span className="text-xs text-slate-500">Store Clock (UTC)</span>
          </div>
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart
                data={rees46_funnel.by_hour_utc}
                margin={{ top: 8, right: 8, left: -12, bottom: 4 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
                <XAxis
                  dataKey="session_hour_utc"
                  tick={{ fontSize: 11, fill: "#64748B" }}
                  axisLine={{ stroke: "#E2E8F0" }}
                  tickLine={false}
                  tickFormatter={(v: string) => v.slice(5, 16)}
                  minTickGap={26}
                />
                <YAxis tick={{ fontSize: 11, fill: "#64748B" }} axisLine={false} tickLine={false} />
                <Tooltip
                  formatter={(v: number, name: string) => [fmtInt(v), name]}
                  contentStyle={{
                    backgroundColor: "#FFFFFF",
                    borderColor: "#E2E8F0",
                    borderRadius: "6px",
                    fontSize: "12px",
                  }}
                />
                <Line
                  type="monotone"
                  dataKey="total_sessions"
                  name="Store Visits"
                  stroke="#0F172A"
                  strokeWidth={1.75}
                  dot={false}
                  isAnimationActive={false}
                />
                <Line
                  type="monotone"
                  dataKey="total_purchasing_sessions"
                  name="Buying Visits"
                  stroke="#2563EB"
                  strokeWidth={1.75}
                  dot={false}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Category Conversion Ledger */}
      <div className="border-t border-slate-200 pt-7">
        <h2 className="mb-3 text-sm font-semibold text-[#0F172A]">
          Conversion by Product Category
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-[11px] font-medium text-slate-500">
                <th className="py-2 pr-3">Category</th>
                <th className="py-2 px-3 text-right">Product Views</th>
                <th className="py-2 px-3 text-right">View → Cart</th>
                <th className="py-2 px-3 text-right">Cart → Buy</th>
                <th className="py-2 px-3 text-right">1-Click Buys</th>
                <th className="py-2 px-3 text-right">Total Conv</th>
                <th className="py-2 pl-3 text-right">Sales Volume</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
              {rees46_funnel.by_category.map((c) => (
                <tr key={c.category_l1} className="hover:bg-slate-50/80">
                  <td className="py-2.5 pr-3 font-sans font-medium capitalize text-[#0F172A]">
                    {c.category_l1}
                  </td>
                  <td className="py-2.5 px-3 text-right text-slate-600">{fmtInt(c.view_sessions)}</td>
                  <td className="py-2.5 px-3 text-right text-[#0F172A]">{fmtPct(c.view_to_cart_pct)}</td>
                  <td className="py-2.5 px-3 text-right text-emerald-600">
                    {fmtPct(c.cart_to_purchase_pct)}
                  </td>
                  <td className="py-2.5 px-3 text-right text-slate-600">
                    {fmtInt(c.express_purchase_sessions)}
                  </td>
                  <td className="py-2.5 px-3 text-right font-semibold text-[#0F172A]">
                    {fmtPct(c.overall_conv_pct)}
                  </td>
                  <td className="py-2.5 pl-3 text-right text-[#0F172A]">
                    {fmtUsd(c.total_purchase_gmv_usd)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Repeat Customer Cohorts */}
      <div className="grid grid-cols-1 gap-8 border-t border-slate-200 pt-7 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <div className="mb-3 flex items-baseline justify-between">
            <h3 className="text-sm font-semibold text-[#0F172A]">Repeat Buyer Curve (Months 1–12)</h3>
            <span className="text-xs text-slate-500">Matured cohorts only</span>
          </div>
          <div className="h-60 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={thelook_cohorts.weighted_retention_curve.filter((r) => r.month_offset > 0)}
                margin={{ top: 8, right: 8, left: -12, bottom: 4 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
                <XAxis
                  dataKey="month_offset"
                  tick={{ fontSize: 11, fill: "#64748B" }}
                  axisLine={{ stroke: "#E2E8F0" }}
                  tickLine={false}
                  tickFormatter={(v: number) => `+${v}m`}
                />
                <YAxis
                  tick={{ fontSize: 11, fill: "#64748B" }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(v: number) => `${v}%`}
                />
                <Tooltip
                  formatter={(v: number) => [`${v.toFixed(2)}% returned`, "Repeat Rate"]}
                  labelFormatter={(l: number) => `Month +${l}`}
                  contentStyle={{
                    backgroundColor: "#FFFFFF",
                    borderColor: "#E2E8F0",
                    borderRadius: "6px",
                    fontSize: "12px",
                  }}
                />
                <Bar dataKey="retention_pct" fill="#2563EB" radius={[3, 3, 0, 0]} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="lg:col-span-7">
          <h3 className="mb-3 text-sm font-semibold text-[#0F172A]">
            Monthly Acquisition Retention Grid (Month 0 to +6)
          </h3>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-[11px] font-medium text-slate-500">
                  <th className="py-2 pr-2">Cohort</th>
                  <th className="py-2 px-2 text-right">Buyers</th>
                  {[0, 1, 2, 3, 4, 5, 6].map((m) => (
                    <th key={m} className="py-2 px-1.5 text-center">
                      {m === 0 ? "Mo 0" : `+${m}m`}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
                {cohortMatrixRows.map((row) => (
                  <tr key={row.month}>
                    <td className="py-1.5 pr-2 text-[#0F172A]">{row.month}</td>
                    <td className="py-1.5 px-2 text-right text-slate-500">
                      {fmtInt(row.cohortUsers)}
                    </td>
                    {[0, 1, 2, 3, 4, 5, 6].map((m) => {
                      const val = row.cells[m];
                      return (
                        <td key={m} className="p-0.5 text-center">
                          <span
                            className={`inline-block w-full rounded px-1.5 py-1 text-[11px] ${heatCellClass(
                              val,
                              m
                            )}`}
                          >
                            {val !== undefined ? `${val.toFixed(1)}%` : "—"}
                          </span>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
