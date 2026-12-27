"use client";

import React, { useMemo, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Check, Play, X } from "lucide-react";
import { NoticeBanner } from "@/components/ui/NoticeBanner";
import type { DataProvenanceMode, ExperimentReport, UpliftBenchmark } from "@/types/marginlens";
import { fmtCompactUsd, fmtConfidenceFromPval, fmtInt, fmtPct, fmtPval, fmtUsd } from "@/lib/format";
import { runLiveExperimentSimulation } from "@/lib/api";

interface Props {
  experiments: ExperimentReport[];
  uplift: UpliftBenchmark[];
  provenance: DataProvenanceMode;
}

function formatExperimentTab(name: string): string {
  const low = name.toLowerCase();
  if (low.includes("mens") && low.includes("conversion")) return "Men's Email (Buy Rate)";
  if (low.includes("mens") && low.includes("spend")) return "Men's Email ($ Spend)";
  if (low.includes("womens")) return "Women's Email ($ Spend)";
  if (low.includes("uci")) return "Repeat Buyer Promo";
  return name;
}

function getVerdictMeta(verdict: string): {
  borderClass: string;
  pillClass: string;
  label: string;
} {
  switch (verdict) {
    case "SHIP":
      return {
        borderClass: "border-l-emerald-600 bg-emerald-50/40",
        pillClass: "text-emerald-700 bg-emerald-100/70",
        label: "Launch — Verified Profitable",
      };
    case "HOLD":
      return {
        borderClass: "border-l-amber-500 bg-amber-50/40",
        pillClass: "text-amber-800 bg-amber-100/70",
        label: "Wait — Needs More Data",
      };
    case "INVALID_SRM":
      return {
        borderClass: "border-l-red-600 bg-red-50/50",
        pillClass: "text-red-700 bg-red-100/80",
        label: "Stop — Broken Traffic Split",
      };
    default:
      return {
        borderClass: "border-l-red-600 bg-red-50/40",
        pillClass: "text-red-700 bg-red-100/70",
        label: "Stop — Loses Profit",
      };
  }
}

function getBucketDisplay(bucket: string, observedUplift: number): { title: string; note: string } {
  switch (bucket) {
    case "Persuadables":
      return { title: "Needs Coupon to Buy", note: "Highest incremental return on offer" };
    case "Sure Things":
      return { title: "Buys Even Without Coupon", note: "Already high repeat rate — save promo cost" };
    case "Lost Causes":
      return { title: "Won't Buy Either Way", note: "Minimal response — skip outreach" };
    default:
      return observedUplift < 0
        ? { title: "Hurts Conversion", note: "Discount reduced observed buying" }
        : { title: "Low-Priority Tail", note: "Lowest predicted score" };
  }
}

function formatUpliftTabLabel(u: UpliftBenchmark): string {
  const isCriteo = u.dataset_name.toLowerCase().includes("criteo");
  const isHillstrom = u.dataset_name.toLowerCase().includes("hillstrom");
  if (isCriteo) {
    return u.model_type === "t_learner" ? "Ad Retargeting (Recommended)" : "Ad Retargeting (DR Model)";
  }
  if (isHillstrom) {
    return u.model_type === "dr_learner" ? "Email Campaign (DR Model)" : "Email Campaign (Flat Lift)";
  }
  return `${u.dataset_name.split("(")[0].trim()} (${u.model_type})`;
}

export function TabExperimentsUplift({ experiments, uplift, provenance }: Props) {
  const [selectedExpIdx, setSelectedExpIdx] = useState<number>(0);
  const [liveReport, setLiveReport] = useState<ExperimentReport | null>(null);
  const [showStressControls, setShowStressControls] = useState<boolean>(false);
  const [showTechnicalStats, setShowTechnicalStats] = useState<boolean>(false);
  const [simScenario, setSimScenario] = useState<"hillstrom_mens" | "hillstrom_womens" | "uci_yr1_yr2">(
    "hillstrom_mens"
  );
  const [simMde, setSimMde] = useState<number>(0.25);
  const [simPolicy, setSimPolicy] = useState<
    "auto" | "standard_control_p99" | "conditional_positive_p99" | "none"
  >("conditional_positive_p99");
  const [simSrmDrop, setSimSrmDrop] = useState<number>(0);
  const [simLoading, setSimLoading] = useState<boolean>(false);
  const [simNote, setSimNote] = useState<string | null>(null);

  const preferredIdx = uplift.findIndex(
    (u) => u.heterogeneity_detected && u.model_type === "t_learner"
  );
  const fallbackIdx = uplift.findIndex((u) => u.heterogeneity_detected);
  const defaultUpliftIdx = Math.max(0, preferredIdx >= 0 ? preferredIdx : fallbackIdx);
  const [selectedUpliftIdx, setSelectedUpliftIdx] = useState<number>(defaultUpliftIdx);
  const [targetDecile, setTargetDecile] = useState<number>(
    uplift[defaultUpliftIdx]?.optimal_target_pct || 100
  );

  const activeExperiment = liveReport ?? experiments[selectedExpIdx] ?? experiments[0];
  const activeUplift = uplift[selectedUpliftIdx] ?? uplift[0];

  const isConversionExp =
    (activeExperiment.final_primary?.metric_name ?? activeExperiment.experiment_name)
      .toLowerCase()
      .includes("conversion");

  const isSpendUplift =
    activeUplift.outcome_unit === "usd" ||
    activeUplift.dataset_name.includes("$") ||
    activeUplift.dataset_name.toLowerCase().includes("spend");

  function fmtMetricDelta(val: number): string {
    const sign = val > 0 ? "+" : val < 0 ? "-" : "";
    if (isConversionExp) {
      return `${sign}${(Math.abs(val) * 100).toFixed(2)} pp`;
    }
    return `${sign}${fmtUsd(Math.abs(val), 2)}`;
  }

  function fmtUpliftVal(val: number): string {
    const sign = val > 0 ? "+" : val < 0 ? "-" : "";
    if (isSpendUplift) {
      return `${sign}${fmtUsd(Math.abs(val), 2)}`;
    }
    return `${sign}${(Math.abs(val) * 100).toFixed(2)} pp`;
  }

  const activeDecileRow = useMemo(() => {
    const match = activeUplift.qini_curve.find((q) => q.decile_pct === targetDecile);
    return match ?? activeUplift.qini_curve[activeUplift.qini_curve.length - 1];
  }, [activeUplift, targetDecile]);

  const totalWinsorizedRows =
    activeExperiment.winsorization.clipped_control_count +
    activeExperiment.winsorization.clipped_treatment_count;
  const totalEvalN =
    activeExperiment.power.observed_n_control + activeExperiment.power.observed_n_treatment;
  const winsorizedPct = totalEvalN > 0 ? (totalWinsorizedRows / totalEvalN) * 100 : 0;
  const verdictMeta = getVerdictMeta(activeExperiment.verdict);

  async function handleRunSim() {
    setSimLoading(true);
    setSimNote(null);
    const res = await runLiveExperimentSimulation(
      {
        scenario: simScenario,
        mde_relative: simMde,
        winsorize_policy: simPolicy,
        srm_drop_treatment_pct: simSrmDrop,
      },
      provenance
    );
    if (res.report) {
      setLiveReport(res.report);
    } else if (res.error) {
      setSimNote(res.error);
    }
    setSimLoading(false);
  }

  // Plain-English safety checks with optional statistical details
  const gateRows = [
    {
      name: "1. Traffic Split Check",
      ok: activeExperiment.srm.passed,
      statusText: activeExperiment.srm.passed ? "Pass" : "Failed",
      summary: activeExperiment.srm.passed
        ? "Control and test groups received the exact intended split."
        : "Severe split imbalance detected — stop and inspect tracking bug.",
      detail: `p=${fmtPval(activeExperiment.srm.p_value)}, chi2=${activeExperiment.srm.chi2_stat.toFixed(2)}`,
    },
    {
      name: "2. Audience Size Check",
      ok: !activeExperiment.power.is_underpowered,
      statusText: activeExperiment.power.is_underpowered ? "Small Sample" : "Pass",
      summary: activeExperiment.power.is_underpowered
        ? `${fmtPct(activeExperiment.power.estimated_power * 100, 0)} detection power — reliably spots large swings only.`
        : `${fmtPct(activeExperiment.power.estimated_power * 100, 0)} detection power achieved.`,
      detail: `N=${fmtInt(activeExperiment.power.observed_n_control)} vs ${fmtInt(activeExperiment.power.observed_n_treatment)}`,
    },
    {
      name: "3. Outlier Order Capping",
      ok: true,
      statusText: activeExperiment.winsorization.applied ? "Applied" : "Not Needed",
      summary:
        activeExperiment.winsorization.cap_value !== null
          ? `Top 1% bulk orders capped at ${fmtUsd(activeExperiment.winsorization.cap_value)} so outliers don't skew average.`
          : "Yes/no conversion metric — no dollar outliers to cap.",
      detail: `${fmtInt(totalWinsorizedRows)} rows (${winsorizedPct.toFixed(2)}%)`,
    },
    {
      name: "4. Pre-Campaign Spend Adjustment",
      ok: true,
      statusText: activeExperiment.cuped.applied ? `${activeExperiment.cuped.variance_reduction_pct.toFixed(0)}% Less Noise` : "Standby",
      summary: activeExperiment.cuped.applied
        ? `Cut measurement noise by ${activeExperiment.cuped.variance_reduction_pct.toFixed(1)}% using prior purchase history.`
        : "Prior spend correlation low — used standard group comparison.",
      detail: `CUPED r=${activeExperiment.cuped.pearson_r.toFixed(2)}, theta=${activeExperiment.cuped.theta.toFixed(3)}`,
    },
    {
      name: "5. Return & Margin Guardrails",
      ok: !activeExperiment.guardrails.some((g) => g.breached),
      statusText: activeExperiment.guardrails.some((g) => g.breached) ? "Breach" : "Clear",
      summary:
        activeExperiment.guardrails.length === 0
          ? "No return rate or margin degradation detected."
          : activeExperiment.guardrails.map((g) => `${g.metric_name}: ${g.reason}`).join("; "),
      detail: `${activeExperiment.guardrails.length} checked`,
    },
    {
      name: "6. Channel & Region Consistency",
      ok: !activeExperiment.simpson_warning,
      statusText: activeExperiment.simpson_warning ? "Reversal" : "Aligned",
      summary: activeExperiment.simpson_warning
        ? "Lift reverses inside a key subgroup — review breakdown table."
        : "Result holds consistently across marketing channels and regions.",
      detail: `${activeExperiment.segment_slices.length} subgroups`,
    },
  ];

  return (
    <div className="space-y-10">
      {/* PART A: 6-Gate Experiment Workbench */}
      <section className="space-y-6">
        {/* Flush Experiment Selector Tabs */}
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 pb-3">
          <div className="flex flex-wrap gap-5">
            {experiments.map((exp, idx) => (
              <button
                key={exp.experiment_name}
                type="button"
                onClick={() => {
                  setLiveReport(null);
                  setSelectedExpIdx(idx);
                  setSimNote(null);
                }}
                className={`-mb-[13px] border-b-2 pb-3 text-[13px] font-medium transition-colors ${
                  !liveReport && selectedExpIdx === idx
                    ? "border-[#2563EB] text-[#0F172A]"
                    : "border-transparent text-slate-500 hover:text-[#0F172A]"
                }`}
              >
                {formatExperimentTab(exp.experiment_name)}
              </button>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {liveReport && (
              <span className="text-xs font-medium text-[#2563EB]">Live Simulation</span>
            )}
            <button
              type="button"
              onClick={() => setShowTechnicalStats((v) => !v)}
              className={`rounded border px-2.5 py-1 text-xs font-medium transition-colors ${
                showTechnicalStats
                  ? "border-blue-200 bg-blue-50 text-[#1D4ED8]"
                  : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
              }`}
            >
              {showTechnicalStats ? "Hide Analyst Audit" : "Analyst Audit (Stats)"}
            </button>
            {showTechnicalStats && (
              <button
                type="button"
                onClick={() => setShowStressControls((v) => !v)}
                className="rounded border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                {showStressControls ? "Hide Stress-Test" : "Stress-Test"}
              </button>
            )}
          </div>
        </div>

        {/* Verdict Hero Row */}
        <div
          className={`flex flex-wrap items-center justify-between gap-4 rounded-r-md border border-slate-200 border-l-4 px-5 py-4 ${verdictMeta.borderClass}`}
        >
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <span className={`rounded px-2 py-0.5 text-xs font-semibold ${verdictMeta.pillClass}`}>
                {verdictMeta.label}
              </span>
              <h2 className="text-sm font-semibold text-[#0F172A]">
                {activeExperiment.experiment_name}
              </h2>
            </div>
            <p className="mt-1 text-xs text-slate-600">
              {activeExperiment.verdict_reasons.join(" · ")}
            </p>
          </div>

          {activeExperiment.final_primary ? (
            <div className="text-right">
              <div
                className={`font-mono text-2xl font-semibold tabular-nums ${
                  activeExperiment.final_primary.absolute_lift < 0
                    ? "text-red-600"
                    : activeExperiment.verdict === "HOLD"
                      ? "text-amber-700"
                      : "text-emerald-700"
                }`}
              >
                {fmtMetricDelta(activeExperiment.final_primary.absolute_lift)}{" "}
                <span className="text-sm font-medium">
                  ({activeExperiment.final_primary.relative_lift_pct >= 0 ? "+" : ""}
                  {activeExperiment.final_primary.relative_lift_pct.toFixed(1)}%)
                </span>
              </div>
              <div className="text-xs text-slate-600">
                {activeExperiment.verdict === "HOLD"
                  ? "Underpowered / Review Needed"
                  : fmtConfidenceFromPval(activeExperiment.final_primary.p_value_welch)}
                {showTechnicalStats && (
                  <span className="ml-2 font-mono text-[11px] text-slate-500">
                    (p={fmtPval(activeExperiment.final_primary.p_value_welch)})
                  </span>
                )}
              </div>
              {showTechnicalStats && (() => {
                const fp = activeExperiment.final_primary;
                const maxBound = Math.max(
                  Math.abs(fp.ci_95_low),
                  Math.abs(fp.ci_95_high),
                  1e-6
                );
                const toPct = (v: number) => 50 + (v / (maxBound * 1.15)) * 45;
                const leftPct = Math.max(5, Math.min(95, toPct(fp.ci_95_low)));
                const rightPct = Math.max(5, Math.min(95, toPct(fp.ci_95_high)));
                const dotPct = Math.max(5, Math.min(95, toPct(fp.absolute_lift)));
                const crossesZero = fp.ci_95_low <= 0 && fp.ci_95_high >= 0;
                return (
                  <div className="mt-2 ml-auto w-56">
                    <div className="relative h-3 w-full rounded bg-white/80 ring-1 ring-slate-200">
                      <div className="absolute inset-y-0 left-1/2 w-px bg-slate-400" />
                      <div
                        className={`absolute top-1.5 h-0.5 ${
                          crossesZero ? "bg-amber-600" : fp.absolute_lift >= 0 ? "bg-emerald-600" : "bg-red-600"
                        }`}
                        style={{
                          left: `${Math.min(leftPct, rightPct)}%`,
                          width: `${Math.max(2, Math.abs(rightPct - leftPct))}%`,
                        }}
                      />
                      <div
                        className={`absolute top-1 h-1.5 w-1.5 -translate-x-1/2 rounded-full ${
                          crossesZero ? "bg-amber-600" : fp.absolute_lift >= 0 ? "bg-emerald-600" : "bg-red-600"
                        }`}
                        style={{ left: `${dotPct}%` }}
                      />
                    </div>
                    <div className="mt-0.5 flex justify-between font-mono text-[10px] text-slate-500 tabular-nums">
                      <span>95% CI [{fmtMetricDelta(fp.ci_95_low)}</span>
                      <span>{fmtMetricDelta(fp.ci_95_high)}]</span>
                    </div>
                  </div>
                );
              })()}
            </div>
          ) : (
            <div className="text-right font-mono text-sm font-semibold text-red-700">
              Lift readout blocked (Fix SRM skew first)
            </div>
          )}
        </div>

        {/* Collapsible Stress-Test / Re-Evaluation Toolbar */}
        {showStressControls && (
          <div className="grid grid-cols-1 gap-4 rounded-lg border border-slate-200 bg-slate-50/70 p-4 md:grid-cols-5 md:items-end">
          <div>
            <label className="block text-[11px] font-medium text-slate-600">Scenario</label>
            <select
              value={simScenario}
              onChange={(e) => setSimScenario(e.target.value as typeof simScenario)}
              className="mt-1 h-8 w-full rounded border border-slate-200 bg-white px-2 text-xs text-[#0F172A]"
            >
              <option value="hillstrom_mens">Mens Email (Spend)</option>
              <option value="hillstrom_womens">Womens Email (Spend)</option>
              <option value="uci_yr1_yr2">Repeat Buyers (CUPED)</option>
            </select>
          </div>
          <div>
            <label className="block text-[11px] font-medium text-slate-600">Outlier Capping</label>
            <select
              value={simPolicy}
              onChange={(e) => setSimPolicy(e.target.value as typeof simPolicy)}
              className="mt-1 h-8 w-full rounded border border-slate-200 bg-white px-2 text-xs text-[#0F172A]"
            >
              <option value="conditional_positive_p99">Cap Top 1% Buyers</option>
              <option value="standard_control_p99">Cap Top 1% Overall</option>
              <option value="auto">Auto Select</option>
              <option value="none">No Cap</option>
            </select>
          </div>
          <div>
            <div className="mb-1.5 flex justify-between text-[11px] font-medium text-slate-600">
              <span>Target Lift</span>
              <span className="font-mono text-[#0F172A]">{(simMde * 100).toFixed(0)}%</span>
            </div>
            <input
              type="range"
              min={0.05}
              max={0.5}
              step={0.05}
              value={simMde}
              onChange={(e) => setSimMde(parseFloat(e.target.value))}
              className="ml-slider"
            />
          </div>
          <div>
            <div className="mb-1.5 flex justify-between text-[11px] font-medium text-slate-600">
              <span>Inject Split Bug</span>
              <span className="font-mono text-red-600">{simSrmDrop.toFixed(0)}%</span>
            </div>
            <input
              type="range"
              min={0}
              max={20}
              step={2}
              value={simSrmDrop}
              onChange={(e) => setSimSrmDrop(parseFloat(e.target.value))}
              className="ml-slider danger"
            />
          </div>
          <button
            type="button"
            disabled={simLoading}
            onClick={handleRunSim}
            className="inline-flex h-8 items-center justify-center gap-1.5 rounded bg-[#2563EB] px-3 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" />
            {simLoading ? "Running..." : "Evaluate Test"}
          </button>
        </div>
        )}

        {simNote && <NoticeBanner>{simNote}</NoticeBanner>}

        {/* Plain-English 4-Badge Executive Safety Summary */}
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div className="rounded-md border border-slate-200 bg-white px-3.5 py-2.5 text-xs">
            <div className="text-[11px] text-slate-500">Fair Audience Split</div>
            <div className={`mt-1 font-semibold ${activeExperiment.srm.passed ? "text-emerald-700" : "text-red-600"}`}>
              {activeExperiment.srm.passed ? "Pass (Balanced)" : "Failed (Skewed)"}
            </div>
          </div>
          <div className="rounded-md border border-slate-200 bg-white px-3.5 py-2.5 text-xs">
            <div className="text-[11px] text-slate-500">Shoppers Tested</div>
            <div className={`mt-1 font-semibold ${!activeExperiment.power.is_underpowered ? "text-emerald-700" : "text-amber-700"}`}>
              {fmtInt(totalEvalN)} {!activeExperiment.power.is_underpowered ? "(Sufficient)" : "(Small Sample)"}
            </div>
          </div>
          <div className="rounded-md border border-slate-200 bg-white px-3.5 py-2.5 text-xs">
            <div className="text-[11px] text-slate-500">Returns &amp; Margin Safe</div>
            <div className={`mt-1 font-semibold ${!activeExperiment.guardrails.some((g) => g.breached) ? "text-emerald-700" : "text-red-600"}`}>
              {!activeExperiment.guardrails.some((g) => g.breached) ? "Yes (No Spike)" : "No (Breach)"}
            </div>
          </div>
          <div className="rounded-md border border-slate-200 bg-white px-3.5 py-2.5 text-xs">
            <div className="text-[11px] text-slate-500">Consistent Across Channels</div>
            <div className={`mt-1 font-semibold ${!activeExperiment.simpson_warning ? "text-emerald-700" : "text-amber-700"}`}>
              {!activeExperiment.simpson_warning ? "Yes (Holds)" : "Mixed by Channel"}
            </div>
          </div>
        </div>

        {/* Detailed 6-Gate Statistical Audit Table + Subgroups (Shown in Analyst Audit Mode) */}
        {showTechnicalStats && (
        <div className="grid grid-cols-1 gap-8 rounded-lg border border-slate-200 bg-slate-50/40 p-5 lg:grid-cols-12">
          <div className={activeExperiment.segment_slices.length > 0 ? "lg:col-span-7" : "lg:col-span-12"}>
            <h3 className="mb-2.5 text-sm font-semibold text-[#0F172A]">Campaign Safety Checklist</h3>
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-[11px] font-medium text-slate-500">
                  <th className="py-2 pr-3">Check</th>
                  <th className="py-2 px-2">Status</th>
                  <th className="py-2 px-3">What It Means</th>
                  {showTechnicalStats && <th className="py-2 pl-2 text-right">Stat Detail</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {gateRows.map((g) => (
                  <tr key={g.name} className="hover:bg-slate-50/80">
                    <td className="py-2.5 pr-3 font-medium text-[#0F172A]">{g.name}</td>
                    <td className="py-2.5 px-2">
                      <span
                        className={`inline-flex items-center gap-1 font-medium ${
                          g.statusText === "Failed" || g.statusText === "Breach"
                            ? "text-red-600"
                            : g.ok
                              ? "text-emerald-600"
                              : "text-amber-700"
                        }`}
                      >
                        {g.statusText === "Failed" || g.statusText === "Breach" ? (
                          <X className="h-3.5 w-3.5" />
                        ) : (
                          <Check className="h-3.5 w-3.5" />
                        )}
                        {g.statusText}
                      </span>
                    </td>
                    <td className="py-2.5 px-3 text-slate-600">{g.summary}</td>
                    {showTechnicalStats && (
                      <td className="py-2.5 pl-2 text-right font-mono text-[11px] text-slate-500 tabular-nums">
                        {g.detail}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {activeExperiment.segment_slices.length > 0 && (
            <div className="lg:col-span-5">
              <h3 className="mb-2.5 text-sm font-semibold text-[#0F172A]">Subgroup Breakdown</h3>
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-[11px] font-medium text-slate-500">
                    <th className="py-2 pr-2">Subgroup</th>
                    <th className="py-2 px-2 text-right">Share</th>
                    <th className="py-2 px-2 text-right">Impact</th>
                    <th className="py-2 pl-2 text-right">Matches</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
                  {activeExperiment.segment_slices.map((sl, i) => (
                    <tr key={i} className="hover:bg-slate-50/80">
                      <td className="py-2.5 pr-2 font-sans text-[#0F172A]">
                        <span className="font-medium">{sl.segment}</span>{" "}
                        <span className="text-[11px] text-slate-400">({sl.dimension})</span>
                      </td>
                      <td className="py-2.5 px-2 text-right text-slate-500">
                        {sl.share_pct.toFixed(1)}%
                      </td>
                      <td
                        className={`py-2.5 px-2 text-right font-medium ${
                          sl.absolute_lift >= 0 ? "text-emerald-600" : "text-red-600"
                        }`}
                      >
                        {fmtMetricDelta(sl.absolute_lift)}
                      </td>
                      <td className="py-2.5 pl-2 text-right font-sans">
                        {sl.reverses_overall ? (
                          <span className="font-semibold text-amber-700">Reverses</span>
                        ) : (
                          <span className="text-emerald-600">Yes</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
        )}
      </section>

      {/* PART B: Targeted Promo Allocation */}
      <section className="border-t border-slate-200 pt-8 space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 pb-3">
          <div>
            <h2 className="text-sm font-semibold text-[#0F172A]">
              Who Actually Needs a Promotion?
            </h2>
            <p className="text-xs text-slate-500">
              Ranks shoppers by incremental lift so discounts go only to buyers who would not convert otherwise.
            </p>
          </div>
          <div className="flex flex-wrap gap-5">
            {uplift.map((u, idx) => (
              <button
                key={`${u.dataset_name}-${u.model_type}`}
                type="button"
                onClick={() => {
                  setSelectedUpliftIdx(idx);
                  setTargetDecile(u.optimal_target_pct > 0 ? u.optimal_target_pct : 100);
                }}
                className={`-mb-[13px] border-b-2 pb-3 text-[13px] font-medium transition-colors ${
                  selectedUpliftIdx === idx
                    ? "border-[#2563EB] text-[#0F172A]"
                    : "border-transparent text-slate-500 hover:text-[#0F172A]"
                }`}
              >
                {formatUpliftTabLabel(u)}
              </button>
            ))}
          </div>
        </div>

        {/* Plain-English Targeting Recommendation Banner */}
        <div className="grid grid-cols-1 gap-6 border-b border-slate-200 pb-6 lg:grid-cols-12 lg:items-center">
          <div className="lg:col-span-6">
            <div className="text-xs font-medium uppercase tracking-wide text-slate-500">
              {activeUplift.heterogeneity_detected
                ? "Verified Targeting Opportunity"
                : "No Reliable Audience Split Detected"}
            </div>
            <p className="mt-1.5 text-sm leading-relaxed text-[#0F172A]">
              {activeUplift.heterogeneity_detected ? (
                <>
                  Messaging everyone loses money (<span className="font-mono font-medium text-red-600">{fmtUsd(activeUplift.blanket_net_margin)}</span>). Limiting outreach to the <span className="font-semibold text-emerald-700">Top {activeUplift.optimal_target_pct}%</span> turns net profit to <span className="font-mono font-semibold text-emerald-700">{fmtUsd(activeUplift.optimal_net_margin)}</span> (a <span className="font-mono font-semibold">+{fmtUsd(activeUplift.incremental_gain_vs_blanket)}</span> swing).
                </>
              ) : (
                <>
                  Customer lift looks uniform across segments (<span className="font-mono">{fmtInt(activeUplift.n_users)}</span> tested). Do not split this audience by model score — send blanket (<span className="font-mono">{fmtUsd(activeUplift.blanket_net_margin)}</span>) or hold.
                </>
              )}
            </p>
            {showTechnicalStats && (
              <div className="mt-2 font-mono text-[11px] text-slate-500">
                AUUC {activeUplift.qini_auuc.toFixed(5)} | Placebo Z-score {activeUplift.signal_to_noise_z.toFixed(2)}σ | Overlap {activeUplift.positivity_overlap_pct}%
              </div>
            )}
          </div>

          <div className="grid grid-cols-2 gap-6 border-t border-slate-100 pt-4 lg:col-span-6 lg:border-t-0 lg:border-l lg:border-slate-200 lg:pl-8 lg:pt-0">
            <div>
              <div className="text-xs font-medium text-slate-500">Recommended Reach</div>
              <div className="mt-1 font-mono text-2xl font-semibold text-[#0F172A] tabular-nums">
                {activeUplift.heterogeneity_detected
                  ? `Top ${activeUplift.optimal_target_pct}%`
                  : `${activeUplift.optimal_target_pct}% (All)`}
              </div>
              <div className="mt-0.5 text-xs text-slate-500">
                Send cost: {fmtUsd(activeUplift.contact_cost_per_user)}/user
              </div>
            </div>
            <div>
              <div className="text-xs font-medium text-slate-500">Saved vs. Blanket Blast</div>
              <div
                className={`mt-1 font-mono text-2xl font-semibold tabular-nums ${
                  activeUplift.heterogeneity_detected && activeUplift.incremental_gain_vs_blanket > 0
                    ? "text-emerald-600"
                    : "text-slate-600"
                }`}
              >
                +{fmtUsd(activeUplift.incremental_gain_vs_blanket)}
              </div>
              <div className="mt-0.5 text-xs text-slate-500">
                {activeUplift.heterogeneity_detected ? "Verified incremental gain" : "No noise overfitting"}
              </div>
            </div>
          </div>
        </div>

        {/* Chart + Decile Cutoff Panel */}
        <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
          <div className="lg:col-span-7">
            <div className="mb-3 flex items-baseline justify-between">
              <h3 className="text-sm font-semibold text-[#0F172A]">
                Targeted Net Profit vs 100% Blanket Campaign
              </h3>
              <span className="text-xs text-slate-500">By predicted persuadability decile</span>
            </div>
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart
                  data={activeUplift.qini_curve}
                  margin={{ top: 8, right: 12, left: 0, bottom: 4 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
                  <XAxis
                    dataKey="decile_pct"
                    tick={{ fontSize: 11, fill: "#64748B" }}
                    axisLine={{ stroke: "#E2E8F0" }}
                    tickLine={false}
                    tickFormatter={(v: number) => `${v}%`}
                  />
                  <YAxis
                    tick={{ fontSize: 11, fill: "#64748B" }}
                    axisLine={false}
                    tickLine={false}
                    tickFormatter={(v: number) => fmtCompactUsd(v)}
                  />
                  <Tooltip
                    formatter={(v: number, name: string) => [fmtUsd(v), name]}
                    labelFormatter={(l: number) => `Top ${l}% Targeted`}
                    contentStyle={{
                      backgroundColor: "#FFFFFF",
                      borderColor: "#E2E8F0",
                      borderRadius: "6px",
                      fontSize: "12px",
                    }}
                  />
                  <ReferenceLine x={targetDecile} stroke="#2563EB" strokeDasharray="3 3" />
                  <Line
                    type="monotone"
                    dataKey="targeted_net_margin"
                    name="Smart Targeting Profit"
                    stroke="#059669"
                    strokeWidth={2}
                    dot={{ r: 3 }}
                    isAnimationActive={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="blanket_net_margin"
                    name="100% Blanket Profit"
                    stroke="#94A3B8"
                    strokeWidth={1.5}
                    strokeDasharray="4 4"
                    dot={false}
                    isAnimationActive={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="space-y-5 lg:col-span-5">
            <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4">
              {!activeUplift.heterogeneity_detected && (
                <div className="mb-3 rounded border-l-2 border-amber-500 bg-amber-50/80 px-2.5 py-1.5 text-[11px] text-amber-900">
                  Placebo signal below 2σ ({activeUplift.signal_to_noise_z.toFixed(2)}σ) — do not split audience on model noise; use 100% blanket or hold.
                </div>
              )}
              <div className="mb-2 flex justify-between text-xs">
                <span className="font-semibold text-[#0F172A]">Target Top Audience</span>
                <span className="font-mono font-semibold text-[#2563EB]">Top {targetDecile}%</span>
              </div>
              <input
                type="range"
                min={10}
                max={100}
                step={10}
                disabled={!activeUplift.heterogeneity_detected}
                value={targetDecile}
                onChange={(e) => setTargetDecile(parseInt(e.target.value, 10))}
                className="ml-slider disabled:cursor-not-allowed disabled:opacity-40"
              />
              <div className="mt-3 divide-y divide-slate-200 text-xs font-mono tabular-nums">
                <div className="flex justify-between py-1.5">
                  <span className="font-sans text-slate-600">Users Messaged</span>
                  <span className="font-semibold text-[#0F172A]">
                    {fmtInt(activeDecileRow.targeted_users)}
                  </span>
                </div>
                <div className="flex justify-between py-1.5">
                  <span className="font-sans text-slate-600">Targeted Net Margin</span>
                  <span className="font-semibold text-emerald-600">
                    {fmtUsd(activeDecileRow.targeted_net_margin)}
                  </span>
                </div>
                <div className="flex justify-between py-1.5">
                  <span className="font-sans font-medium text-[#0F172A]">Gain vs 100% Blanket</span>
                  <span
                    className={`font-semibold ${
                      activeDecileRow.targeted_net_margin - activeDecileRow.blanket_net_margin >= 0
                        ? "text-emerald-600"
                        : "text-red-600"
                    }`}
                  >
                    {fmtUsd(activeDecileRow.targeted_net_margin - activeDecileRow.blanket_net_margin)}
                  </span>
                </div>
              </div>
            </div>

            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-[11px] font-medium text-slate-500">
                  <th className="py-1.5">Customer Segment</th>
                  <th className="py-1.5 text-right">Share</th>
                  <th className="py-1.5 text-right">Observed Lift</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
                {activeUplift.buckets.map((b) => {
                  const disp = getBucketDisplay(b.bucket, b.observed_uplift);
                  return (
                    <tr key={b.bucket}>
                      <td className="py-2 pr-2 font-sans">
                        <div className="font-medium text-[#0F172A]">{disp.title}</div>
                        <div className="text-[11px] text-slate-500">{disp.note}</div>
                      </td>
                      <td className="py-2 text-right text-slate-500">{fmtPct(b.share_pct, 1)}</td>
                      <td
                        className={`py-2 text-right font-medium ${
                          b.observed_uplift >= 0 ? "text-emerald-600" : "text-red-600"
                        }`}
                      >
                        {fmtUpliftVal(b.observed_uplift)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            {activeUplift.model_type === "dr_learner" &&
              activeUplift.heterogeneity_detected &&
              activeUplift.buckets.some(
                (b) => b.bucket === "Sleeping Dogs" && b.observed_uplift > 0.5
              ) && (
                <p className="text-[11px] leading-relaxed text-slate-500">
                  Note: Propensity-weighted DR isolates a high-variance tail subgroup; switch to T-Learner for monotonic tier ordering.
                </p>
              )}
          </div>
        </div>
      </section>
    </div>
  );
}
