"use client";

import React, { useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AlertTriangle, ArrowUpDown, Download, RotateCcw, X } from "lucide-react";
import type {
  DataProvenanceMode,
  EconomicsMode,
  OlistLogisticsPayload,
  OverviewPayload,
} from "@/types/marginlens";
import { downloadCsv, fmtBrl, fmtCompactUsd, fmtInt, fmtPct, fmtUsd } from "@/lib/format";

interface Props {
  overview: OverviewPayload;
  olist: OlistLogisticsPayload;
  mode: EconomicsMode;
  dcFilter: string;
  categoryFilter: string;
  provenance: DataProvenanceMode;
  filterNote?: string;
  onModeChange: (m: EconomicsMode) => void;
  onFilterChange: (dc: string, cat: string) => void;
}

type DetailSection = "trend_leaks" | "shipping" | "brazil_sla";
type BleederSortKey = "return_rate_pct" | "direct_return_writeoff_usd" | "net_settled_cm2_usd";

const STEP_SHORT: Record<string, string> = {
  "Settled GMV": "Sales",
  "Return Revenue Loss": "Returns",
  "Product COGS": "COGS",
  "Outbound Freight": "Ship Out",
  "Return Freight": "Ship Ret",
  "Fulfillment & PG Fees": "Fees",
  "Settled Net CM2": "Net Profit",
};

interface WaterfallTooltipProps {
  active?: boolean;
  payload?: Array<{
    dataKey?: string;
    payload?: { fullStep?: string; raw?: number; provenance?: string };
  }>;
  gmv: number;
}

function WaterfallTooltip({ active, payload, gmv }: WaterfallTooltipProps) {
  if (!active || !payload || payload.length === 0) return null;
  const item = payload.find((p) => p.dataKey === "delta")?.payload ?? payload[0]?.payload;
  if (!item || item.raw === undefined) return null;
  const shareOfSales = gmv > 0 ? (Math.abs(item.raw) / gmv) * 100 : 0;
  return (
    <div className="rounded-md border border-slate-200 bg-white px-3 py-2 text-xs shadow-md">
      <div className="font-semibold text-[#0F172A]">{item.fullStep}</div>
      <div className="mt-1 font-mono font-medium text-[#0F172A] tabular-nums">
        {fmtUsd(item.raw)} ({shareOfSales.toFixed(1)}% of sales)
      </div>
      <div className="mt-0.5 text-[11px] text-slate-500">{item.provenance}</div>
    </div>
  );
}

export function TabUnitEconomics({
  overview,
  olist,
  mode,
  dcFilter,
  categoryFilter,
  filterNote,
  onModeChange,
  onFilterChange,
}: Props) {
  const [discountPct, setDiscountPct] = useState<number>(0);
  const [shipReliefUsd, setShipReliefUsd] = useState<number>(0);
  const [consolidateBoxes, setConsolidateBoxes] = useState<boolean>(false);
  const [detailTab, setDetailTab] = useState<DetailSection>("trend_leaks");
  const [bleedSort, setBleedSort] = useState<{ key: BleederSortKey; asc: boolean }>({
    key: "direct_return_writeoff_usd",
    asc: false,
  });

  const { kpis, waterfall, monthly_trend, return_pareto, split_dc_summary, shipping_threshold_sim } =
    overview;

  const waterfallData = useMemo(() => {
    let running = 0;
    return waterfall.map((w, idx) => {
      const label = STEP_SHORT[w.step] ?? w.step;
      if (idx === 0) {
        running = w.value_usd;
        return {
          name: label,
          fullStep: w.step,
          base: 0,
          delta: Math.max(0, w.value_usd),
          raw: w.value_usd,
          color: "#0F172A",
          provenance: w.provenance,
        };
      }
      if (idx === waterfall.length - 1) {
        return {
          name: label,
          fullStep: w.step,
          base: Math.min(0, w.value_usd),
          delta: Math.abs(w.value_usd),
          raw: w.value_usd,
          color: w.value_usd >= 0 ? "#059669" : "#DC2626",
          provenance: w.provenance,
        };
      }
      const next = running + w.value_usd;
      const base = Math.min(running, next);
      const delta = Math.abs(w.value_usd);
      running = next;
      const color =
        w.type === "leak" ? "#DC2626" : w.type === "modeled_cost" ? "#D97706" : "#64748B";
      return {
        name: label,
        fullStep: w.step,
        base,
        delta,
        raw: w.value_usd,
        color,
        provenance: w.provenance,
      };
    });
  }, [waterfall]);

  const whatIf = useMemo(() => {
    const splitSaving = consolidateBoxes ? kpis.consolidation_savings_usd : 0;
    const totalShipRelief = Math.min(
      kpis.settled_shipping_usd,
      shipReliefUsd * kpis.settled_items + splitSaving
    );
    const simCm2 =
      kpis.settled_net_rev_usd * (1 - discountPct / 100) -
      kpis.settled_cogs_usd -
      kpis.settled_shipping_usd -
      kpis.settled_fulfill_pg_usd +
      totalShipRelief;
    const simPct = kpis.settled_gmv_usd > 0 ? (simCm2 / kpis.settled_gmv_usd) * 100 : 0;
    const delta = simCm2 - kpis.settled_cm2_usd;
    return { simCm2, simPct, delta };
  }, [kpis, discountPct, shipReliefUsd, consolidateBoxes]);

  const sortedBleeders = useMemo(() => {
    const copy = [...return_pareto];
    copy.sort((a, b) => {
      const diff = a[bleedSort.key] - b[bleedSort.key];
      return bleedSort.asc ? diff : -diff;
    });
    return copy;
  }, [return_pareto, bleedSort]);

  function toggleBleedSort(key: BleederSortKey) {
    setBleedSort((prev) => ({ key, asc: prev.key === key ? !prev.asc : false }));
  }

  const isFiltered = dcFilter !== "ALL" || categoryFilter !== "ALL";
  const displayedReturnRate = kpis.active_return_rate_pct ?? kpis.return_rate_pct;
  const displayedItemCount = kpis.active_items ?? kpis.settled_items;

  return (
    <div className="space-y-8">
      {/* Valuation & Filter Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 pb-4">
        <div className="inline-flex rounded-md bg-slate-100 p-0.5">
          {(
            [
              { id: "settled", label: "Completed Orders" },
              { id: "proxy", label: "Incl. In-Transit (Est.)" },
              { id: "stress", label: "Freight Rate Stress" },
            ] as const
          ).map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => onModeChange(opt.id)}
              className={`rounded px-3 py-1.5 text-xs font-medium transition-all ${mode === opt.id
                ? "bg-white text-[#0F172A] shadow-sm"
                : "text-slate-600 hover:text-[#0F172A]"
                }`}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <select
            aria-label="Filter by Warehouse"
            value={dcFilter}
            onChange={(e) => onFilterChange(e.target.value, categoryFilter)}
            className="h-8 rounded border border-slate-200 bg-white px-2.5 text-xs text-[#0F172A] focus:border-[#2563EB] focus:outline-none"
          >
            {overview.filter_options.dc_names.map((d) => (
              <option key={d} value={d}>
                {d === "ALL" ? "All Warehouses" : d}
              </option>
            ))}
          </select>
          <select
            aria-label="Filter by Category"
            value={categoryFilter}
            onChange={(e) => onFilterChange(dcFilter, e.target.value)}
            className="h-8 rounded border border-slate-200 bg-white px-2.5 text-xs text-[#0F172A] focus:border-[#2563EB] focus:outline-none"
          >
            {overview.filter_options.categories.map((c) => (
              <option key={c} value={c}>
                {c === "ALL" ? "All Categories" : c}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Removable Active Filter Chips */}
      {isFiltered && (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="text-slate-500">Filtered to:</span>
          {dcFilter !== "ALL" && (
            <button
              type="button"
              onClick={() => onFilterChange("ALL", categoryFilter)}
              className="inline-flex items-center gap-1 rounded border border-blue-200 bg-blue-50 px-2 py-0.5 font-medium text-[#1D4ED8] hover:bg-blue-100"
            >
              {dcFilter} <X className="h-3 w-3" />
            </button>
          )}
          {categoryFilter !== "ALL" && (
            <button
              type="button"
              onClick={() => onFilterChange(dcFilter, "ALL")}
              className="inline-flex items-center gap-1 rounded border border-blue-200 bg-blue-50 px-2 py-0.5 font-medium text-[#1D4ED8] hover:bg-blue-100"
            >
              {categoryFilter} <X className="h-3 w-3" />
            </button>
          )}
          <button
            type="button"
            onClick={() => onFilterChange("ALL", "ALL")}
            className="ml-1 font-medium text-slate-500 hover:text-[#0F172A] hover:underline"
          >
            Clear
          </button>
        </div>
      )}

      {filterNote && (
        <div className="flex items-center gap-2 border-l-2 border-amber-500 bg-amber-50/70 px-3 py-2 text-xs text-amber-900">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
          <span>{filterNote}</span>
        </div>
      )}

      {/* Asymmetric Executive P&L Overview */}
      <div className="grid grid-cols-1 gap-8 border-b border-slate-200 pb-7 lg:grid-cols-12 lg:items-end">
        <div className="lg:col-span-6">
          <div className="text-xs font-medium uppercase tracking-wide text-slate-500">
            {mode === "settled"
              ? "Completed Orders P&L"
              : mode === "proxy"
                ? "Completed + In-Transit Estimate"
                : "Higher Carrier Freight Stress Scenario"}
          </div>
          <div className="mt-2 flex flex-wrap items-baseline gap-3">
            <span className="font-mono text-3xl font-semibold tracking-tight text-[#0F172A] tabular-nums">
              {fmtUsd(kpis.active_cm2_usd)}
            </span>
            <span
              className={`rounded px-2 py-0.5 font-mono text-xs font-semibold tabular-nums ${
                kpis.active_cm2_pct >= 10
                  ? "bg-emerald-50 text-emerald-700"
                  : "bg-amber-50 text-amber-800"
              }`}
            >
              {fmtPct(kpis.active_cm2_pct)} Net Margin
            </span>
          </div>
          <p className="mt-2 text-xs leading-relaxed text-slate-600">
            Out of <span className="font-mono font-medium text-[#0F172A]">{fmtUsd(kpis.active_gmv_usd)}</span> gross sales ({fmtInt(displayedItemCount)} items), returns and modeled shipping/payment fees leave <span className="font-mono font-medium text-[#0F172A]">{fmtUsd(kpis.active_cm2_usd)}</span> net profit.
          </p>
        </div>

        <div className="grid grid-cols-3 gap-5 border-t border-slate-100 pt-4 lg:col-span-6 lg:border-t-0 lg:border-l lg:border-slate-200 lg:pl-8 lg:pt-0">
          <div>
            <div className="text-[11px] font-medium text-slate-500">Return Rate</div>
            <div className="mt-1 font-mono text-xl font-semibold text-red-600 tabular-nums">
              {fmtPct(displayedReturnRate)}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-500 tabular-nums">
              {fmtInt(kpis.returned_items)} returned
            </div>
          </div>

          <div>
            <div className="text-[11px] font-medium text-slate-500">Refunded Sales</div>
            <div className="mt-1 font-mono text-xl font-semibold text-[#0F172A] tabular-nums">
              {fmtCompactUsd(kpis.settled_gmv_usd - kpis.settled_net_rev_usd)}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-500">On finalized orders</div>
          </div>

          <div>
            <div className="text-[11px] font-medium text-slate-500">Split-Box Recovery</div>
            <div className="mt-1 font-mono text-xl font-semibold text-emerald-700 tabular-nums">
              {fmtCompactUsd(kpis.consolidation_savings_usd)}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-500 tabular-nums">
              {fmtInt(kpis.split_shipment_items)} split items
            </div>
          </div>
        </div>
      </div>

      {/* Primary Workspace: Margin Bridge + Profit Lever Simulator */}
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-[#0F172A]">
                Completed-Order Cash Bridge
              </h2>
              {mode !== "settled" && (
                <p className="text-[11px] text-slate-500">
                  Cash waterfall &amp; simulator are anchored to {fmtUsd(kpis.settled_gmv_usd)} settled orders (in-transit orders excluded until delivered).
                </p>
              )}
            </div>
            <div className="flex items-center gap-4 text-[11px] text-slate-500">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-sm bg-red-600" /> Returns
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-sm bg-slate-500" /> Product Cost
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-sm bg-amber-600" /> Shipping &amp; Fees (Est.)
              </span>
            </div>
          </div>

          <div className="h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={waterfallData} margin={{ top: 10, right: 8, left: 4, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
                <XAxis
                  dataKey="name"
                  tick={{ fontSize: 12, fill: "#475569" }}
                  axisLine={{ stroke: "#E2E8F0" }}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fontSize: 11, fill: "#64748B" }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(v: number) => fmtCompactUsd(v)}
                />
                <Tooltip
                  cursor={{ fill: "rgba(241, 245, 249, 0.7)" }}
                  content={<WaterfallTooltip gmv={kpis.settled_gmv_usd} />}
                />
                <Bar dataKey="base" stackId="wf" fill="transparent" isAnimationActive={false} />
                <Bar dataKey="delta" stackId="wf" radius={[3, 3, 0, 0]} isAnimationActive={false}>
                  {waterfallData.map((entry, index) => (
                    <Cell key={`wf-${index}`} fill={entry.color} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Clean 2-Lever Simulator with Scenario Presets */}
        <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-5 lg:col-span-5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-[#0F172A]">Profit Lever Simulator</h2>
            <button
              type="button"
              onClick={() => {
                setDiscountPct(0);
                setShipReliefUsd(0);
                setConsolidateBoxes(false);
              }}
              className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-[#0F172A]"
            >
              <RotateCcw className="h-3 w-3" /> Reset
            </button>
          </div>

          <div className="mt-2.5 flex flex-wrap gap-1.5">
            <button
              type="button"
              onClick={() => {
                setDiscountPct(10);
                setShipReliefUsd(0);
                setConsolidateBoxes(false);
              }}
              className="rounded border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-red-600 hover:bg-red-50"
            >
              10% Promo Cliff
            </button>
            <button
              type="button"
              onClick={() => {
                setDiscountPct(0);
                setShipReliefUsd(2);
                setConsolidateBoxes(false);
              }}
              className="rounded border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-emerald-700 hover:bg-emerald-50"
            >
              $2.00/item Ship Relief
            </button>
            <button
              type="button"
              onClick={() => {
                setDiscountPct(0);
                setShipReliefUsd(0);
                setConsolidateBoxes(true);
              }}
              className="rounded border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-[#0F172A] hover:bg-slate-100"
            >
              Consolidate Boxes
            </button>
          </div>

          <div className="mt-5 space-y-5">
            <div>
              <div className="mb-2 flex justify-between text-xs">
                <span className="font-medium text-[#0F172A]">Storewide Promo Discount</span>
                <span className="font-mono font-semibold text-[#2563EB] tabular-nums">
                  {discountPct.toFixed(1)}%
                </span>
              </div>
              <input
                type="range"
                min={0}
                max={15}
                step={0.5}
                value={discountPct}
                onChange={(e) => setDiscountPct(parseFloat(e.target.value))}
                className="ml-slider"
              />
              <div className="mt-1.5 flex justify-between text-[11px] text-slate-400">
                <span>0%</span>
                <span>10% (Margin Cliff)</span>
                <span>15%</span>
              </div>
              <p className="mt-1 text-[11px] text-slate-500">
                Pure margin sensitivity (assumes 0% incremental unit volume lift).
              </p>
            </div>

            <div>
              <div className="mb-2 flex justify-between text-xs">
                <span className="font-medium text-[#0F172A]">Shipping Saved per Item</span>
                <span className="font-mono font-semibold text-[#2563EB] tabular-nums">
                  {fmtUsd(shipReliefUsd)}
                </span>
              </div>
              <input
                type="range"
                min={0}
                max={5}
                step={0.25}
                value={shipReliefUsd}
                onChange={(e) => setShipReliefUsd(parseFloat(e.target.value))}
                className="ml-slider"
              />
            </div>

            <label className="flex cursor-pointer items-center justify-between rounded border border-slate-200 bg-white px-3 py-2 text-xs">
              <span className="font-medium text-[#0F172A]">
                Consolidate split-warehouse orders
              </span>
              <span className="flex items-center gap-2">
                <span className="font-mono text-[11px] font-medium text-emerald-700">
                  +{fmtCompactUsd(kpis.consolidation_savings_usd)}
                </span>
                <input
                  type="checkbox"
                  checked={consolidateBoxes}
                  onChange={(e) => setConsolidateBoxes(e.target.checked)}
                  className="h-3.5 w-3.5 accent-[#2563EB]"
                />
              </span>
            </label>

            <div className="grid grid-cols-2 gap-4 border-t border-slate-200 pt-4">
              <div>
                <div className="text-[11px] font-medium text-slate-500">Projected Profit</div>
                <div
                  className={`mt-1 font-mono text-xl font-semibold tabular-nums ${whatIf.simCm2 >= 0 ? "text-[#0F172A]" : "text-red-600"
                    }`}
                >
                  {fmtUsd(whatIf.simCm2)}
                </div>
                <div className="font-mono text-xs text-slate-500 tabular-nums">
                  {fmtPct(whatIf.simPct)} of sales
                </div>
              </div>
              <div>
                <div className="text-[11px] font-medium text-slate-500">Net Change</div>
                <div
                  className={`mt-1 font-mono text-xl font-semibold tabular-nums ${whatIf.delta > 0
                    ? "text-emerald-600"
                    : whatIf.delta < 0
                      ? "text-red-600"
                      : "text-slate-500"
                    }`}
                >
                  {whatIf.delta > 0 ? "+" : ""}
                  {fmtUsd(whatIf.delta)}
                </div>
                <div className="text-xs text-slate-500">{fmtInt(kpis.settled_items)} items</div>
              </div>
            </div>

            {whatIf.simCm2 < 0 && (
              <div className="border-l-2 border-red-600 bg-red-50/80 px-3 py-2 text-xs text-red-700">
                A {discountPct.toFixed(1)}% blanket discount turns profit negative. Check Campaign Audit to target only persuadable shoppers.
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Sub-Tabbed Secondary Ledger */}
      <div className="border-t border-slate-200 pt-6">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3 border-b border-slate-200">
          <div className="flex gap-6">
            {(
              [
                { id: "trend_leaks", label: "Profit Trend & Top Leaks" },
                { id: "shipping", label: "Shipping Threshold & Split Boxes" },
                { id: "brazil_sla", label: "Brazil Carrier Benchmark (BRL)" },
              ] as const
            ).map((sub) => (
              <button
                key={sub.id}
                type="button"
                onClick={() => setDetailTab(sub.id)}
                className={`-mb-px border-b-2 pb-3 text-[13px] font-medium transition-colors ${detailTab === sub.id
                  ? "border-[#2563EB] text-[#0F172A]"
                  : "border-transparent text-slate-500 hover:text-[#0F172A]"
                  }`}
              >
                {sub.label}
              </button>
            ))}
          </div>
        </div>

        {detailTab === "trend_leaks" && (
          <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
            <div className="lg:col-span-5">
              <div className="mb-3 flex items-baseline justify-between">
                <h3 className="text-sm font-semibold text-[#0F172A]">24-Month Margin % Trend</h3>
                <span className="text-[11px] text-slate-500">0% Breakeven dotted</span>
              </div>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart
                    data={monthly_trend.slice(-24)}
                    margin={{ top: 8, right: 8, left: -8, bottom: 4 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
                    <XAxis
                      dataKey="order_month"
                      tick={{ fontSize: 11, fill: "#64748B" }}
                      axisLine={{ stroke: "#E2E8F0" }}
                      tickLine={false}
                      tickFormatter={(v: string) => v.slice(2, 7)}
                      minTickGap={26}
                    />
                    <YAxis
                      tick={{ fontSize: 11, fill: "#64748B" }}
                      axisLine={false}
                      tickLine={false}
                      tickFormatter={(v: number) => `${v.toFixed(0)}%`}
                    />
                    <ReferenceLine y={0} stroke="#DC2626" strokeDasharray="3 3" strokeOpacity={0.6} />
                    <Tooltip
                      labelFormatter={(l: string, payload) => {
                        const row = payload?.[0]?.payload as { is_full_month?: boolean } | undefined;
                        return `${l.slice(0, 7)}${row && !row.is_full_month ? " (Partial)" : ""}`;
                      }}
                      formatter={(v: number, name: string) => [`${v.toFixed(2)}%`, name]}
                      contentStyle={{
                        backgroundColor: "#FFFFFF",
                        borderColor: "#E2E8F0",
                        borderRadius: "6px",
                        fontSize: "12px",
                      }}
                    />
                    <Area
                      type="monotone"
                      dataKey="proxy_cm2_pct"
                      name="Incl. In-Transit %"
                      stroke="#2563EB"
                      fill="#DBEAFE"
                      fillOpacity={0.35}
                      strokeWidth={1.5}
                      strokeDasharray="4 3"
                      dot={false}
                      isAnimationActive={false}
                    />
                    <Area
                      type="monotone"
                      dataKey="settled_cm2_pct"
                      name="Completed Profit %"
                      stroke="#0F172A"
                      fill="#E2E8F0"
                      fillOpacity={0.35}
                      strokeWidth={2}
                      dot={false}
                      isAnimationActive={false}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="lg:col-span-7">
              <div className="mb-3 flex items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-[#0F172A]">
                  Top Return Write-Offs (Click row to filter)
                </h3>
                <button
                  type="button"
                  onClick={() =>
                    downloadCsv(
                      "marginlens_return_bleeders.csv",
                      ["Warehouse", "Category", "Settled Items", "Return Rate %", "Return Loss USD", "Net Profit USD"],
                      sortedBleeders.map((r) => [
                        r.dc_name,
                        r.category,
                        r.settled_items,
                        r.return_rate_pct,
                        r.direct_return_writeoff_usd.toFixed(2),
                        r.net_settled_cm2_usd.toFixed(2),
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
                      <th className="py-2 pr-3">Warehouse</th>
                      <th className="py-2 px-3">Category</th>
                      <th className="py-2 px-3 text-right">
                        <button
                          type="button"
                          onClick={() => toggleBleedSort("return_rate_pct")}
                          className="inline-flex items-center gap-1 hover:text-[#0F172A]"
                        >
                          Return Rate <ArrowUpDown className="h-3 w-3" />
                        </button>
                      </th>
                      <th className="py-2 px-3 text-right">
                        <button
                          type="button"
                          onClick={() => toggleBleedSort("direct_return_writeoff_usd")}
                          className="inline-flex items-center gap-1 hover:text-[#0F172A]"
                        >
                          Return Loss <ArrowUpDown className="h-3 w-3" />
                        </button>
                      </th>
                      <th className="py-2 pl-3 text-right">
                        <button
                          type="button"
                          onClick={() => toggleBleedSort("net_settled_cm2_usd")}
                          className="inline-flex items-center gap-1 hover:text-[#0F172A]"
                        >
                          Net Profit <ArrowUpDown className="h-3 w-3" />
                        </button>
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
                    {sortedBleeders.slice(0, 8).map((r, i) => (
                      <tr
                        key={`${r.dc_name}-${r.category}-${i}`}
                        onClick={() => onFilterChange(r.dc_name, r.category)}
                        title="Click to filter dashboard to this Warehouse & Category"
                        className="cursor-pointer transition-colors hover:bg-blue-50/60"
                      >
                        <td className="py-2.5 pr-3 font-sans font-medium text-[#0F172A]">
                          {r.dc_name}
                        </td>
                        <td className="py-2.5 px-3 font-sans text-slate-600">{r.category}</td>
                        <td className="py-2.5 px-3 text-right text-red-600">
                          {fmtPct(r.return_rate_pct)}
                        </td>
                        <td className="py-2.5 px-3 text-right text-red-600">
                          {fmtUsd(r.direct_return_writeoff_usd)}
                        </td>
                        <td
                          className={`py-2.5 pl-3 text-right font-medium ${r.net_settled_cm2_usd >= 0 ? "text-emerald-600" : "text-red-600"
                            }`}
                        >
                          {fmtUsd(r.net_settled_cm2_usd)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {detailTab === "shipping" && (
          <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
            <div className="lg:col-span-7">
              <div className="mb-3 flex items-baseline justify-between">
                <h3 className="text-sm font-semibold text-[#0F172A]">
                  Free-Shipping Basket Threshold ($0–$110)
                </h3>
                <span className="text-[11px] text-slate-500">
                  Modeled elasticity · Delivered-Proxy cohort ({fmtCompactUsd(kpis.proxy_gmv_usd)})
                </span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 text-[11px] font-medium text-slate-500">
                      <th className="py-2 pr-3">Minimum</th>
                      <th className="py-2 px-3 text-right">Drop-Off</th>
                      <th className="py-2 px-3 text-right">Free Orders</th>
                      <th className="py-2 px-3 text-right">Fees Gained</th>
                      <th className="py-2 px-3 text-right">Abandon Loss</th>
                      <th className="py-2 pl-3 text-right">Net Profit</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
                    {shipping_threshold_sim.map((row) => {
                      const isOptimal =
                        row.net_cm2_with_recovery_usd ===
                        Math.max(...shipping_threshold_sim.map((r) => r.net_cm2_with_recovery_usd));
                      return (
                        <tr
                          key={row.free_ship_threshold_usd}
                          className={isOptimal ? "bg-emerald-50/50 font-semibold" : "hover:bg-slate-50/80"}
                        >
                          <td className="py-2.5 pr-3 text-[#0F172A]">
                            ${row.free_ship_threshold_usd}
                            {isOptimal && (
                              <span className="ml-2 text-[10px] font-semibold text-emerald-700">
                                Optimal
                              </span>
                            )}
                          </td>
                          <td className="py-2.5 px-3 text-right text-slate-500">
                            {(row.abandon_rate * 100).toFixed(0)}%
                          </td>
                          <td className="py-2.5 px-3 text-right text-slate-600">
                            {fmtInt(row.free_ship_orders)}
                          </td>
                          <td className="py-2.5 px-3 text-right text-emerald-600">
                            +{fmtUsd(row.recovered_shipping_usd)}
                          </td>
                          <td className="py-2.5 px-3 text-right text-red-600">
                            -{fmtUsd(row.net_abandonment_cm2_impact_usd)}
                          </td>
                          <td className="py-2.5 pl-3 text-right text-[#0F172A]">
                            {fmtUsd(row.net_cm2_with_recovery_usd)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="lg:col-span-5">
              <div className="mb-3 flex items-baseline justify-between">
                <h3 className="text-sm font-semibold text-[#0F172A]">
                  Multi-Warehouse Split-Box Cost
                </h3>
                {isFiltered && <span className="text-[11px] text-slate-500">Storewide orders</span>}
              </div>
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 text-[11px] font-medium text-slate-500">
                      <th className="py-2 pr-2">Basket</th>
                      <th className="py-2 px-2 text-right">DCs</th>
                      <th className="py-2 px-2 text-right">Orders</th>
                      <th className="py-2 px-2 text-right">Ship/Order</th>
                      <th className="py-2 pl-2 text-right">Savings</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
                    {split_dc_summary.map((r, i) => (
                      <tr key={i} className="hover:bg-slate-50/80">
                        <td className="py-2.5 pr-2 font-sans text-[#0F172A]">
                          {r.is_multi_item_order ? "Multi-Item" : "Single-Item"}
                        </td>
                        <td className="py-2.5 px-2 text-right text-slate-500">{r.split_dc_count}</td>
                        <td className="py-2.5 px-2 text-right text-slate-600">
                          {fmtInt(r.settled_orders)}
                        </td>
                        <td className="py-2.5 px-2 text-right text-[#0F172A]">
                          {fmtUsd(r.avg_outbound_ship_per_order_usd)}
                        </td>
                        <td className="py-2.5 pl-2 text-right font-medium text-emerald-600">
                          {fmtUsd(r.consolidation_savings_potential_usd)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {detailTab === "brazil_sla" && (
          <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
            <div className="space-y-4 lg:col-span-4">
              <h3 className="text-sm font-semibold text-[#0F172A]">
                Brazil Carrier SLA (Olist · BRL)
              </h3>
              <p className="text-xs leading-relaxed text-slate-500">
                Real Brazilian logistics fees &amp; late-delivery review drop across {fmtInt(olist.summary.total_orders)} orders.
              </p>
              <div className="divide-y divide-slate-200 border-y border-slate-200 text-xs">
                <div className="flex justify-between py-2.5">
                  <span className="text-slate-600">Freight Share of Sales</span>
                  <span className="font-mono font-semibold text-[#0F172A] tabular-nums">
                    {fmtPct(olist.summary.freight_pct_of_gmv)} ({fmtBrl(olist.summary.settled_freight_brl, 0)})
                  </span>
                </div>
                <div className="flex justify-between py-2.5">
                  <span className="text-slate-600">On-Time Low Review (1–2★)</span>
                  <span className="font-mono font-semibold text-emerald-600 tabular-nums">
                    {fmtPct(olist.summary.ontime_low_review_pct)}
                  </span>
                </div>
                <div className="flex justify-between py-2.5">
                  <span className="text-slate-600">Late Delivery Low Review (1–2★)</span>
                  <span className="font-mono font-semibold text-red-600 tabular-nums">
                    {fmtPct(olist.summary.late_low_review_pct)}
                    {olist.summary.ontime_low_review_pct > 0
                      ? ` (${(olist.summary.late_low_review_pct / olist.summary.ontime_low_review_pct).toFixed(1)}x worse)`
                      : ""}
                  </span>
                </div>
              </div>
            </div>

            <div className="overflow-x-auto lg:col-span-8">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-[11px] font-medium text-slate-500">
                    <th className="py-2 pr-3">Distance Band</th>
                    <th className="py-2 px-3 text-right">Orders</th>
                    <th className="py-2 px-3 text-right">Sales (BRL)</th>
                    <th className="py-2 px-3 text-right">Freight %</th>
                    <th className="py-2 pl-3 text-right">1–2★ Rate</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
                  {olist.distance_bands.map((b) => (
                    <tr key={b.distance_band} className="hover:bg-slate-50/80">
                      <td className="py-2.5 pr-3 font-sans font-medium text-[#0F172A]">
                        {b.distance_band.replace(/^\d+_/, "")}
                      </td>
                      <td className="py-2.5 px-3 text-right text-slate-600">{fmtInt(b.orders)}</td>
                      <td className="py-2.5 px-3 text-right text-slate-600">
                        {fmtBrl(b.gmv_brl, 0)}
                      </td>
                      <td className="py-2.5 px-3 text-right text-[#0F172A]">
                        {fmtPct(b.freight_pct_of_gmv)}
                      </td>
                      <td className="py-2.5 pl-3 text-right text-red-600">
                        {fmtPct(b.low_review_pct)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
