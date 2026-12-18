"use client";

import React, { useEffect, useRef, useState } from "react";
import { Activity, FileText, FlaskConical, Layers } from "lucide-react";
import type {
  DataProvenanceMode,
  EconomicsMode,
  ExperimentReport,
  FunnelCohortsPayload,
  OlistLogisticsPayload,
  OverviewPayload,
  UpliftBenchmark,
} from "@/types/marginlens";
import { fetchOverviewFiltered, loadInitialBundle, STATIC_SNAPSHOT } from "@/lib/api";
import { TabUnitEconomics } from "@/components/TabUnitEconomics";
import { TabFunnelCohorts } from "@/components/TabFunnelCohorts";
import { TabExperimentsUplift } from "@/components/TabExperimentsUplift";
import { TabRootCause } from "@/components/TabRootCause";

type ActiveTab = "economics" | "funnel" | "experiments" | "root_cause";

const NAV_ITEMS: Array<{
  id: ActiveTab;
  label: string;
  title: string;
  subtitle: string;
  icon: React.ReactNode;
}> = [
  {
    id: "economics",
    label: "Profit & Margin",
    title: "Unit Economics & Margin Leaks",
    subtitle: "Sales-to-profit bridge, return bleeders & promo simulator",
    icon: <Layers className="h-4 w-4" />,
  },
  {
    id: "funnel",
    label: "Funnel & Repeat",
    title: "Shopper Funnel & Retention",
    subtitle: "Clickstream checkout drop-offs & matured repeat buyer cohorts",
    icon: <Activity className="h-4 w-4" />,
  },
  {
    id: "experiments",
    label: "Experiments & AI",
    title: "A/B Safety Audit & Smart Promo AI",
    subtitle: "6-gate test validation & causal targeting ROI",
    icon: <FlaskConical className="h-4 w-4" />,
  },
  {
    id: "root_cause",
    label: "Weekly Memo",
    title: "Verified Root-Cause Analyst",
    subtitle: "Reconciled variance breakdown & grounded executive brief",
    icon: <FileText className="h-4 w-4" />,
  },
];

export default function MarginLensPage() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("economics");
  const [provenance, setProvenance] = useState<DataProvenanceMode>("STATIC_SNAPSHOT");
  const [mode, setMode] = useState<EconomicsMode>("settled");
  const [dcFilter, setDcFilter] = useState<string>("ALL");
  const [categoryFilter, setCategoryFilter] = useState<string>("ALL");
  const [filterNote, setFilterNote] = useState<string | undefined>(undefined);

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

  useEffect(() => {
    let mounted = true;
    const initSeq = filterSeqRef.current;
    loadInitialBundle().then((res) => {
      if (!mounted) return;
      setProvenance(res.provenance);
      if (filterSeqRef.current === initSeq) {
        setOverview(res.overview);
      }
      setFunnelCohorts(res.funnelCohorts);
      setOlistLogistics(res.olistLogistics);
      setExperiments(res.experiments);
      setUplift(res.uplift);
    });
    return () => {
      mounted = false;
    };
  }, []);

  async function handleModeOrFilter(nextMode: EconomicsMode, nextDc: string, nextCat: string) {
    const seq = ++filterSeqRef.current;
    setMode(nextMode);
    setDcFilter(nextDc);
    setCategoryFilter(nextCat);
    const res = await fetchOverviewFiltered(nextMode, nextDc, nextCat, provenance);
    if (filterSeqRef.current !== seq) return;
    setOverview(res.data);
    setProvenance(res.source);
    setFilterNote(res.note);
  }

  const currentMeta = NAV_ITEMS.find((n) => n.id === activeTab) ?? NAV_ITEMS[0];
  const defaultRootCause =
    STATIC_SNAPSHOT.root_cause_presets["thelook|category|cm2_settled"] ??
    Object.values(STATIC_SNAPSHOT.root_cause_presets)[0];

  return (
    <div className="flex min-h-screen flex-col bg-white text-[#0F172A] lg:flex-row">
      {/* Persistent Left Sidebar (Linear / Stripe Sigma Shell) */}
      <aside className="flex w-full shrink-0 flex-col justify-between border-b border-slate-200 bg-slate-50/80 lg:w-[232px] lg:border-b-0 lg:border-r">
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
              <path d="M6 16.5V7.5L10.5 12L15 7.5V16.5" stroke="#FFFFFF" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" />
              <circle cx="17.5" cy="15.5" r="2" fill="#2563EB" />
            </svg>
            <div>
              <div className="text-sm font-semibold tracking-tight text-[#0F172A]">MarginLens</div>
              <div className="text-[11px] text-slate-500">Unit Economics &amp; RCA</div>
            </div>
          </div>

          <nav className="flex gap-1 overflow-x-auto px-3 pb-3 lg:flex-col lg:gap-0.5 lg:pb-0">
            {NAV_ITEMS.map((item) => {
              const active = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setActiveTab(item.id)}
                  className={`flex shrink-0 items-center gap-2.5 rounded-md px-3 py-2 text-left text-[13px] font-medium transition-colors ${
                    active
                      ? "bg-blue-50/90 text-[#1D4ED8]"
                      : "text-slate-600 hover:bg-slate-100/80 hover:text-[#0F172A]"
                  }`}
                >
                  <span className={active ? "text-[#2563EB]" : "text-slate-400"}>{item.icon}</span>
                  <span>{item.label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        {/* Quiet Data Connection Footer */}
        <div className="hidden border-t border-slate-200 px-5 py-4 lg:block">
          <div className="flex items-center gap-2 text-xs font-medium text-[#0F172A]">
            <span
              className={`h-2 w-2 rounded-full ${
                provenance === "LIVE_API" ? "bg-emerald-500" : "bg-amber-500"
              }`}
            />
            <span>{provenance === "LIVE_API" ? "Live Database" : "Offline Snapshot"}</span>
          </div>
          <div className="mt-1 text-[11px] text-slate-500">
            6 isolated datasets · {STATIC_SNAPSHOT.generated_at_utc.slice(0, 10)}
          </div>
        </div>
      </aside>

      {/* Primary Pure-White Workspace */}
      <div className="flex-1">
        <header className="border-b border-slate-200 bg-white px-6 py-4 lg:px-10">
          <div className="mx-auto flex max-w-[1200px] items-center justify-between gap-4">
            <div>
              <h1 className="text-lg font-semibold tracking-tight text-[#0F172A]">
                {currentMeta.title}
              </h1>
              <p className="text-xs text-slate-500">{currentMeta.subtitle}</p>
            </div>
            <div className="flex items-center gap-2 text-xs text-slate-500 lg:hidden">
              <span
                className={`h-2 w-2 rounded-full ${
                  provenance === "LIVE_API" ? "bg-emerald-500" : "bg-amber-500"
                }`}
              />
              <span>{provenance === "LIVE_API" ? "Live" : "Snapshot"}</span>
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
    </div>
  );
}
