# MarginLens

**Domain-Isolated E-Commerce Profit Leakage, Clickstream Funnel, CUPED Experimentation, Causal Promo Uplift, and Zero-Hallucination AI Root-Cause Platform.**

- **Live Web App (Vercel):** [margin-lens-nine.vercel.app](https://margin-lens-nine.vercel.app)
- **Master Specification:** [MARGINLENS_MASTER_SPEC.md](MARGINLENS_MASTER_SPEC.md)

MarginLens closes the full analytics-to-decision loop across **6 real e-commerce, logistics, clickstream, and RCT datasets** (~18M+ raw rows converted out-of-core to ZSTD Parquet & DuckDB) without cross-schema contamination, synthetic metric blending, or ungrounded LLM math.

---

## Architecture & Strict Schema Isolation

Every dataset lives in its own isolated schema inside `data/marginlens.duckdb` enforced at runtime by `assert_no_cross_schema_sql()` ([src/marginlens/db.py](src/marginlens/db.py)) and [config/domains.yaml](config/domains.yaml).

```mermaid
flowchart LR
    RAW["6 Real Datasets (ZSTD Parquet)"] --> DUCK["DuckDB Warehouse (6 Isolated Schemas)"]
    DUCK --> MARTS["Phase 2: Star Schema Marts & 30m Sessionization"]
    MARTS --> PBI["Phase 3: 12 Power BI CSVs + DAX Suite"]
    DUCK --> STATS["Phase 4: 6-Gate A/B Engine + DR-Learner Uplift"]
    MARTS --> RCA["Phase 5: Mix-Shift Decomposer + Entity-Value AI Verifier"]
    STATS --> API["FastAPI Backend (apps/api)"]
    RCA --> API
    API --> WEB["Next.js 4-Tab Precision UI (apps/web)"]
    API -. "Reproducible Fallback" .-> SNAP["snapshot.json (324.5 KB, 9 Presets)"]
```

| Schema | Domain Role | Key Invariant / Leakage Guard |
| :--- | :--- | :--- |
| `thelook` | Unit Economics (`CM1 → CM2`), Split-DC Freight, 90-Day Cohorts | Separates `Settled` (`$3.81M` GMV) from `Delivered Proxy` (`$7.07M`), excludes partial trailing month (`2024-01`), flags modeled shipping/PG costs explicitly |
| `rees46` | Clickstream Session Funnel (3M events, 667,503 clean sessions) | Strips `>200`-event bot sessions; separates sequential `View → Cart → Purchase` from Express-Buy direct conversions |
| `olist` | Brazil Real Logistics & Review SLA (`99,441` orders, BRL) | Strict BRL currency isolation; exact calendar-day SLA review cliff (`11.32%` On-Time vs `61.32%` Late `1–2★`) |
| `hillstrom` | Real Email Campaign RCT (`64,000` users, 3 arms) | 6-Gate A/B validation + `conditional_positive_p99` winsorization + 25-draw Placebo permutation gate |
| `uci_retail` | Real UK Repeat Buyer Spend (`5,942` repeat buyers Yr1→Yr2) | Tests CUPED variance reduction on strong real pre-post correlation (`r = 0.8665`) |
| `criteo` | Real Ad Uplift RCT (`13.98M` rows; `250K` deterministic subsample) | Strict Inner-OOF DR-Learner / T-Learner cross-fitting + Radcliffe Qini AUUC + 25-draw Placebo refutation |

---

## Verified Key Findings & Benchmarks

- **TheLook Settled Unit Economics:** `$3,813,090.48` Settled GMV → `$200,629.70` Net Settled CM2 (`5.26%`), vs `$1,284,123.83` (`18.16%`) Delivered Proxy (`8.26%` under `2x` return-tail stress).
- **TheLook Margin Cliffs & Hidden Leaks:**
  - Blanket `10%` discount flips Settled CM2 negative (`-$70,948.67`).
  - `48.72%` of items ship in split multi-DC orders (`$152,827.01` consolidation upside).
  - Top 20% `DC × Category` cells drive `48.43%` of direct return write-offs.
- **REES46 Clickstream Funnel:** `667,503` clean sessions, `3.60%` View → Cart (`23,998`), `54.02%` Cart → Purchase (`12,964`) + `24,835` Express Buys (`5.69%` overall conversion).
- **Olist Brazil Logistics (`BRL`):** `16.66%` freight-to-GMV (`BRL 2,202,965.54 / 13,221,498.11`); late deliveries suffer a **5.4x jump** in `1–2★` reviews (`61.32%` vs `11.32%` on-time).
- **DuckDB Mart Optimization:** `14.0x–74.0x` speedup over raw Parquet scans (`sql/benchmarks/duckdb_benchmark_report.md`).
- **6-Gate A/B & Causal Uplift Engine:**
  - Hillstrom Mens Spend (`+$0.7677`, `p = 1.10e-7` → `SHIP`), UCI Yr1→Yr2 CUPED (`-51.21%` variance reduction → `SHIP`).
  - Criteo 250K DR-Learner: `AUUC = 0.09350` (`+7.37 sigma`, Placebo **PASS**), `+$55,788.64` net margin gain vs 100% blanket targeting; Hillstrom DR-Learner honestly reports `-0.79 sigma` (near-constant CATE, avoiding false ML targeting).
- **Zero-Hallucination Root-Cause Engine:** Exact `Rate + Mix + Interaction` decomposition (`reconciliation_error_bps = 0.0000`) + `verify_brief_grounding()` rejecting invented numbers, numeric ranges (`3.63-99.87%`), entity-value swaps, banned external excuses, and stale `filter_hash` values.

---

## Quickstart (Run Locally)

### Prerequisites
- Python `3.11+` and Node.js `20+` (`npm`)

### 1. Setup Environment & Pipeline (if building from raw data)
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

# Phase 4: 6-Gate A/B + DR-Learner Causal Uplift benchmarks
.\.venv\Scripts\python.exe -m marginlens.experimentation.benchmarks

# Phase 5: Refresh static UI snapshot from DuckDB
.\.venv\Scripts\python.exe -m apps.api.export_snapshot
```

### 2. Run the Full-Stack App (Two Terminals)
**Terminal 1 — FastAPI DuckDB Backend (`http://127.0.0.1:8000`):**
```powershell
.\.venv\Scripts\python.exe -m uvicorn apps.api.main:app --host 127.0.0.1 --port 8000 --reload
```
*(Optional: set `$env:GEMINI_API_KEY` or `$env:GROQ_API_KEY` in Terminal 1 to enable live structured LLM brief synthesis; otherwise deterministic grounded templates are used.)*

**Terminal 2 — Next.js Executive UI (`http://localhost:3000`):**
```powershell
Set-Location apps\web
npm install
npm run dev
```
Open **`http://localhost:3000`**. The top-right status pill indicates **`LIVE API · DUCKDB`** when connected to FastAPI or **`STATIC SNAPSHOT`** when running standalone (e.g., on Vercel).

### 3. Power BI Desktop Suite (Optional Local `.pbix` Assembly)
All 12 Star Schema CSVs (`powerbi/data/`), DAX measures ([powerbi/dax_measures.dax](powerbi/dax_measures.dax)), reference KPIs ([powerbi/reference_kpis.json](powerbi/reference_kpis.json)), and page-by-page layout guide ([powerbi/POWERBI_BUILD_GUIDE.md](powerbi/POWERBI_BUILD_GUIDE.md)) are ready to load directly into Microsoft Power BI Desktop.

---

## Testing & Verification

```powershell
# Full local suite (Phases 1-5, 24 tests)
.\.venv\Scripts\pytest.exe -v

# Strict TypeScript schema parity & Next.js production build
Set-Location apps\web; .\node_modules\.bin\tsc.cmd --noEmit; npm run build
```

GitHub Actions CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) automatically runs Python core/BI/ML unit tests and the Next.js TypeScript + production build on every push.

---

## Deployment

- **Frontend (Vercel):** Set Root Directory to `apps/web`. Without `NEXT_PUBLIC_API_URL`, the app serves the verified [snapshot.json](apps/web/src/data/snapshot.json) (`324.5 KB`, `9` precomputed root-cause presets) out of the box.
- **Backend (Render / Railway / Container):** Build using [Dockerfile.api](Dockerfile.api), mount or generate `data/marginlens.duckdb`, set `ALLOWED_ORIGINS` to your Vercel domain, and set `NEXT_PUBLIC_API_URL` in Vercel to point to the live API.

---

## Documentation & Audit Artifacts

- Master Specification: [MARGINLENS_MASTER_SPEC.md](MARGINLENS_MASTER_SPEC.md)
- Phase 1 Data Quality Audit: [docs/data_quality_report.md](docs/data_quality_report.md)
- Phase 2 SQL Benchmarks: [sql/benchmarks/duckdb_benchmark_report.md](sql/benchmarks/duckdb_benchmark_report.md)
- Phase 3 Power BI Guide & Verification: [powerbi/POWERBI_BUILD_GUIDE.md](powerbi/POWERBI_BUILD_GUIDE.md) | [docs/powerbi_verification_report.md](docs/powerbi_verification_report.md)
- Phase 4 Experimentation & Uplift Report: [docs/phase4_experimentation_report.md](docs/phase4_experimentation_report.md)
- Phase 5 Root-Cause & Full-Stack Verification: [docs/phase5_verification_report.md](docs/phase5_verification_report.md)
