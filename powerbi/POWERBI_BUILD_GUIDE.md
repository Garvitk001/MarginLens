# MarginLens — Power BI Desktop 3-Page Executive Suite Build Guide

> **Design Principle (Anti-AI-Slop Financial Precision):** Light-canvas (`#FAFAFA`), white `1px solid #E4E4E7` bordered cards (`6px` corner radius), zero decorative gradients, `Segoe UI` / `DIN` tabular alignment, and semantic status colors strictly for profit/leakage (`#059669` positive, `#D97706` warning/modeled, `#DC2626` loss).

---

## 1. Data Import & Isolated Star Schema Relationships
Import the CSVs from `powerbi/data/` via **Get Data → Text/CSV**.

### Strict Relationship Rules (Zero Cross-Domain Links!)
1. **TheLook Star Group:**
   - `thelook_dim_date[date_key]` (**1**) ──▶ (`*`) `thelook_mart_unit_economics[order_month]` *(Single direction; right-click `thelook_dim_date` → Mark as Date Table on `date_key`; always use `thelook_dim_date[year_month]` on axes)*
   - `thelook_dim_distribution_centers[dc_name]` (**1**) ──▶ (`*`) `thelook_mart_unit_economics[dc_name]`
   - `thelook_dim_distribution_centers[dc_name]` (**1**) ──▶ (`*`) `thelook_mart_return_pareto[dc_name]`
   - `thelook_waterfall_steps` → **Disconnected table** (sorted by `step_order`)
   - `WhatIf_Discount_Pct` & `WhatIf_Ship_Relief_Per_Item` → **Modeling → New Parameter (Numeric Range)**
2. **REES46 Funnel Group:** `rees46_funnel_category`, `rees46_funnel_hourly` (standalone—do NOT link to `thelook_dim_date`)
3. **Olist Real Logistics Group:** `olist_mart_unit_logistics`, `olist_mart_orders_sla` (standalone—BRL currency isolated from USD)

---

## 2. Three-Page Layout & Visual Mapping

### Page 1: Executive Unit Economics, Margin Waterfall & What-If Simulator
- **Top KPI Row (5 Cards):** `Settled GMV ($)`, `Settled Net Revenue ($)`, `Net Settled CM2 ($)`, `Net Settled CM2 (%)`, `MoM CM2 Margin (bps)` + `Delivered-Proxy CM2 (%)` comparison card.
- **Left Main Visual (Waterfall / Clustered Column):** `thelook_waterfall_steps[step_name]` (sorted by `step_order`) vs `Waterfall Bridge Value ($)`.
- **Right Panel (What-If Simulator):** Slicers for `WhatIf_Discount_Pct` (`0–30%`) and `WhatIf_Ship_Relief_Per_Item` (`$0–$5`), paired with `What-If Simulated CM2 ($)` & `What-If Simulated CM2 (%)` cards + `thelook_shipping_threshold_sim` line chart (`free_ship_threshold_usd` vs `net_cm2_with_recovery_usd`).
- **Bottom Table:** `category` × `logistics_zone` matrix with conditional `#DC2626` / `#059669` bars on `Net Settled CM2 (%)`.

### Page 2: Real Clickstream Funnel (`REES46`) & Matured 90-Day Cohorts (`TheLook`)
- **Left Half (`rees46`):** Funnel visual (`REES46 View Sessions` → `REES46 Cart After View` → `REES46 Purchase After Cart`) + KPI Card for `REES46 Express Purchases` + Bar Chart of `REES46 Cart to Purchase (%)` by `category_l1`.
- **Right Half (`thelook`):** Matrix visual (`first_order_month` rows × `month_offset` columns, values = `Cohort Weighted Retention (%)` filtered to `is_maturity_eligible = TRUE()`) with subtle `#ECFDF5 → #059669` heatmap scale.

### Page 3: Warehouse Split-DC, 80/20 Return Pareto & Olist Real SLA Diagnostics
- **Top Left:** Combo Line & Column Chart (`thelook_mart_return_pareto` sorted descending by `Return Direct Write-Off ($)`) + line `Pareto Cumulative Return Write-Off (%)` (80/20 cutoff line).
- **Top Right:** Split-Shipment Multi-DC Bar Chart (`thelook_split_dc_summary`: `split_dc_count` `1..4` vs `avg_outbound_ship_per_item_usd` & `settled_cm2_usd`).
- **Bottom Panel (`Olist 100% Real BRL`):** Side-by-side comparison cards (`Olist On-Time Low Review (%)` vs `Olist Late Delivery Low Review (%)`) + bar chart of `Olist Real Freight (% of GMV)` by `distance_band`.

---

## 3. Verification Against Python Reference
Before taking screenshots/GIFs, cross-check every visual card against [powerbi/reference_kpis.json](reference_kpis.json) and [docs/powerbi_verification_report.md](../docs/powerbi_verification_report.md). Every number must match to the cent (`$0.01`).
