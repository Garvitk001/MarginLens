"use client";

import React, { useMemo, useState } from "react";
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
import { ArrowUpDown, Download } from "lucide-react";
import type { FunnelCohortsPayload } from "@/types/marginlens";
import { downloadCsv, fmtInt, fmtPct, fmtUsd } from "@/lib/format";

interface Props {
  data: FunnelCohortsPayload;
}

type CatSortKey = "view_sessions" | "view_to_cart_pct" | "overall_conv_pct" | "total_purchase_gmv_usd";

export function TabFunnelCohorts({ data }: Props) {
  const { rees46_funnel, thelook_cohorts } = data;
  const s = rees46_funnel.summary;
  const [catSort, setCatSort] = useState<{ key: CatSortKey; asc: boolean }>({
    key: "total_purchase_gmv_usd",
    asc: false,
  });

  const funnelStages = useMemo(
    () => [
      {
        stage: "Human Store Visits",
        count: s.total_sessions,
        pct: 100.0,
        stepNote: null as string | null,
        accent: false,
      },
      {
        stage: "Viewed a Product",
        count: s.view_sessions,
        pct: (s.view_sessions / s.total_sessions) * 100,
        stepNote: `${((s.view_sessions / s.total_sessions) * 100).toFixed(1)}% of visits`,
        accent: false,
      },
      {
        stage: "Added to Cart",
        count: s.cart_after_view_sessions,
        pct: (s.cart_after_view_sessions / s.total_sessions) * 100,
        stepNote: `${fmtPct(s.view_to_cart_pct)} of viewers`,
        accent: false,
      },
      {
        stage: "Bought After Cart",
        count: s.purchase_after_cart_sessions,
        pct: (s.purchase_after_cart_sessions / s.total_sessions) * 100,
        stepNote: `${fmtPct(s.cart_to_purchase_pct)} of carts`,
        accent: false,
      },
      {
        stage: "1-Click Instant Buy (No Cart)",
        count: s.express_purchase_sessions,
        pct: (s.express_purchase_sessions / s.total_sessions) * 100,
        stepNote: `${fmtPct(s.express_share_of_purchases_pct)} of all buys`,
        accent: true,
      },
    ],
    [s]
  );

  const sortedCategories = useMemo(() => {
    const copy = [...rees46_funnel.by_category];
    copy.sort((a, b) => {
      const diff = a[catSort.key] - b[catSort.key];
      return catSort.asc ? diff : -diff;
    });
    return copy;
  }, [rees46_funnel.by_category, catSort]);

  function toggleCatSort(key: CatSortKey) {
    setCatSort((prev) => ({ key, asc: prev.key === key ? !prev.asc : false }));
  }

  const cohortMatrixRows = useMemo(() => {
    const byMonth = new Map<
      string,
      { cohortUsers: number; cells: Record<number, { pct: number; active: number }> }
    >();
    for (const c of thelook_cohorts.heatmap_cells) {
      if (!byMonth.has(c.cohort_month)) {
        byMonth.set(c.cohort_month, { cohortUsers: c.cohort_users, cells: {} });
      }
      const entry = byMonth.get(c.cohort_month)!;
      entry.cells[c.month_offset] = { pct: c.retention_pct, active: c.active_users };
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
      <div className="rounded-md border border-slate-200 bg-slate-50/70 px-4 py-3 text-xs leading-relaxed text-slate-700">
        <span className="font-semibold text-[#0F172A]">Where Shoppers Drop Off vs. Return:</span>{" "}
        Top section tracks <span className="font-medium text-[#0F172A]">REES46</span> (667,503 bot-filtered storefront visits, USD), showing that {fmtPct(100 - s.view_to_cart_pct)} of product viewers leave before adding to cart. Bottom section tracks <span className="font-medium text-[#0F172A]">TheLook</span> matured monthly cohorts to measure 12-month repeat retention.
      </div>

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
            {(100 - s.view_to_cart_pct).toFixed(1)}% drop off before cart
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
            {fmtPct(s.express_share_of_purchases_pct)} 1-Click · {fmtUsd(s.total_purchase_gmv_usd, 0)}
          </div>
        </div>
      </div>

      {/* Funnel Progression + Hourly Visits */}
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
        <div className="lg:col-span-6">
          <div className="mb-4 flex items-baseline justify-between">
            <h2 className="text-sm font-semibold text-[#0F172A]">Checkout Funnel Progression</h2>
            <span className="text-xs text-slate-500">REES46 · 3M Events</span>
          </div>
          <div className="space-y-3">
            {funnelStages.map((st) => (
              <div key={st.stage}>
                <div className="mb-1 flex flex-wrap items-baseline justify-between gap-2 text-xs">
                  <span className="font-medium text-[#0F172A]">
                    {st.stage}
                    {st.stepNote && (
                      <span className="ml-2 text-[11px] font-normal text-slate-400">
                        · {st.stepNote}
                      </span>
                    )}
                  </span>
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
            <span className="text-xs text-slate-500">UTC Clock</span>
          </div>
          <div className="h-60 w-full">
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

      {/* Sortable Category Conversion Ledger + CSV Export */}
      <div className="border-t border-slate-200 pt-7">
        <div className="mb-3 flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-[#0F172A]">Conversion by Product Category</h2>
          <button
            type="button"
            onClick={() =>
              downloadCsv(
                "marginlens_funnel_categories.csv",
                ["Category", "View Sessions", "View to Cart %", "Cart to Buy %", "1-Click Buys", "Total Conv %", "GMV USD"],
                sortedCategories.map((c) => [
                  c.category_l1,
                  c.view_sessions,
                  c.view_to_cart_pct,
                  c.cart_to_purchase_pct,
                  c.express_purchase_sessions,
                  c.overall_conv_pct,
                  c.total_purchase_gmv_usd.toFixed(2),
                ])
              )
            }
            className="inline-flex items-center gap-1 rounded border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-600 hover:text-[#0F172A]"
          >
            <Download className="h-3 w-3" /> Export CSV
          </button>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-[11px] font-medium text-slate-500">
                <th className="py-2 pr-3">Category</th>
                <th className="py-2 px-3 text-right">
                  <button
                    type="button"
                    onClick={() => toggleCatSort("view_sessions")}
                    className="inline-flex items-center gap-1 hover:text-[#0F172A]"
                  >
                    Product Views <ArrowUpDown className="h-3 w-3" />
                  </button>
                </th>
                <th className="py-2 px-3 text-right">
                  <button
                    type="button"
                    onClick={() => toggleCatSort("view_to_cart_pct")}
                    className="inline-flex items-center gap-1 hover:text-[#0F172A]"
                  >
                    View → Cart <ArrowUpDown className="h-3 w-3" />
                  </button>
                </th>
                <th className="py-2 px-3 text-right">Cart → Buy</th>
                <th className="py-2 px-3 text-right">1-Click Buys</th>
                <th className="py-2 px-3 text-right">
                  <button
                    type="button"
                    onClick={() => toggleCatSort("overall_conv_pct")}
                    className="inline-flex items-center gap-1 hover:text-[#0F172A]"
                  >
                    Total Conv <ArrowUpDown className="h-3 w-3" />
                  </button>
                </th>
                <th className="py-2 pl-3 text-right">
                  <button
                    type="button"
                    onClick={() => toggleCatSort("total_purchase_gmv_usd")}
                    className="inline-flex items-center gap-1 hover:text-[#0F172A]"
                  >
                    Sales Volume <ArrowUpDown className="h-3 w-3" />
                  </button>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
              {sortedCategories.map((c) => (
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
          <div className="mb-3 flex items-baseline justify-between">
            <h3 className="text-sm font-semibold text-[#0F172A]">
              Acquisition Retention Matrix (Month 0 to +6)
            </h3>
            <span className="text-xs text-slate-500">Hover cell for active count</span>
          </div>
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
                      const cell = row.cells[m];
                      return (
                        <td key={m} className="p-0.5 text-center">
                          <span
                            title={
                              cell
                                ? `${cell.active.toLocaleString("en-US")} / ${row.cohortUsers.toLocaleString("en-US")} active in Month +${m}`
                                : "Not yet matured"
                            }
                            className={`inline-block w-full rounded px-1.5 py-1 text-[11px] ${heatCellClass(
                              cell?.pct,
                              m
                            )}`}
                          >
                            {cell !== undefined ? `${cell.pct.toFixed(1)}%` : "—"}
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
