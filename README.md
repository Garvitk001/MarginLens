# MarginLens

**Domain-Isolated E-Commerce Profit Leakage, Clickstream Funnel, CUPED Experimentation, Causal Promo Uplift, and Zero-Hallucination Root-Cause Platform.**

- **Live Web App (Vercel):** [margin-lens-nine.vercel.app](https://margin-lens-nine.vercel.app)
- **Live API Docs (Render):** [marginlens-api-in9n.onrender.com/docs](https://marginlens-api-in9n.onrender.com/docs)
- **Architecture Specification:** [docs/architecture_spec.md](docs/architecture_spec.md)

MarginLens closes the full analytics-to-decision loop across **6 real e-commerce, logistics, clickstream, and RCT datasets** (~18M+ raw rows converted out-of-core to ZSTD Parquet & DuckDB) without cross-schema contamination, cross-currency blending, or ungrounded LLM math.

---

## Architecture & Strict Schema Isolation

Every dataset lives in its own isolated schema inside `data/marginlens.duckdb` enforced at runtime by `assert_no_cross_schema_sql()` ([src/marginlens/db.py](src/marginlens/db.py)) and [config/domains.yaml](config/domains.yaml).

```mermaid
flowchart LR
    RAW["6 Real Datasets (ZSTD Parquet)"] --> DUCK["DuckDB Warehouse (6 Isolated Schemas)"]
    DUCK --> MARTS["Phase 2: Star Schema Marts & 30m Sessionization"]
    MARTS --> PBI["Phase 3: 12 Power BI CSVs + DAX Suite"]
    DUCK --> STATS["Phase 4: 6-Gate A/B Engine + Uplift (DR / T-Learner)"]
    MARTS --> RCA["Phase 5: Mix-Shift Decomposer + Entity-Value Verifier"]
    STATS --> API["FastAPI Backend (apps/api on Render)"]
    RCA --> API
    API --> WEB["Next.js 4-Tab Executive UI (apps/web on Vercel)"]
    API -. "Reproducible Fallback" .-> SNAP["snapshot.json (330.1 KB, 9 Presets)"]
```

| Schema | Domain Role | Key Invariant / Leakage Guard |
| :--- | :--- | :--- |
| `thelook` | Unit Economics (`CM1 -> CM2`), Split-DC Freight, 90-Day Cohorts | Separates `Completed Settled` (`$3.81M` GMV) from `Incl. In-Transit` (`$7.07M`), flags partial trailing month (`2024-01`) in trends while excluding it from MoM Mix-Shift, and flags modeled shipping/PG fees |
| `rees46` | Clickstream Session Funnel (`3M` events, `667,503` clean sessions) | Strips `>100`-event bot sessions; separates sequential `View -> Cart -> Purchase` (`3.60%` / `54.02%`) from 1-Click Express direct buys (`24,835`) |
| `olist` | Brazil Real Logistics & Review SLA (`99,441` orders, `BRL`) | Strict BRL currency isolation; exact calendar-day SLA review cliff (`11.32%` On-Time vs `61.32%` Late `1-2*`) |
| `hillstrom` | Real Email Campaign RCT (`64,000` users, 3 arms) | 6-Gate A/B validation + `conditional_positive_p99` winsorization + 25-draw Placebo permutation gate |
| `uci_retail` | Real UK Repeat Buyer Spend (`5,942` repeat buyers Yr1->Yr2) | Tests CUPED variance reduction on strong real pre-post correlation (`r = 0.8665` raw; `r = 0.715` p99-winsorized) |
| `criteo` | Real Ad Uplift RCT (`13.98M` rows; `250K` deterministic subsample) | Strict Inner-OOF DR-Learner / T-Learner cross-fitting + Radcliffe Qini AUUC + 25-draw Placebo refutation |

---

## Verified Key Findings & Benchmarks

- **TheLook Settled Unit Economics:** `$3,813,090.48` Settled GMV -> `$200,629.70` Net Settled Profit (`5.26%`), vs `$1,284,123.83` (`18.16%`) Delivered-Proxy (`8.26%` under **Freight Rate Stress** applying Olist carrier per-km rates).
- **TheLook Margin Cliffs & Hidden Leaks:**
  - Blanket `10%` discount flips Settled Net Profit negative (`-$70,948.67`).
  - `48.72%` of items ship in split multi-DC orders (`$152,827.01` consolidation upside).
  - Top 20% `DC x Category` cells drive `48.43%` of direct return write-offs.
- **REES46 Clickstream Funnel:** `667,503` clean sessions, `3.60%` View -> Cart (`23,998`), `54.02%` Cart -> Purchase (`12,964`) + `24,835` 1-Click Express Buys (`5.69%` overall session conversion).
- **Olist Brazil Logistics (`BRL`):** `16.66%` freight-to-GMV (`BRL 2,202,965.54 / 13,221,498.11`); late deliveries suffer a **5.4x jump** in `1-2*` reviews (`61.32%` vs `11.32%` on-time).
- **DuckDB Mart Optimization:** `14.0x-74.0x` speedup over raw Parquet scans ([sql/benchmarks/duckdb_benchmark_report.md](sql/benchmarks/duckdb_benchmark_report.md)).
- **6-Gate A/B & Causal Uplift Engine:**
  - Hillstrom Mens Spend (`+$0.7677`, `p = 1.10e-7` -> `SHIP`), UCI Yr1->Yr2 CUPED (`-51.21%` variance reduction -> `SHIP`).
  - Criteo 250K Uplift: DR-Learner `AUUC = 0.12939` (`+10.21 sigma`, `+$65,809.63` gain at Top 20%), T-Learner `AUUC = 0.09050` (`+5.83 sigma`, `+$54,607.53` gain at Top 20%, monotonic segment lift). Hillstrom DR (`+1.42 sigma`) & T (`+0.37 sigma`) fail the `2.0 sigma` heterogeneity threshold and lock subset optimization to `$0.00` gain to prevent overfitting noise.
- **Zero-Hallucination Root-Cause Engine:** Exact `Rate + Mix + Interaction` decomposition (`reconciliation_error_bps = 0.0000`) + `verify_brief_grounding()` rejecting invented numbers, numeric ranges, entity-value swaps, banned external excuses, and stale `filter_hash` values. Serves `VERIFIED_LLM_GEMINI` / `VERIFIED_LLM_GROQ` when API keys are configured, or `VERIFIED_DETERMINISTIC_TEMPLATE` when unset.

---

## Quickstart (Run Locally)

### Prerequisites
- Python `3.11+` and Node.js `20+` (`npm`)

### 1. Setup Environment & Pipeline (if rebuilding from raw data)
```powershell
python -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"

# Phase 1: Out-of-core ZSTD Parquet ingestion & Data QA audit (42 checks)
.\.venv\Scripts\python.exe -m marginlens.etl.ingest
.\.venv\Scripts\python.exe -m marginlens.etl.qa

# Phase 2: Isolated Star Schema marts, 30-min sessionization & benchmarks
.\.venv\Scripts\python.exe -m marginlens.etl.marts

# Phase 3: Power BI Star Schema CSV exports & DAX reference KPIs
.\.venv\Scripts\python.exe -m marginlens.bi.powerbi_prep

# Phase 4: 6-Gate A/B + DR/T-Learner Causal Uplift benchmarks
.\.venv\Scripts\python.exe -m marginlens.experimentation.benchmarks

# Phase 5: Refresh static UI snapshot from DuckDB
.\.venv\Scripts\python.exe -m apps.api.export_snapshot
```

*(Note: For lightweight API serving without raw datasets, `.\.venv\Scripts\python.exe -m apps.api.build_runtime_db` builds a compact `~7.5 MB` runtime DuckDB directly from the committed `data/marts/*.parquet` and `data/parquet/hillstrom/experiments.parquet` files.)*

### 2. Run the Full-Stack App (Two Terminals)
**Terminal 1 — FastAPI DuckDB Backend (`http://127.0.0.1:8000`):**
```powershell
.\.venv\Scripts\python.exe -m uvicorn apps.api.main:app --host 127.0.0.1 --port 8000 --reload
```
*(Optional: set `$env:GEMINI_API_KEY` or `$env:GROQ_API_KEY` to enable live structured LLM narrative synthesis; otherwise `VERIFIED_DETERMINISTIC_TEMPLATE` is served.)*

**Terminal 2 — Next.js Executive UI (`http://localhost:3000`):**
```powershell
Set-Location apps\web
npm install
npm run dev
```
Open **`http://localhost:3000`**. The bottom-left connection badge indicates **`Live Warehouse`** when connected to FastAPI or **`Verified Snapshot`** when running standalone.

### 3. Power BI Desktop Assets (Local Assembly Kit)
All 12 Star Schema CSVs (`powerbi/data/`), verified DAX measures ([powerbi/dax_measures.dax](powerbi/dax_measures.dax)), reference KPIs ([powerbi/reference_kpis.json](powerbi/reference_kpis.json)), and page-by-page layout guide ([powerbi/POWERBI_BUILD_GUIDE.md](powerbi/POWERBI_BUILD_GUIDE.md)) are ready to import into Microsoft Power BI Desktop to assemble the `.pbix` suite locally.

---

## Testing & Verification

```powershell
# Full local suite (Phases 1-5)
.\.venv\Scripts\pytest.exe -v

# Strict TypeScript schema parity & Next.js production build
Set-Location apps\web; .\node_modules\.bin\tsc.cmd --noEmit; npm run build
```

GitHub Actions CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs Python core/BI/statistical/ML unit tests and the Next.js TypeScript + production build on every push.

---

## Deployment

- **Frontend (Vercel):** Deployed at `https://margin-lens-nine.vercel.app` with Root Directory `apps/web` and `NEXT_PUBLIC_API_URL=https://marginlens-api-in9n.onrender.com`. Without `NEXT_PUBLIC_API_URL`, it runs standalone from [snapshot.json](apps/web/src/data/snapshot.json).
- **Backend (Render Blueprint):** Configured via [render.yaml](render.yaml) and [Dockerfile.api](Dockerfile.api). Builds the compact runtime DuckDB during `docker build` (`python -m apps.api.build_runtime_db`), enforces CORS via `ALLOWED_ORIGIN_REGEX` / `ALLOWED_ORIGINS`, and exposes `/api/health`.

---

## Documentation & Audit Artifacts

- Architecture & Margin Framework: [docs/architecture_spec.md](docs/architecture_spec.md)
- Phase 1 Data Quality Audit: [docs/data_quality_report.md](docs/data_quality_report.md)
- Phase 2 SQL Benchmarks: [sql/benchmarks/duckdb_benchmark_report.md](sql/benchmarks/duckdb_benchmark_report.md)
- Phase 3 Power BI Guide & Verification: [powerbi/POWERBI_BUILD_GUIDE.md](powerbi/POWERBI_BUILD_GUIDE.md) | [docs/powerbi_verification_report.md](docs/powerbi_verification_report.md)
- Phase 4 Experimentation & Uplift Report: [docs/phase4_experimentation_report.md](docs/phase4_experimentation_report.md)
- Phase 5 Root-Cause & Full-Stack Verification: [docs/phase5_verification_report.md](docs/phase5_verification_report.md)
