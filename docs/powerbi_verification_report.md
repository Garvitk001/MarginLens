# MarginLens — Phase 3 Power BI Reference KPIs & Reconciliation Report

> Use these Python-verified reference benchmarks to validate every card, waterfall bar, funnel step, and What-If slicer inside Power BI Desktop (`PBIDesktop.exe`).

## 1. Page 1 — Unit Economics & Margin Waterfall (`thelook_mart_unit_economics.csv`)
- **Settled GMV:** `$3,813,090.48`
- **Return Revenue Reversal:** `-$1,097,306.74`
- **Settled Net Revenue:** `$2,715,783.74`
- **Effective COGS:** `-$1,648,364.64` -> **CM1:** `$1,067,419.10`
- **Outbound + Reverse Shipping (`[Modeled]`):** `-$701,986.31`
- **Pack + Payment Gateway Fees (`[Modeled]`):** `-$164,803.09`
- **Net Settled CM2:** **`$200,629.70` (`5.26%`)**
- **Delivered-Proxy CM2 (incl. Shipped):** **`$1,284,123.83` (`18.16%`)** | Heavy-Freight Stress Test: **`8.26%`**
- **What-If (10% Promo Discount on Net Rev):** CM2 drops to **`$-70,948.67`** (confirming fixed COGS/shipping leverage!)

## 2. Page 2 — Real Clickstream Funnel (`rees46`) & Matured Cohorts (`thelook`)
- **REES46 Bot-Filtered Sessions:** `667,503` | Views: `667,331` -> Cart After View: `23,998` (`3.60%`) -> Purchase After Cart: `12,964` (`54.02%`)
- **Express Checkouts (No Cart):** `24,835` | Total Session Conversion: **`5.69%`** | GMV: `$13,280,084.32`
- **TheLook Weighted Cohort Retention (Maturity-Eligible):** `{'M0': 100.0, 'M1': 5.37, 'M2': 2.91, 'M3': 2.61}`

## 3. Page 3 — Warehouse Split-DC, 80/20 Return Pareto & Olist Real Logistics
- **Split-DC Multi-Warehouse Items:** **`48.72%`** of settled TheLook items ship in multi-DC split orders (**`$152,827.01`** consolidation savings potential)
- **80/20 Return Pareto:** Top 20% of `DC x Category` slices generate **`48.43%`** of total return write-offs
- **Olist 100% Real Orders (`99,441` total):** Freight is **`16.66%`** of delivered GMV (`BRL 2,202,965.54` / `BRL 13,221,498.11`)
- **Olist SLA Penalty:** Late deliveries spike 1-2 star review rate from **`11.32%`** (On-Time) to **`61.32%`** (Late)
