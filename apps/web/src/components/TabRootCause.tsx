"use client";

import React, { useMemo, useState } from "react";
import { Check, CheckCircle2, Copy, Download, RefreshCw } from "lucide-react";
import { NoticeBanner } from "@/components/ui/NoticeBanner";
import { SortableTh } from "@/components/ui/SortableTh";
import type { DataProvenanceMode, RootCauseBundle } from "@/types/marginlens";
import { downloadCsv, fmtBps, fmtBrl, fmtInt, fmtPct, fmtPp, fmtUsd } from "@/lib/format";
import { runRootCauseBrief } from "@/lib/api";

interface Props {
  initialBundle: RootCauseBundle;
  dcOptions: string[];
  categoryOptions: string[];
  provenance: DataProvenanceMode;
}

type RcSortKey = "rate_effect_bps" | "mix_plus_inter" | "total_effect_bps";

const DIM_LABELS: Record<string, string> = {
  category: "Product Category",
  dc_name: "Fulfillment Warehouse",
  traffic_source: "Marketing Channel",
  distance_band: "Shipping Distance",
  customer_state: "Customer State (Brazil)",
  category_english: "Product Category (Brazil)",
};

function formatGenerationMode(mode: string): string {
  if (mode === "VERIFIED_LLM_GEMINI") return "Gemini Verified";
  if (mode === "VERIFIED_LLM_GROQ") return "Groq Verified";
  return "Deterministic Brief";
}

function cleanArrows(text: string): string {
  return text.replaceAll("->", "→");
}

export function TabRootCause({
  initialBundle,
  dcOptions,
  categoryOptions,
  provenance,
}: Props) {
  const [datasetId, setDatasetId] = useState<"thelook" | "olist">("thelook");
  const [dimension, setDimension] = useState<string>("category");
  const [kpiMode, setKpiMode] = useState<"cm2_settled" | "cm2_proxy" | "olist_freight_pct">("cm2_settled");
  const [dcFilter, setDcFilter] = useState<string>("ALL");
  const [catFilter, setCatFilter] = useState<string>("ALL");
  const [periodPrev, setPeriodPrev] = useState<string>(initialBundle.report.period_prev);
  const [periodCurr, setPeriodCurr] = useState<string>(initialBundle.report.period_curr);
  const [bundle, setBundle] = useState<RootCauseBundle>(initialBundle);
  const [loading, setLoading] = useState<boolean>(false);
  const [copied, setCopied] = useState<boolean>(false);
  const [note, setNote] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [rcSort, setRcSort] = useState<{ key: RcSortKey; asc: boolean }>({
    key: "total_effect_bps",
    asc: true,
  });

  function handleDatasetChange(nextDs: "thelook" | "olist") {
    setDatasetId(nextDs);
    setDcFilter("ALL");
    setCatFilter("ALL");
    setPeriodPrev("");
    setPeriodCurr("");
    if (nextDs === "olist") {
      setDimension("distance_band");
      setKpiMode("olist_freight_pct");
    } else {
      setDimension("category");
      setKpiMode("cm2_settled");
    }
  }

  function handleDimensionChange(nextDim: string) {
    setDimension(nextDim);
    if (nextDim === "dc_name") setDcFilter("ALL");
    if (nextDim === "category") setCatFilter("ALL");
  }

  async function applyQuickQuestion(
    nextDs: "thelook" | "olist",
    nextDim: string,
    nextKpi: "cm2_settled" | "cm2_proxy" | "olist_freight_pct"
  ) {
    setDatasetId(nextDs);
    setDimension(nextDim);
    setKpiMode(nextKpi);
    setDcFilter("ALL");
    setCatFilter("ALL");
    setPeriodPrev("");
    setPeriodCurr("");
    setLoading(true);
    setNote(null);
    setErrorMsg(null);
    const res = await runRootCauseBrief(
      {
        dataset_id: nextDs,
        dimension: nextDim,
        kpi_mode: nextKpi,
        use_llm: true,
      },
      provenance
    );
    if (res.bundle) {
      setBundle(res.bundle);
      setPeriodPrev(res.bundle.report.period_prev);
      setPeriodCurr(res.bundle.report.period_curr);
    }
    if (res.error) setErrorMsg(res.error);
    if (res.note) setNote(res.note);
    setLoading(false);
  }

  async function handleRunAnalysis() {
    if (periodPrev && periodCurr && periodPrev >= periodCurr) {
      setErrorMsg("Baseline Month must be earlier than Compare Month.");
      return;
    }
    setLoading(true);
    setNote(null);
    setErrorMsg(null);
    const res = await runRootCauseBrief(
      {
        dataset_id: datasetId,
        dimension,
        kpi_mode: kpiMode,
        period_prev: periodPrev || undefined,
        period_curr: periodCurr || undefined,
        dc_name: dcFilter,
        category: catFilter,
        use_llm: true,
      },
      provenance
    );
    if (res.bundle) {
      setBundle(res.bundle);
      setPeriodPrev(res.bundle.report.period_prev);
      setPeriodCurr(res.bundle.report.period_curr);
    }
    if (res.error) setErrorMsg(res.error);
    if (res.note) setNote(res.note);
    setLoading(false);
  }

  const { report, brief } = bundle;

  const sortedSegments = useMemo(() => {
    const copy = [...report.all_segments];
    copy.sort((a, b) => {
      const valA =
        rcSort.key === "mix_plus_inter"
          ? a.mix_effect_bps + a.interaction_effect_bps
          : a[rcSort.key];
      const valB =
        rcSort.key === "mix_plus_inter"
          ? b.mix_effect_bps + b.interaction_effect_bps
          : b[rcSort.key];
      const diff = valA - valB;
      return rcSort.asc ? diff : -diff;
    });
    return copy;
  }, [report.all_segments, rcSort]);

  function toggleRcSort(key: RcSortKey) {
    setRcSort((prev) => ({ key, asc: prev.key === key ? !prev.asc : true }));
  }

  async function handleCopyMemo() {
    const lines = [
      `*${cleanArrows(brief.headline)}*`,
      "",
      "*What Happened*",
      ...brief.executive_summary.map((s) => `• ${cleanArrows(s)}`),
      "",
      "*Key Drivers*",
      ...brief.top_drivers_narrative.map((s) => `• ${cleanArrows(s)}`),
      "",
      "*Recommended Actions*",
      ...brief.recommended_actions.map((s) => `• ${cleanArrows(s)}`),
      "",
      `Audit Hash: ${brief.filter_hash} (100% Reconciled)`,
    ].join("\n");
    try {
      await navigator.clipboard.writeText(lines);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard blocked in restricted browser contexts
    }
  }

  const maxAbsPp = Math.max(
    0.05,
    ...report.all_segments.slice(0, 20).map((s) => Math.abs(s.total_effect_bps / 100))
  );
  const totalCurrSales = report.all_segments.reduce((acc, s) => acc + s.curr_denominator, 0);
  const totalDollarImpact = totalCurrSales * (report.total_delta_bps / 10000);
  const fmtMoneyImpact = (amt: number) =>
    report.dataset_id === "olist"
      ? `${amt >= 0 ? "+" : "-"}${fmtBrl(Math.abs(amt), 0)}`
      : `${amt >= 0 ? "+" : "-"}${fmtUsd(Math.abs(amt), 0)}`;

  return (
    <div className="space-y-8">
      {/* One-Click Business Questions */}
      <div className="flex flex-wrap items-center gap-2">
        <span className="mr-1 text-xs font-medium text-slate-500">Quick Questions:</span>
        {[
          {
            label: "Which categories shifted profit?",
            ds: "thelook" as const,
            dim: "category",
            kpi: "cm2_settled" as const,
          },
          {
            label: "Which warehouse hurt margin?",
            ds: "thelook" as const,
            dim: "dc_name",
            kpi: "cm2_settled" as const,
          },
          {
            label: "Which channel dragged profit?",
            ds: "thelook" as const,
            dim: "traffic_source",
            kpi: "cm2_settled" as const,
          },
          {
            label: "Why did Brazil shipping costs shift?",
            ds: "olist" as const,
            dim: "distance_band",
            kpi: "olist_freight_pct" as const,
          },
        ].map((q) => {
          const activeQ = datasetId === q.ds && dimension === q.dim && kpiMode === q.kpi;
          return (
            <button
              key={q.label}
              type="button"
              disabled={loading}
              onClick={() => applyQuickQuestion(q.ds, q.dim, q.kpi)}
              className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                activeQ
                  ? "border-[#2563EB] bg-blue-50 text-[#1D4ED8]"
                  : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50 hover:text-[#0F172A]"
              }`}
            >
              {q.label}
            </button>
          );
        })}
      </div>

      {/* Horizontal Query Toolbar */}
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-slate-200 pb-5">
        <div className="flex flex-wrap items-end gap-3">
          <div>
            <label className="block text-[11px] font-medium text-slate-500">Dataset</label>
            <select
              value={datasetId}
              onChange={(e) => handleDatasetChange(e.target.value as "thelook" | "olist")}
              className="mt-1 h-8 rounded border border-slate-200 bg-white px-2.5 text-xs text-[#0F172A] focus:border-[#2563EB] focus:outline-none"
            >
              <option value="thelook">US Store Profit (TheLook)</option>
              <option value="olist">Brazil Freight Cost (Olist)</option>
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-medium text-slate-500">Slice By</label>
            <select
              value={dimension}
              onChange={(e) => handleDimensionChange(e.target.value)}
              className="mt-1 h-8 rounded border border-slate-200 bg-white px-2.5 text-xs text-[#0F172A] focus:border-[#2563EB] focus:outline-none"
            >
              {datasetId === "thelook" ? (
                <>
                  <option value="category">Product Category</option>
                  <option value="dc_name">Fulfillment Warehouse</option>
                  <option value="traffic_source">Marketing Channel</option>
                </>
              ) : (
                <>
                  <option value="distance_band">Shipping Distance</option>
                  <option value="customer_state">Customer State (Brazil)</option>
                  <option value="category_english">Product Category (Brazil)</option>
                </>
              )}
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-medium text-slate-500">Target KPI</label>
            <select
              value={kpiMode}
              onChange={(e) => setKpiMode(e.target.value as typeof kpiMode)}
              className="mt-1 h-8 rounded border border-slate-200 bg-white px-2.5 text-xs text-[#0F172A] focus:border-[#2563EB] focus:outline-none"
            >
              {datasetId === "thelook" ? (
                <>
                  <option value="cm2_settled">Completed-Order Net Profit (%)</option>
                  <option value="cm2_proxy">In-Transit Est. Profit (%)</option>
                </>
              ) : (
                <option value="olist_freight_pct">Shipping Cost (% of Sales)</option>
              )}
            </select>
          </div>

          {provenance === "LIVE_API" && (report.available_periods?.length ?? 0) >= 2 && (
            <>
              <div>
                <label className="block text-[11px] font-medium text-slate-500">Baseline Month</label>
                <select
                  value={periodPrev || report.period_prev}
                  onChange={(e) => {
                    const nextPrev = e.target.value;
                    setPeriodPrev(nextPrev);
                    if (periodCurr && nextPrev >= periodCurr && report.available_periods) {
                      const newer = report.available_periods.find((m) => m > nextPrev);
                      if (newer) setPeriodCurr(newer);
                    }
                  }}
                  className="mt-1 h-8 rounded border border-slate-200 bg-white px-2 font-mono text-xs text-[#0F172A]"
                >
                  {report.available_periods!.slice(1).map((m) => (
                    <option key={m} value={m}>
                      {m.slice(0, 7)}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[11px] font-medium text-slate-500">Compare Month</label>
                <select
                  value={periodCurr || report.period_curr}
                  onChange={(e) => setPeriodCurr(e.target.value)}
                  className="mt-1 h-8 rounded border border-slate-200 bg-white px-2 font-mono text-xs text-[#0F172A]"
                >
                  {report.available_periods!.map((m) => (
                    <option key={m} value={m} disabled={Boolean(periodPrev && m <= periodPrev)}>
                      {m.slice(0, 7)}
                    </option>
                  ))}
                </select>
              </div>
            </>
          )}

          {datasetId === "thelook" && (
            <>
              {dimension !== "dc_name" && (
                <div>
                  <label className="block text-[11px] font-medium text-slate-500">
                    Warehouse {provenance === "STATIC_SNAPSHOT" ? "(Live API only)" : ""}
                  </label>
                  <select
                    value={dcFilter}
                    disabled={provenance === "STATIC_SNAPSHOT"}
                    onChange={(e) => setDcFilter(e.target.value)}
                    className="mt-1 h-8 rounded border border-slate-200 bg-white px-2 text-xs text-[#0F172A] disabled:bg-slate-100 disabled:text-slate-400"
                  >
                    {dcOptions.map((d) => (
                      <option key={d} value={d}>
                        {d === "ALL" ? "All Warehouses" : d}
                      </option>
                    ))}
                  </select>
                </div>
              )}
              {dimension !== "category" && (
                <div>
                  <label className="block text-[11px] font-medium text-slate-500">
                    Category {provenance === "STATIC_SNAPSHOT" ? "(Live API only)" : ""}
                  </label>
                  <select
                    value={catFilter}
                    disabled={provenance === "STATIC_SNAPSHOT"}
                    onChange={(e) => setCatFilter(e.target.value)}
                    className="mt-1 h-8 rounded border border-slate-200 bg-white px-2 text-xs text-[#0F172A] disabled:bg-slate-100 disabled:text-slate-400"
                  >
                    {categoryOptions.map((c) => (
                      <option key={c} value={c}>
                        {c === "ALL" ? "All Categories" : c}
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </>
          )}
        </div>

        <button
          type="button"
          disabled={loading}
          onClick={handleRunAnalysis}
          className="inline-flex h-8 items-center gap-1.5 rounded bg-[#2563EB] px-4 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          {loading ? "Analyzing..." : "Generate Verified Memo"}
        </button>
      </div>

      {errorMsg && <NoticeBanner tone="error">{errorMsg}</NoticeBanner>}

      {note && <NoticeBanner>{note}</NoticeBanner>}

      {/* Clean Plain-English Variance Summary Header */}
      <div className="grid grid-cols-1 gap-6 border-b border-slate-200 pb-6 lg:grid-cols-12 lg:items-end">
        <div className="lg:col-span-6">
          <div className="text-xs font-medium uppercase tracking-wide text-slate-500">
            {report.period_prev.slice(0, 7)} to {report.period_curr.slice(0, 7)} Comparison
          </div>
          <div className="mt-2 flex flex-wrap items-baseline gap-3">
            <span className="font-mono text-3xl font-semibold text-[#0F172A] tabular-nums">
              {fmtMoneyImpact(totalDollarImpact)}
            </span>
            <span className="font-mono text-xs text-slate-600 tabular-nums">
              ({fmtPct(report.prev_kpi_pct)} → {fmtPct(report.curr_kpi_pct)} margin, {fmtPp(report.total_delta_bps)})
            </span>
          </div>
          <p className="mt-1.5 text-xs text-slate-600">
            Estimated monthly profit shift on current sales volume, split between store pricing/operations and product mix.
          </p>
        </div>

        <div className="grid grid-cols-2 gap-6 border-t border-slate-100 pt-4 lg:col-span-6 lg:border-t-0 lg:border-l lg:border-slate-200 lg:pl-8 lg:pt-0">
          <div>
            <div className="text-xs font-medium text-slate-500">Pricing &amp; Ops Change</div>
            <div className="mt-1 font-mono text-xl font-semibold text-[#0F172A] tabular-nums">
              {fmtMoneyImpact(totalCurrSales * (report.total_rate_effect_bps / 10000))}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-500">
              {fmtPp(report.total_rate_effect_bps)} inside categories
            </div>
          </div>
          <div>
            <div className="text-xs font-medium text-slate-500">Product &amp; Channel Mix</div>
            <div className="mt-1 font-mono text-xl font-semibold text-[#0F172A] tabular-nums">
              {fmtMoneyImpact(
                totalCurrSales * ((report.total_mix_effect_bps + report.total_interaction_effect_bps) / 10000)
              )}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-500">
              {fmtPp(report.total_mix_effect_bps + report.total_interaction_effect_bps)} from sales mix
            </div>
          </div>
        </div>
      </div>

      {/* Editorial Document Memo + Sortable Attribution Ledger */}
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
        <article className="rounded-lg border border-slate-200 bg-slate-50/50 p-6 lg:col-span-5">
          <div className="flex items-center justify-between border-b border-slate-200 pb-3">
            <div>
              <h2 className="text-sm font-semibold text-[#0F172A]">Monday Executive Memo</h2>
              <div className="mt-0.5 text-[11px] text-slate-500">
                {formatGenerationMode(brief.generation_mode)}
              </div>
            </div>
            <div className="flex items-center gap-3">
              <span
                className={`inline-flex items-center gap-1 text-xs font-medium ${brief.verification_passed ? "text-emerald-700" : "text-red-600"
                  }`}
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                {brief.verification_passed ? "Verified" : "Failed"}
              </span>
              <button
                type="button"
                onClick={handleCopyMemo}
                className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-600 hover:text-[#0F172A]"
              >
                {copied ? <Check className="h-3 w-3 text-emerald-600" /> : <Copy className="h-3 w-3" />}
                {copied ? "Copied" : "Copy"}
              </button>
            </div>
          </div>

          <h3 className="mt-4 text-[15px] font-semibold leading-snug text-[#0F172A]">
            {cleanArrows(brief.headline)}
          </h3>

          <div className="mt-5 space-y-5 text-[13px] leading-relaxed text-slate-700">
            <div>
              <h4 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
                What Happened
              </h4>
              <ul className="list-disc space-y-1.5 pl-4">
                {brief.executive_summary.map((line, i) => (
                  <li key={i}>{cleanArrows(line)}</li>
                ))}
              </ul>
            </div>

            <div>
              <h4 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
                Key Drivers
              </h4>
              <ul className="list-disc space-y-1.5 pl-4">
                {brief.top_drivers_narrative.map((line, i) => (
                  <li key={i}>{cleanArrows(line)}</li>
                ))}
              </ul>
            </div>

            <div>
              <h4 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-[#0F172A]">
                Recommended Actions
              </h4>
              <ul className="list-disc space-y-1.5 pl-4 text-[#0F172A]">
                {brief.recommended_actions.map((line, i) => (
                  <li key={i}>{cleanArrows(line)}</li>
                ))}
              </ul>
            </div>
          </div>

          <div className="mt-6 border-t border-slate-200 pt-3 text-[11px] text-slate-500">
            Reconciled from {report.period_prev.slice(0, 7)} vs {report.period_curr.slice(0, 7)} ·{" "}
            <span className="font-mono">Verification ID: {brief.filter_hash}</span>
          </div>
        </article>

        <div className="lg:col-span-7">
          <div className="mb-3 flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-[#0F172A]">
              Attribution by {DIM_LABELS[report.dimension] ?? report.dimension}
            </h2>
            <button
              type="button"
              onClick={() =>
                downloadCsv(
                  `marginlens_rca_${report.dataset_id}_${report.dimension}.csv`,
                  ["Segment", "Prev Rate %", "Curr Rate %", "Rate Impact pp", "Mix+Int pp", "Total Impact pp"],
                  sortedSegments.map((s) => [
                    s.segment,
                    s.prev_rate_pct,
                    s.curr_rate_pct,
                    (s.rate_effect_bps / 100).toFixed(3),
                    ((s.mix_effect_bps + s.interaction_effect_bps) / 100).toFixed(3),
                    (s.total_effect_bps / 100).toFixed(3),
                  ])
                )
              }
              className="inline-flex items-center gap-1 rounded border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-600 hover:text-[#0F172A]"
            >
              <Download className="h-3 w-3" /> Export CSV
            </button>
          </div>

          <div className="max-h-[540px] overflow-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead className="sticky top-0 bg-white">
                <tr className="border-b border-slate-200 text-[11px] font-medium text-slate-500">
                  <th className="py-2 pr-3">{DIM_LABELS[report.dimension] ?? report.dimension}</th>
                  <th className="py-2 px-2 text-right">Margin Shift</th>
                  <SortableTh
                    label="Pricing / Ops"
                    active={rcSort.key === "rate_effect_bps"}
                    onClick={() => toggleRcSort("rate_effect_bps")}
                    className="py-2 px-2"
                  />
                  <SortableTh
                    label="Sales Mix"
                    active={rcSort.key === "mix_plus_inter"}
                    onClick={() => toggleRcSort("mix_plus_inter")}
                    className="py-2 px-2"
                  />
                  <SortableTh
                    label="Impact on Profit"
                    active={rcSort.key === "total_effect_bps"}
                    onClick={() => toggleRcSort("total_effect_bps")}
                    className="py-2 pl-2"
                  />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
                {sortedSegments.slice(0, 20).map((s) => {
                  const netPp = s.total_effect_bps / 100;
                  const dollarEff = totalCurrSales * (s.total_effect_bps / 10000);
                  const barPct = Math.min(100, (Math.abs(netPp) / maxAbsPp) * 100);
                  return (
                    <tr
                      key={s.segment}
                      title={`${fmtBps(s.total_effect_bps)} | Volume: ${fmtInt(s.curr_denominator)} | Share ${s.prev_share_pct.toFixed(1)}% → ${s.curr_share_pct.toFixed(1)}%`}
                      className="hover:bg-slate-50/80"
                    >
                      <td className="py-2.5 pr-3 font-sans">
                        <div className="font-medium text-[#0F172A]">{s.segment}</div>
                        <div className="mt-1 h-1 w-24 overflow-hidden rounded-full bg-slate-100">
                          <div
                            className={`h-full rounded-full ${netPp >= 0 ? "bg-emerald-500" : "bg-red-500"}`}
                            style={{ width: `${Math.max(4, barPct)}%` }}
                          />
                        </div>
                      </td>
                      <td className="py-2.5 px-2 text-right text-slate-600">
                        {s.prev_denominator === 0 ? "New" : fmtPct(s.prev_rate_pct)} →{" "}
                        {s.curr_denominator === 0 ? "Exit" : fmtPct(s.curr_rate_pct)}
                      </td>
                      <td className="py-2.5 px-2 text-right text-slate-500">
                        {fmtPp(s.rate_effect_bps)}
                      </td>
                      <td className="py-2.5 px-2 text-right text-slate-500">
                        {fmtPp(s.mix_effect_bps + s.interaction_effect_bps)}
                      </td>
                      <td
                        className={`py-2.5 pl-2 text-right font-semibold ${netPp >= 0 ? "text-emerald-600" : "text-red-600"
                          }`}
                      >
                        <div>{fmtMoneyImpact(dollarEff)}</div>
                        <div className="text-[10px] font-normal text-slate-400">
                          {fmtPp(s.total_effect_bps)}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
