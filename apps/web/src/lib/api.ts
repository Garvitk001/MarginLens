import snapshotRaw from "@/data/snapshot.json";
import type {
  DataProvenanceMode,
  EconomicsMode,
  ExperimentReport,
  FunnelCohortsPayload,
  OlistLogisticsPayload,
  OverviewPayload,
  RootCauseBundle,
  SnapshotPayload,
  UpliftBenchmark,
} from "@/types/marginlens";

// Enforces compile-time structural compatibility with exported snapshot.json (no unsafe unknown cast)
export const STATIC_SNAPSHOT: SnapshotPayload = snapshotRaw satisfies SnapshotPayload;

export const HAS_EXPLICIT_API_URL =
  typeof process !== "undefined" && Boolean(process.env.NEXT_PUBLIC_API_URL);
const RAW_API_URL =
  (typeof process !== "undefined" && process.env.NEXT_PUBLIC_API_URL) || "http://127.0.0.1:8000";
export const API_BASE_URL = RAW_API_URL.replace(/\/+$/, "");

class ApiValidationError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function fetchJsonWithTimeout<T>(url: string, init?: RequestInit, timeoutMs = 2000): Promise<T> {
  const controller = new AbortController();
  const id = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, {
      ...init,
      signal: controller.signal,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers || {}),
      },
    });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const body = (await res.json()) as { detail?: string };
        if (body?.detail) detail = body.detail;
      } catch {
        // ignore JSON parse failure on error response
      }
      if (res.status >= 400 && res.status < 500) {
        throw new ApiValidationError(res.status, detail);
      }
      throw new Error(detail);
    }
    return (await res.json()) as T;
  } finally {
    clearTimeout(id);
  }
}

export async function probeApiHealth(timeoutMs = 1500): Promise<DataProvenanceMode> {
  if (!HAS_EXPLICIT_API_URL && typeof window !== "undefined") {
    const host = window.location.hostname;
    if (host !== "localhost" && host !== "127.0.0.1") {
      return "STATIC_SNAPSHOT";
    }
  }
  try {
    const res = await fetchJsonWithTimeout<{ status: string }>(`${API_BASE_URL}/api/health`, undefined, timeoutMs);
    return res?.status === "ok" ? "LIVE_API" : "STATIC_SNAPSHOT";
  } catch {
    return "STATIC_SNAPSHOT";
  }
}

export async function loadInitialBundle(probeTimeoutMs = 1500): Promise<{
  provenance: DataProvenanceMode;
  overview: OverviewPayload;
  funnelCohorts: FunnelCohortsPayload;
  olistLogistics: OlistLogisticsPayload;
  experiments: ExperimentReport[];
  uplift: UpliftBenchmark[];
}> {
  try {
    const health = await probeApiHealth(probeTimeoutMs);
    if (health === "LIVE_API") {
      const fetchMs = probeTimeoutMs > 5000 ? 15000 : 4000;
      const [overview, funnelCohorts, olistLogistics, experiments, uplift] = await Promise.all([
        fetchJsonWithTimeout<OverviewPayload>(`${API_BASE_URL}/api/overview?mode=settled`, undefined, fetchMs),
        fetchJsonWithTimeout<FunnelCohortsPayload>(`${API_BASE_URL}/api/funnel-cohorts`, undefined, fetchMs),
        fetchJsonWithTimeout<OlistLogisticsPayload>(`${API_BASE_URL}/api/olist-logistics`, undefined, fetchMs),
        fetchJsonWithTimeout<ExperimentReport[]>(`${API_BASE_URL}/api/experiments`, undefined, fetchMs),
        fetchJsonWithTimeout<UpliftBenchmark[]>(`${API_BASE_URL}/api/uplift`, undefined, fetchMs),
      ]);
      return {
        provenance: "LIVE_API",
        overview,
        funnelCohorts,
        olistLogistics,
        experiments,
        uplift,
      };
    }
  } catch {
    // Explicit fallback to reproducible DuckDB-exported static snapshot
  }

  return {
    provenance: "STATIC_SNAPSHOT",
    overview: STATIC_SNAPSHOT.overview.settled,
    funnelCohorts: STATIC_SNAPSHOT.funnel_cohorts,
    olistLogistics: STATIC_SNAPSHOT.olist_logistics,
    experiments: STATIC_SNAPSHOT.experiments,
    uplift: STATIC_SNAPSHOT.uplift,
  };
}

export async function fetchOverviewFiltered(
  mode: EconomicsMode,
  dcName: string,
  category: string,
  provenance: DataProvenanceMode
): Promise<{ data: OverviewPayload; source: DataProvenanceMode; note?: string }> {
  if (provenance === "LIVE_API") {
    try {
      const params = new URLSearchParams({ mode });
      if (dcName !== "ALL") params.set("dc_name", dcName);
      if (category !== "ALL") params.set("category", category);
      const data = await fetchJsonWithTimeout<OverviewPayload>(
        `${API_BASE_URL}/api/overview?${params.toString()}`,
        undefined,
        3000
      );
      return { data, source: "LIVE_API" };
    } catch {
      // Fall back to static snapshot if server dropped
    }
  }
  const fallback = STATIC_SNAPSHOT.overview[mode];
  const note =
    dcName !== "ALL" || category !== "ALL"
      ? "Static snapshot holds unfiltered global totals; start FastAPI (`uvicorn apps.api.main:app`) for arbitrary DC × Category SQL cross-filtering."
      : undefined;
  return { data: fallback, source: "STATIC_SNAPSHOT", note };
}

export async function runLiveExperimentSimulation(
  req: {
    scenario: "hillstrom_mens" | "hillstrom_womens" | "uci_yr1_yr2";
    mde_relative: number;
    winsorize_policy: "auto" | "standard_control_p99" | "conditional_positive_p99" | "none";
    srm_drop_treatment_pct: number;
  },
  provenance: DataProvenanceMode
): Promise<{ report: ExperimentReport | null; error?: string }> {
  if (provenance !== "LIVE_API") {
    return {
      report: null,
      error:
        "Live A/B permutation & SRM simulation requires FastAPI (`uvicorn apps.api.main:app --port 8000`). Viewing verified precomputed benchmark below.",
    };
  }
  try {
    const report = await fetchJsonWithTimeout<ExperimentReport>(
      `${API_BASE_URL}/api/experiments/simulate`,
      { method: "POST", body: JSON.stringify(req) },
      8000
    );
    return { report };
  } catch (e) {
    return { report: null, error: e instanceof Error ? e.message : "Simulation request failed" };
  }
}

export async function runRootCauseBrief(
  req: {
    dataset_id: "thelook" | "olist";
    dimension: string;
    kpi_mode: "cm2_settled" | "cm2_proxy" | "olist_freight_pct";
    period_prev?: string;
    period_curr?: string;
    dc_name?: string;
    category?: string;
    use_llm?: boolean;
  },
  provenance: DataProvenanceMode
): Promise<{ bundle: RootCauseBundle | null; source: DataProvenanceMode; note?: string; error?: string }> {
  if (provenance === "LIVE_API") {
    try {
      const bundle = await fetchJsonWithTimeout<RootCauseBundle>(
        `${API_BASE_URL}/api/root-cause/brief`,
        { method: "POST", body: JSON.stringify(req) },
        8000
      );
      return { bundle, source: "LIVE_API" };
    } catch (e) {
      if (e instanceof ApiValidationError) {
        // Surface 4xx validation error directly; never silently mask as a different slice!
        return { bundle: null, source: "LIVE_API", error: e.message };
      }
      // Network/5xx falls back cleanly to verified preset
    }
  }
  const key = `${req.dataset_id}|${req.dimension}|${req.kpi_mode}`;
  const preset = STATIC_SNAPSHOT.root_cause_presets[key];
  if (!preset) {
    return {
      bundle: null,
      source: "STATIC_SNAPSHOT",
      error: `Preset '${key}' is not available in Static Snapshot mode.`,
    };
  }
  const hasCustomFilter =
    req.dataset_id === "thelook" && ((req.dc_name && req.dc_name !== "ALL") || (req.category && req.category !== "ALL"));
  return {
    bundle: preset,
    source: "STATIC_SNAPSHOT",
    note: hasCustomFilter
      ? "Static snapshot serves unfiltered verified presets; connect FastAPI backend for arbitrary DC/Category filtered briefs."
      : undefined,
  };
}
