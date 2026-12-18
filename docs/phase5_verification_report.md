# MarginLens Phase 5 Verification Report

**Scope:** End-to-End Audit across Zero-Hallucination Mix-Shift Root-Cause Engine, Entity-Value Grounding Verifier, FastAPI DuckDB API, Reproducible Static Snapshot, and 4-Tab Next.js Executive Workbench.

---

## 1. Bugs & Loopholes Found and Resolved Across Iterative Audit Rounds

### Round 1 (Root-Cause & API Reconciliation)
1. **Short-Code Substring False Match (`AC` in Olist):** `verify_brief_grounding()` initially matched `"ac"` inside `"impact"` and `"interaction"`. Fixed with boundary-guarded regex matching (`(?<![A-Za-z0-9])...(?![A-Za-z0-9])`, case-sensitive for `<=3`-char codes).
2. **Numeric Literals Inside Segment Labels (`01_Local (<100km)`):** Stripped matched literal segment names cleanly before numeric-token extraction; aligned cost-metric polarity (`olist_freight_pct`) so lower freight % is reported as favorable cost reduction.
3. **Overlapping Segment Prefix Masking Entity-Value Swaps (`Pants & Capris` vs `Pants`):** Matched known segments longest-first on a consuming scan buffer so `"Pants & Capris"` counts as one entity and cannot bypass single-entity binding.
4. **Olist Freight % Cohort Alignment (`16.62%` vs `16.66%`):** Aligned `/api/olist-logistics` to compute delivered GMV (`BRL 13,221,498.11`) and freight (`BRL 2,202,965.54`, `16.66%`) from `olist.mart_unit_logistics` matching [reference_kpis.json](file:///d:/Project/MarginLens/powerbi/reference_kpis.json).
5. **REES46 Hourly Timestamp & Test Path:** Formatted `session_hour_utc` timestamps safely (`"%Y-%m-%d %H:%M"`) and added `"."` to `pythonpath` in [pyproject.toml](file:///d:/Project/MarginLens/pyproject.toml).

### Round 2 (Adversarial Full-Stack UI, Schema Parity, & Security Loophole Audit)
6. **CRITICAL — Tab 3 Runtime Field Mismatch & Unhandled `INVALID_SRM` Nulls:**
   - **Fault:** `ExperimentReport` in `apps/web/src/types/marginlens.ts` and `TabExperimentsUplift.tsx` used mismatched field names (`verdict_reason`, `achieved_power`, `n_control`, `max_deviation_pp`, `pre_post_correlation`, `p_value`, `ci_low`, `SegmentSliceResult` fields) masked by `as unknown as SnapshotPayload` in `lib/api.ts`, AND assumed `final_primary` was always non-null (crashing when `INVALID_SRM` halts at Gate 1).
   - **Fix:** Aligned all TypeScript interfaces 1:1 with `ab_engine.py`, replaced `as unknown as` with strict `satisfies SnapshotPayload` compile-time checking against `snapshot.json`, rendered `raw_primary`/`final_primary === null` gracefully as `"HALTED AT SRM"`, and matched `"standard_control_p99"` policy naming.
7. **CRITICAL — `/api/experiments/simulate` Crash on `uci_yr1_yr2`:**
   - **Fault:** `simulate_experiment()` constructed `GuardrailSpec` with invalid kwargs (`metric_col`, `denom_col`, `max_degradation`, `higher_is_better`), raising `TypeError` on the UCI scenario.
   - **Fix (`apps/api/services.py`):** Updated `GuardrailSpec` to exact constructor fields (`numerator_col`, `denominator_col`, `direction="higher_is_worse"`, `abs_threshold`, `rel_threshold_pct`).
8. **Range-Expression Grounding Loophole (`ai_brief.py`):**
   - **Fault:** `"CM2 ranged across 3.63-99.87%"` slipped past `verify_brief_grounding()` because `\-` in `NUMBER_TOKEN_RE`'s lookbehind excluded numbers following `-`.
   - **Fix (`src/marginlens/root_cause/ai_brief.py`):** Split numeric range separators (`(?<=[\d%])\s*[-–—]\s*(?=\d)`) after ISO date and segment-label stripping so every bound is audited.
9. **Olist Unvalidated Dimension Fallback & Dataset/KPI Mismatch (`mix_shift.py`):**
   - **Fault:** Unknown Olist dimensions silently fell back to `category_english` while interpolating unvalidated `AS {dimension}`, and mismatched `(dataset_id, kpi_mode)` pairs silently computed the wrong metric.
   - **Fix (`src/marginlens/root_cause/mix_shift.py`):** Enforced strict allowlist validation raising `ValueError` (HTTP `400`).
10. **Filtered Split-DC Savings Leak & Silent 4xx Masking (`services.py`, `api.ts`, `TabUnitEconomics.tsx`, `TabRootCause.tsx`):**
    - **Fault:** `kpis.consolidation_savings_usd` leaked the unfiltered `$152,827.01` global sum even onto `$0` empty slices; `api.ts` caught HTTP `400` errors and silently returned unfiltered static presets; static snapshot lacked `thelook|dc_name|cm2_proxy`, `thelook|traffic_source|cm2_proxy`, and `olist|category_english|olist_freight_pct`.
    - **Fix:** Scoped `consolidation_savings_usd` cleanly (matching exact `$152,827.01` table tie-out unfiltered and additive SQL share when filtered, returning `$0.00` on empty slices), exposed explicit cost KPIs (`settled_cogs_usd`, `settled_shipping_usd`, `settled_fulfill_pg_usd`) removing brittle `waterfall[2..5]` array indexing, surfaced `4xx` errors cleanly via `ApiValidationError`, exported all `9` verified root-cause presets in `snapshot.json`, and displayed `— (New)` / `— (Exited)` for `D0=0` / `D1=0` rows.

---

## 2. Final Verified Checks (Post-Final Edit)

- **Static Snapshot Export:** [snapshot.json](file:///d:/Project/MarginLens/apps/web/src/data/snapshot.json) (`324.5 KB`, `9` verified root-cause presets exported from DuckDB).
- **Full Pytest Suite (`.\.venv\Scripts\pytest.exe -v`):** **24 / 24 PASSED** (`3.89s`) across Phases 1–5.
- **TypeScript + Next.js Production Build (`apps/web/`):** `tsc --noEmit` (`0` errors with `satisfies SnapshotPayload`) and `npm run build` verified cleanly.
