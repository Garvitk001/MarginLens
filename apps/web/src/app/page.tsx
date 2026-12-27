"use client";

import React, { useEffect, useRef, useState } from "react";
import { Activity, Database, FileText, FlaskConical, Layers, X } from "lucide-react";
import type {
  DataProvenanceMode,
  EconomicsMode,
  ExperimentReport,
  FunnelCohortsPayload,
  OlistLogisticsPayload,
  OverviewPayload,
  UpliftBenchmark,
} from "@/types/marginlens";
import {
  fetchOverviewFiltered,
  HAS_EXPLICIT_API_URL,
  loadInitialBundle,
  STATIC_SNAPSHOT,
} from "@/lib/api";
import { TabUnitEconomics } from "@/components/TabUnitEconomics";
import { TabFunnelCohorts } from "@/components/TabFunnelCohorts";
import { TabExperimentsUplift } from "@/components/TabExperimentsUplift";
import { TabRootCause } from "@/components/TabRootCause";

type ActiveTab = "economics" | "funnel" | "experiments" | "root_cause";

const NAV_ITEMS: Array<{
  id: ActiveTab;
  keyHint: string;
  label: string;
  stepShort: string;
  title: string;
  subtitle: string;
  icon: React.ReactNode;
}> = [
  {
    id: "economics",
    keyHint: "1",
    label: "1. Where Profit Leaks",
    stepShort: "1. Profit Leaks",
    title: "Where Is Store Profit Leaking?",
    subtitle: "Tracks how $3.81M in sales shrinks to $200.6K net profit across returns, shipping, and fees",
    icon: <Layers className="h-4 w-4" />,
  },
  {
    id: "funnel",
    keyHint: "2",
    label: "2. Why Shoppers Leave",
    stepShort: "2. Funnel & Repeat",
    title: "Why Do Store Visitors Leave Before Buying?",
    subtitle: "Shows exactly which page loses shoppers and how many buyers return after their first order",
    icon: <Activity className="h-4 w-4" />,
  },
  {
    id: "experiments",
    keyHint: "3",
    label: "3. Which Discounts Work",
    stepShort: "3. Smart Promos",
    title: "Which Promotions Actually Make Money?",
    subtitle: "Separates profitable campaigns from wasted coupons given to shoppers who would buy anyway",
    icon: <FlaskConical className="h-4 w-4" />,
  },
  {
    id: "root_cause",
    keyHint: "4",
    label: "4. Monday Action Plan",
    stepShort: "4. Weekly Memo",
    title: "Why Did Profit Change This Month?",
    subtitle: "Explains the exact dollar drivers of profit shifts and generates a ready-to-send team memo",
    icon: <FileText className="h-4 w-4" />,
  },
];

const SCHEMA_INVENTORY = [
  { schema: "criteo", role: "Ad Uplift RCT", rows: "13,979,592 rows (250K OOF)", unit: "Conv %" },
  { schema: "rees46", role: "Clickstream Sessions", rows: "3,000,000 events · 667,503 sessions", unit: "USD" },
  { schema: "uci_retail", role: "UK Repeat Spend (CUPED)", rows: "1,067,371 rows · 5,895 repeat buyers", unit: "GBP" },
  { schema: "thelook", role: "Unit Economics & Cohorts", rows: "181,759 items · 10 warehouses", unit: "USD" },
  { schema: "olist", role: "Brazil Carrier SLA", rows: "99,441 orders · 112,650 items", unit: "BRL" },
  { schema: "hillstrom", role: "3-Arm Email RCT", rows: "64,000 randomized users", unit: "USD" },
];

export default function MarginLensPage() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("economics");
  const [provenance, setProvenance] = useState<DataProvenanceMode>("STATIC_SNAPSHOT");
  const [mode, setMode] = useState<EconomicsMode>("settled");
  const [dcFilter, setDcFilter] = useState<string>("ALL");
  const [categoryFilter, setCategoryFilter] = useState<string>("ALL");
  const [filterNote, setFilterNote] = useState<string | undefined>(undefined);
  const [isSyncing, setIsSyncing] = useState<boolean>(false);
  const [isWakingApi, setIsWakingApi] = useState<boolean>(false);
  const [showLineage, setShowLineage] = useState<boolean>(false);

  const [overview, setOverview] = useState<OverviewPayload>(STATIC_SNAPSHOT.overview.settled);
  const [funnelCohorts, setFunnelCohorts] = useState<FunnelCohortsPayload>(
    STATIC_SNAPSHOT.funnel_cohorts
  );
  const [olistLogistics, setOlistLogistics] = useState<OlistLogisticsPayload>(
    STATIC_SNAPSHOT.olist_logistics
  );
  const [experiments, setExperiments] = useState<ExperimentReport[]>(STATIC_SNAPSHOT.experiments);
  const [uplift, setUplift] = useState<UpliftBenchmark[]>(STATIC_SNAPSHOT.uplift);
  const filterSeqRef = useRef<number>(0);

  function selectTab(nextTab: ActiveTab) {
    setActiveTab(nextTab);
    if (typeof window !== "undefined") {
      const url = new URL(window.location.href);
      url.searchParams.set("tab", nextTab);
      window.history.replaceState({}, "", url.toString());
    }
  }

  useEffect(() => {
    if (typeof window !== "undefined") {
      const param = new URLSearchParams(window.location.search).get("tab");
      if (param === "economics" || param === "funnel" || param === "experiments" || param === "root_cause") {
        setActiveTab(param);
      }
    }
  }, []);

  useEffect(() => {
    let mounted = true;
    const initSeq = filterSeqRef.current;

    async function bootstrap() {
      const fastRes = await loadInitialBundle(1500);
      if (!mounted) return;
      setProvenance(fastRes.provenance);
      if (filterSeqRef.current === initSeq) {
        setOverview(fastRes.overview);
      }
      setFunnelCohorts(fastRes.funnelCohorts);
      setOlistLogistics(fastRes.olistLogistics);
      setExperiments(fastRes.experiments);
      setUplift(fastRes.uplift);

      // If NEXT_PUBLIC_API_URL is configured (e.g. Render Free Tier cold start), wake in background without blocking UI
      if (fastRes.provenance === "STATIC_SNAPSHOT" && HAS_EXPLICIT_API_URL) {
        setIsWakingApi(true);
        const wakeRes = await loadInitialBundle(45000);
        if (!mounted) return;
        setIsWakingApi(false);
        if (wakeRes.provenance === "LIVE_API") {
          setProvenance("LIVE_API");
          if (filterSeqRef.current === initSeq) {
            setOverview(wakeRes.overview);
          }
          setFunnelCohorts(wakeRes.funnelCohorts);
          setOlistLogistics(wakeRes.olistLogistics);
          setExperiments(wakeRes.experiments);
          setUplift(wakeRes.uplift);
        }
      }
    }

    bootstrap();
    return () => {
      mounted = false;
    };
  }, []);

  async function handleRetryLiveApi() {
    if (isWakingApi) return;
    const seq = filterSeqRef.current;
    setIsWakingApi(true);
    const res = await loadInitialBundle(45000);
    setIsWakingApi(false);
    setProvenance(res.provenance);
    if (res.provenance === "LIVE_API") {
      if (filterSeqRef.current === seq) {
        setOverview(res.overview);
      }
      setFunnelCohorts(res.funnelCohorts);
      setOlistLogistics(res.olistLogistics);
      setExperiments(res.experiments);
      setUplift(res.uplift);
    }
  }

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA" || e.metaKey || e.ctrlKey || e.altKey) {
        return;
      }
      const match = NAV_ITEMS.find((item) => item.keyHint === e.key);
      if (match) selectTab(match.id);
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  async function handleModeOrFilter(nextMode: EconomicsMode, nextDc: string, nextCat: string) {
    const seq = ++filterSeqRef.current;
    setMode(nextMode);
    setDcFilter(nextDc);
    setCategoryFilter(nextCat);
    setIsSyncing(true);
    const res = await fetchOverviewFiltered(nextMode, nextDc, nextCat, provenance);
    if (filterSeqRef.current !== seq) return;
    setOverview(res.data);
    setProvenance(res.source);
    setFilterNote(res.note);
    setIsSyncing(false);
  }

  const currentMeta = NAV_ITEMS.find((n) => n.id === activeTab) ?? NAV_ITEMS[0];
  const defaultRootCause =
    STATIC_SNAPSHOT.root_cause_presets["thelook|category|cm2_settled"] ??
    Object.values(STATIC_SNAPSHOT.root_cause_presets)[0];

  return (
    <div className="flex min-h-screen flex-col bg-white text-[#0F172A] lg:flex-row">
      {/* Persistent Left Sidebar */}
      <aside className="flex w-full shrink-0 flex-col justify-between border-b border-slate-200 bg-slate-50/80 lg:w-[236px] lg:border-b-0 lg:border-r">
        <div>
          <div className="flex items-center gap-2.5 px-5 py-4 lg:py-5">
            <svg
              width="24"
              height="24"
              viewBox="0 0 24 24"
              fill="none"
              xmlns="http://www.w3.org/2000/svg"
              aria-hidden="true"
              className="shrink-0"
            >
              <rect width="24" height="24" rx="5" fill="#0F172A" />
              <path
                d="M6 16.5V7.5L10.5 12L15 7.5V16.5"
                stroke="#FFFFFF"
                strokeWidth="1.75"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
              <circle cx="17.5" cy="15.5" r="2" fill="#2563EB" />
            </svg>
            <div>
              <div className="text-sm font-semibold tracking-tight text-[#0F172A]">MarginLens</div>
              <div className="text-[11px] text-slate-500">Profit &amp; Growth Advisor</div>
            </div>
          </div>

          <nav className="flex gap-1 overflow-x-auto px-3 pb-3 lg:flex-col lg:gap-0.5 lg:pb-0">
            {NAV_ITEMS.map((item) => {
              const active = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => selectTab(item.id)}
                  className={`flex shrink-0 items-center justify-between rounded-md px-3 py-2 text-left text-[13px] font-medium transition-colors ${
                    active
                      ? "bg-blue-50/90 text-[#1D4ED8]"
                      : "text-slate-600 hover:bg-slate-100/80 hover:text-[#0F172A]"
                  }`}
                >
                  <span className="flex items-center gap-2.5">
                    <span className={active ? "text-[#2563EB]" : "text-slate-400"}>{item.icon}</span>
                    <span>{item.label}</span>
                  </span>
                  <kbd className="hidden rounded border border-slate-200/80 bg-white/80 px-1.5 py-0.5 font-mono text-[10px] text-slate-400 lg:inline-block">
                    {item.keyHint}
                  </kbd>
                </button>
              );
            })}
          </nav>
        </div>

        {/* Data Connection & Lineage Trigger */}
        <div className="hidden border-t border-slate-200 px-5 py-4 lg:block">
          <div className="flex items-center justify-between gap-2 text-xs font-medium text-[#0F172A]">
            <span className="flex items-center gap-2">
              <span
                className={`h-2 w-2 rounded-full ${
                  provenance === "LIVE_API"
                    ? "bg-emerald-500"
                    : isWakingApi
                      ? "animate-pulse bg-blue-500"
                      : "bg-amber-500"
                }`}
              />
              <span>
                {provenance === "LIVE_API"
                  ? "Live Warehouse"
                  : isWakingApi
                    ? "Connecting Live API..."
                    : "Verified Snapshot"}
              </span>
            </span>
            {provenance === "STATIC_SNAPSHOT" && !isWakingApi && (
              <button
                type="button"
                onClick={handleRetryLiveApi}
                className="text-[11px] font-medium text-[#2563EB] hover:underline"
              >
                Connect
              </button>
            )}
          </div>
          <button
            type="button"
            onClick={() => setShowLineage(true)}
            className="mt-1.5 inline-flex items-center gap-1.5 text-[11px] font-medium text-slate-500 hover:text-[#2563EB]"
          >
            <Database className="h-3 w-3" />
            <span>About the datasets</span>
          </button>
        </div>
      </aside>

      {/* Primary White Workspace */}
      <div className="relative flex-1">
        {isSyncing && (
          <div className="absolute inset-x-0 top-0 z-30 h-0.5 overflow-hidden bg-blue-100">
            <div className="h-full w-1/2 animate-pulse bg-[#2563EB]" />
          </div>
        )}

        <header className="border-b border-slate-200 bg-white px-6 py-4 lg:px-10">
          <div className="mx-auto max-w-[1200px] space-y-3">
            <div className="flex items-center justify-between gap-4">
              <div>
                <h1 className="text-lg font-semibold tracking-tight text-[#0F172A]">
                  {currentMeta.title}
                </h1>
                <p className="text-xs text-slate-500">{currentMeta.subtitle}</p>
              </div>
              <div className="flex items-center gap-3 text-xs text-slate-500 lg:hidden">
                <button
                  type="button"
                  onClick={() => setShowLineage(true)}
                  className="inline-flex items-center gap-1 rounded border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-600"
                >
                  <Database className="h-3 w-3" /> Data
                </button>
                <span className="flex items-center gap-1.5">
                  <span
                    className={`h-2 w-2 rounded-full ${
                      provenance === "LIVE_API" ? "bg-emerald-500" : "bg-amber-500"
                    }`}
                  />
                  {provenance === "LIVE_API" ? "Live" : "Snapshot"}
                </span>
              </div>
            </div>

            {/* 4-Step Decision Workflow Ribbon */}
            <div className="hidden flex-wrap items-center gap-1.5 text-[11px] lg:flex">
              <span className="mr-1 font-medium text-slate-400">Workflow:</span>
              {NAV_ITEMS.map((step, idx) => {
                const isActive = step.id === activeTab;
                return (
                  <React.Fragment key={step.id}>
                    <button
                      type="button"
                      onClick={() => selectTab(step.id)}
                      className={`rounded-full px-2.5 py-0.5 font-medium transition-colors ${
                        isActive
                          ? "bg-[#0F172A] text-white"
                          : "bg-slate-100 text-slate-600 hover:bg-slate-200/70 hover:text-[#0F172A]"
                      }`}
                    >
                      {step.stepShort}
                    </button>
                    {idx < NAV_ITEMS.length - 1 && <span className="text-slate-300">→</span>}
                  </React.Fragment>
                );
              })}
            </div>
          </div>
        </header>

        <main className="mx-auto max-w-[1200px] px-6 py-7 lg:px-10">
          {activeTab === "economics" && (
            <TabUnitEconomics
              overview={overview}
              olist={olistLogistics}
              mode={mode}
              dcFilter={dcFilter}
              categoryFilter={categoryFilter}
              provenance={provenance}
              filterNote={filterNote}
              onModeChange={(nextMode) => handleModeOrFilter(nextMode, dcFilter, categoryFilter)}
              onFilterChange={(nextDc, nextCat) => handleModeOrFilter(mode, nextDc, nextCat)}
            />
          )}

          {activeTab === "funnel" && <TabFunnelCohorts data={funnelCohorts} />}

          {activeTab === "experiments" && (
            <TabExperimentsUplift
              experiments={experiments}
              uplift={uplift}
              provenance={provenance}
            />
          )}

          {activeTab === "root_cause" && (
            <TabRootCause
              initialBundle={defaultRootCause}
              dcOptions={overview.filter_options.dc_names}
              categoryOptions={overview.filter_options.categories}
              provenance={provenance}
            />
          )}
        </main>
      </div>

      {/* Data Lineage Modal */}
      {showLineage && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/30 p-4"
          onClick={() => setShowLineage(false)}
        >
          <div
            className="w-full max-w-2xl rounded-lg border border-slate-200 bg-white p-6 shadow-xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between border-b border-slate-200 pb-3">
              <div>
                <h2 className="text-base font-semibold text-[#0F172A]">
                  Data Sources &amp; Schema Isolation
                </h2>
                <p className="mt-0.5 text-xs text-slate-500">
                  Each dataset runs in its own DuckDB schema with zero cross-currency blending.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowLineage(false)}
                className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-[#0F172A]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <table className="mt-4 w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-[11px] font-medium text-slate-500">
                  <th className="py-2 pr-3">Schema</th>
                  <th className="py-2 px-3">Role</th>
                  <th className="py-2 px-3">Scale</th>
                  <th className="py-2 pl-3 text-right">Unit</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {SCHEMA_INVENTORY.map((row) => (
                  <tr key={row.schema}>
                    <td className="py-2.5 pr-3 font-mono font-semibold text-[#2563EB]">
                      {row.schema}
                    </td>
                    <td className="py-2.5 px-3 text-[#0F172A]">{row.role}</td>
                    <td className="py-2.5 px-3 font-mono text-[11px] text-slate-600">{row.rows}</td>
                    <td className="py-2.5 pl-3 text-right font-mono text-slate-500">{row.unit}</td>
                  </tr>
                ))}
              </tbody>
            </table>

            <div className="mt-4 flex items-center justify-between border-t border-slate-200 pt-3 text-xs text-slate-500">
              <span>Snapshot: {STATIC_SNAPSHOT.generated_at_utc.slice(0, 19)} UTC</span>
              <button
                type="button"
                onClick={() => setShowLineage(false)}
                className="rounded bg-[#0F172A] px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
