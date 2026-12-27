# MarginLens — Master Engineering, Analytics, Statistical & UI/UX Specification (v2.4 — Empirically Audited & Schema-Isolated)

> **Document Purpose:** Production-grade single source of truth for **MarginLens**—an end-to-end E-Commerce Unit Economics (`CM1 → CM2 → CM3`), Clickstream Funnel, Experimentation (SRM + Winsorized Pooled CUPED + Delta Method), Causal Promo Uplift (T-Learner / DR-Learner + Placebo Refutation + Real Uplift Benchmark), and Zero-Hallucination AI Root-Cause platform.
> **v2.0–v2.1 Upgrades:** Fixes double-counted discount math, in-flight (`Processing`/`Shipped`) censoring bias, US-DC vs. Global-User shipping explosion, sold-only GMROI bias, bot/midnight session bugs, ratio-metric cluster variance bugs, synthetic uplift circularity, zero-denominator Mix-Shift crashes, entity-number & non-numeric AI hallucinations, and silent UI fallback illusions.

---

## Table of Contents
1. [Complete Problem Analysis (Core + Advanced Margin Leaks)](#1-complete-problem-analysis-core--advanced-margin-leaks)
2. [Solution Architecture & Mathematically Watertight Formulas](#2-solution-architecture--mathematically-watertight-formulas)
3. [Multi-Dataset Strategy (Real Calibration Without Domain Distortion)](#3-multi-dataset-strategy-real-calibration-without-domain-distortion)
4. [Failure Modes, Fake Decisions, Hallucinations & Exact Mitigations](#4-failure-modes-fake-decisions-hallucinations--exact-mitigations)
5. [Senior Full-Stack UI/UX Design System (Anti-AI-Slop Standard)](#5-senior-full-stack-uiux-design-system-anti-ai-slop-standard)
6. [Requirements & Layer-by-Layer Tech Stack](#6-requirements--layer-by-layer-tech-stack)
7. [Phase-by-Phase Execution Plan (Phases 1–6)](#7-phase-by-phase-execution-plan-phases-16)
8. [Complete Feature & Function Catalog](#8-complete-feature--function-catalog)

---

## 1. Complete Problem Analysis (Core + Advanced Margin Leaks)

### 1.1 The Core Business Problem: GMV Illusion vs. Contribution Margin Bleed
In E-Commerce and Quick-Commerce (Zepto, Blinkit, Meesho, D2C brands), leadership dashboards celebrate **GMV (Gross Merchandise Value)** while **Contribution Margin (`CM2` / `CM3`)** silently bleeds. Averages mask severe profit destruction across specific SKUs, warehouses, shipping distances, payment tiers, and discount segments.

### 1.2 The 4 Core Pillars + 6 Silent Margin Leaks Missed by Standard BI

| Leakage Vector | Business Symptom | Root Cause | Detection Criteria / Threshold | How MarginLens Tracks & Reduces It |
| :--- | :--- | :--- | :--- | :--- |
| **1. Return & Reverse Logistics Bleed** | Gross sales high, net cash drops | High-return categories/sizes + reverse freight + partial COGS write-off | Category Return Rate `> 18%` or Return Loss `% of GMV > 8%` | Item-grain `CM1 → CM2` waterfall + **80/20 Return Abuse Pareto** + SKU margin floor alerts |
| **2. Checkout Funnel Drop-offs** | Ad traffic grows, orders stay flat | Abandonment between Product → Cart → Purchase on specific devices/sources | Session Cart-to-Purchase drop `> 65%` or `> 2σ` step regression | **30-min SQL Sessionization** linking anonymous & logged-in `events` via `visitor_key` |
| **3. Promo Leakage & Flawed A/B Tests** | Discounts boost volume, crush profit | Giving coupons to *"Sure Things"* + ignoring SRM, whale outliers, & guardrails | SRM `p < 0.001`; Promo ROI `< 1.0x`; Guardrail degradation | **6-Gate A/B Engine** (Power + SRM + Control-p99 Winsorize + Pooled CUPED + Delta Method + Simpson) + **Uplift ML** |
| **4. Manual Weekly Firefighting** | 2–4 hrs Monday SQL slicing | No exact mathematical attribution separating Rate vs. Mix deterioration | Weekly CM2 % drop `>= 150 bps` (`1.5 pp`) | Exact **Rate + Mix + Interaction** decomposer + **Entity-Bound Verified LLM Brief** |
| **5. Split-Shipment Multi-DC Bleed** *(New)* | Multi-item orders still lose money | Single `order_id` fulfilled from `2+` `distribution_centers` multiplies outbound shipping | `split_dc_count > 1` on `> 12%` of multi-item orders | Detect directly in `order_items` + `products`; compute **Split-Shipment Penalty $** & consolidation ROI |
| **6. Serial Returners ("Wardrobing")** *(New)* | Small user segment eats profit | Top 3–5% of buyers account for 30–40% of return volume & reverse logistics | User lifetime Return Rate `>= 50%` with `>= 3` returns | **User Return-Abuse Lorenz/Gini Curve**; simulate restricting free returns / COD for high-risk tier |
| **7. Free-Shipping Threshold Cliff** *(New)* | Low-margin filler orders erode CM2 | Flat free-shipping threshold (`$50`) subsidizes heavy/long-distance low-COGS-margin carts | Orders in `[$50, $65]` bracket with `CM2 < 0` | **Threshold Elasticity Simulator** modeling net CM2 across `$35–$85` free-shipping cutoffs |
| **8. Inventory Aging & Deadstock Markdown** *(Optional BigQuery Ext.)* | Cash trapped in slow warehouse stock | Unsold items in `inventory_items` age `> 90/180 days`, forcing clearance discounts | `DIO > 120 days` or `GMROI < 1.5x` | Optional module when `inventory_items.csv` is exported from BigQuery (`sold_at - created_at` & `GMROI`) |
| **9. Small-Basket Payment Fee Drag** *(New)* | Sub-`$15` orders lose money after MDR | Fixed gateway fee (`$0.30`) + `% MDR (2.2%)` takes `4–6%` of small baskets | Gateway Fee `% of GMV > 3.5%` | Explicit **Payment Processing Fee** tier in `CM2` waterfall + minimum basket/bundle alerts |
| **10. Right-Censoring / Immature Cohort Illusion** *(New)* | Recent weeks look artificially profitable | Recent orders haven't completed their 14–30 day return window yet | Orders `< 21 days` old compared to closed historical cohorts | Separate **Real-Time Provisional CM2** vs. **D+30 Matured Vintage CM2** (never compare unmatured to matured) |

---

## 2. Solution Architecture & Mathematically Watertight Formulas

### 2.1 Four-Layer Closed Decision Loop
```text
[ Multi-Source Data: TheLook (3.35M+ rows) + Olist Normalized Calibration ]
                                   │
                                   ▼
┌────────────────────────────────────────────────────────────────────────────┐
│ LAYER 1: SQL DATA WAREHOUSE (DuckDB Out-of-Core + PostgreSQL Benchmarks)   │
│  • Data QA & Quarantine (in-flight orders separated, null visitor_key fix) │
│  • Kimball Star Schema + 30-min Sessionization + Split-DC + Inventory DIO  │
│  • PostgreSQL Composite Indexes + Materialized Views (EXPLAIN ANALYZE)     │
└──────────────────┬───────────────────────────────────────┬─────────────────┘
                   │ (Pre-Aggregated Marts)                │ (Parquet Feature Tables)
                   ▼                                       ▼
┌─────────────────────────────────────┐ ┌────────────────────────────────────┐
│ LAYER 2: POWER BI EXECUTIVE SUITE   │ │ LAYER 3: EXPERIMENTATION & ML CORE │
│  • Page 1: CM1→CM2→CM3 Waterfall    │ │  • Power → SRM → Winsorize → CUPED │
│  • Page 2: Funnel & D+30 Cohorts    │ │  • Delta Method Ratio + Simpson    │
│  • Page 3: Split-DC, DIO & 80/20    │ │  • T-Learner / DR-Learner + Placebo│
└─────────────────────────────────────┘ └──────────────────┬─────────────────┘
                                                           │
                                                           ▼
┌────────────────────────────────────────────────────────────────────────────┐
│ LAYER 4: DETERMINISTIC AI ROOT-CAUSE ENGINE + NEXT.JS / FASTAPI APP        │
│  1. Exact Rate + Mix + Interaction Math -> Reconciles 100.0% of KPI Delta  │
│  2. Pydantic-Locked Gemini/Groq Brief -> Entity-Value Binding Verifier     │
│  3. Senior-Grade 4-Tab Next.js App (Vercel) <-> FastAPI Compute (Docker)   │
└────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 Corrected P&L Unit Economics Hierarchy (`CM1 → CM2 → CM3`)

> **Critical v2.0 Corrections:**
> 1. **Never count `Processing` / `Shipped` in-flight orders as `$0` revenue while subtracting their COGS.** Exclude unsettled in-flight orders from realized CM2% (`status IN ('Complete', 'Returned')` for settled margin; track `Cancelled` and `In-Flight` in dedicated operational buckets).
> 2. **Never double-count `retail_price - sale_price` when starting from `sale_price`.** `sale_price` is already net of catalog markdowns. Track catalog markdown (`retail_price - sale_price`) strictly as a *pre-realization bridge* from Gross Retail Value (`MSRP`), or subtract only *incremental promo coupon costs* applied at checkout.

At `fact_order_items` grain (`1 row = 1 order_item_id`, settled orders):
1. **Gross Retail Value (Catalog MSRP):** $\text{MSRP} = \text{retail\_price}$
2. **Catalog Markdown:** $\text{Markdown} = \max(0, \text{retail\_price} - \text{sale\_price})$
3. **Gross Merchandise Value (Realized GMV / Pre-Return Demand):** $\text{GMV} = \text{sale\_price}$
4. **Return Revenue Reversal:** $\text{ReturnRevLoss} = \text{sale\_price} \times \mathbb{I}(\text{status} = \text{Returned})$
5. **Net Sales Revenue:** $\text{NetRev} = \text{GMV} - \text{ReturnRevLoss} = \text{sale\_price} \times \mathbb{I}(\text{status} = \text{Complete})$
6. **Net COGS (with Return Salvage Recovery $\rho \in [0,1]$, default `0.35` recovered / `0.65` write-off):**
   $$\text{EffectiveCOGS} = \begin{cases} \text{cost} & \text{if Complete} \\ (1 - \rho) \cdot \text{cost} & \text{if Returned} \\ 0 & \text{if Cancelled} \end{cases}$$
7. **Contribution Margin 1 (Product Gross Margin):**
   $$\text{CM1} = \text{NetRev} - \text{EffectiveCOGS}$$
8. **Variable Fulfillment & Logistics Costs (`[Calibrated / Modeled]`):**
   - **Outbound Shipping (`ship_out`):** Allocated per item within an `order_id`, multiplied by `split_dc_count` penalty when items ship from distinct `distribution_centers`, using **Zone-Capped Logistics Tiers** (never unbounded linear Haversine—prevents `$400` shipping on international `$25` orders since TheLook DCs are US-only while users are global):
     $$\text{ship\_out\_order} = \sum_{d \in \text{DCs}(o)} \min\!\left(\text{zone\_cap}(d,u),\; \text{base\_fee} + \beta_{\text{km}} \cdot \text{Haversine}(d, u) + \beta_{\text{wt}} \cdot w_{o,d}\right)$$
   - **Reverse Logistics Shipping (`ship_ret`):** $\text{ship\_out\_item} \times 1.0 \times \mathbb{I}(\text{status} = \text{Returned})$
   - **Pick/Pack & Packaging Fee (`pack_fee`):** Fixed per shipment + per unit handling.
   - **Payment Gateway / MDR Fee (`pg_fee`):** $(0.022 \times \text{sale\_price} + \frac{\$0.30}{\text{items\_in\_order}}) \times \mathbb{I}(\text{status} \neq \text{Cancelled})$ *(non-refundable fixed fee on returns!)*.
9. **Contribution Margin 2 (Unit Economics Margin — Core MarginLens KPI):**
   $$\text{CM2} = \text{CM1} - \text{ship\_out} - \text{ship\_ret} - \text{pack\_fee} - \text{pg\_fee}$$
   $$\text{CM2\%} = \frac{\sum \text{CM2}}{\sum \text{GMV}} \quad \text{(reported alongside } \frac{\sum \text{CM2}}{\sum \text{NetRev}} \text{)}$$
10. **Contribution Margin 3 (Post-Promo / Post-CAC Margin):**
    $$\text{CM3} = \text{CM2} - \text{IncrementalPromoCost} - \text{AttributedCAC}$$
11. **Inventory & Capital Efficiency Metrics (from `inventory_items` — Full Stock Inclusive):**
    - **Days in Inventory (DIO):** $\text{COALESCE}(\text{sold\_at}, \text{snapshot\_date}) - \text{created\_at}$ (must include right-censored unsold stock `sold_at IS NULL` and filter out synthetic negative timestamps `sold_at < created_at`).
    - **GMROI:** $\text{GMROI} = \frac{\text{Annualized CM1}}{\text{Average Total Inventory Cost (Sold + Unsold)}}$ (excluding unsold stock inflates GMROI 5x–10x!).
12. **Matured Vintage Margin & Cohort Survivorship Eligibility:**
    - Only compare weekly margin cohorts whose `order_age_days >= 21` (anti-return-censoring).
    - For `Day-k` Cohort Retention (`D30/D60/D90`), denominator **must** include only cohorts with `(snapshot_date - cohort_date) >= k` (prevents young cohorts from dragging `D90` retention toward `0%`).

---

### 2.3 Experimentation Decision Parameters (6-Gate Matrix — Cluster & Ratio Safe)

| Gate | Statistical Test / Method | Exact Threshold / Parameter | Action on Failure / Trigger |
| :--- | :--- | :--- | :--- |
| **Gate 0: Power & MDE Check** | Two-sample power check (`statsmodels.stats.power`) | Observed $N \ge N_{\text{req}}(\alpha=0.05, 1-\beta=0.80, \text{MDE})$ | Flag **`UNDERPOWERED`** — block `SHIP` on tiny samples to prevent Type-M Winner's Curse |
| **Gate 1: SRM Check** | Two-sided Chi-Square Goodness-of-Fit at **randomization unit (`user_id`)** | `p_value < 0.001` vs. expected split (e.g., `50/50`) | **HARD STOP (`INVALID_SRM`)** — freeze all lift metrics; alert telemetry bug |
| **Gate 2: Control-Anchored Winsorization** | Upper capping using **Control arm** `p99` (`q99_ctrl`) | Applied only to heavy-tailed continuous user metrics (`spend`, `cm2`); **never** binary flags | Prevents whale distortion without letting Treatment skew the cap |
| **Gate 3: Pooled CUPED** | Pooled OLS Covariate Adjustment | $\theta = \frac{\text{Cov}(Y_{\text{pooled}}, X_{\text{pooled}})}{\text{Var}(X_{\text{pooled}})}$, $Y_{\text{cuped}} = Y - \theta(X - \bar{X})$ | Reports `% Variance Reduction`; falls back to raw if $\text{Var}(X) = 0$ |
| **Gate 4: Primary & Ratio Guardrails** | User-level Welch's $t$-test + **Delta Method** for order-level ratio metrics (`CM2/Order`, `Return Rate`) + Mann-Whitney $U$ sanity check | Primary $\alpha = 0.05$; Hybrid Guardrails: `return_rate_delta <= +1.5 pp`, `cm2_per_order_delta >= max(-$0.50, -3% baseline CM2/order)` | Primary win + Guardrails pass → candidate `SHIP`; Primary neutral → `HOLD`; Primary harms OR any Guardrail fails → **`KILL`** |
| **Gate 5: Simpson's Paradox + FDR** | Stratified check across `traffic_source`, `country`, `browser` with **Benjamini-Hochberg FDR** | Segment $\ge 10\%$ share flips sign with adjusted $q < 0.10$ AND variant mix skew $> 3\%$ | Downgrades `SHIP` → **`HOLD (SIMPSON_WARNING)`** |

> **Why Delta Method Matters in Gate 4:** If you randomize by `user_id` but compute `Return Rate = returns / orders` at the row level, multi-order users violate independence and produce fake small $p$-values. Using user-level totals $(N_i, D_i)$ with Taylor-linearized ratio variance:
> $$\text{Var}\!\left(\frac{\bar{Y}}{\bar{Z}}\right) \approx \frac{1}{n\,\bar{Z}^2}\left(\text{Var}(Y) + R^2\text{Var}(Z) - 2R\,\text{Cov}(Y,Z)\right), \quad R = \frac{\bar{Y}}{\bar{Z}}$$
> keeps $p$-values mathematically honest.

---

### 2.4 Causal Promo Uplift Decision Parameters (Anti-Overfitting & Anti-Circularity Upgrade)
- **Models Compared:** **5-Fold Out-of-Fold T-Learner** (`LGBMRegressor`) benchmarked against a **Doubly Robust (DR-Learner) / X-Learner** to prevent extreme noisy CATE predictions under imbalanced treatment splits.
- **Anti-Circularity Rule (No Self-Fulfilling Synthetic ML):** Never benchmark LightGBM solely on a deterministic synthetic formula it can reverse-engineer to `0.95 AUUC`. Inject realistic latent unobserved variance into the simulator **AND** validate the exact uplift engine on a **real randomized marketing uplift dataset** (e.g., **Hillstrom MineThatData** or **Criteo Uplift** sample).
- **Propensity Overlap Gate:** Verify $0.05 < \hat{P}(T=1 \mid X) < 0.95$ before running causal uplift; reject observational slices with positivity violations.
- **Outcome Label:** Margin-adjusted net value $Y = \text{CM2}_i - \text{CouponCost}_i \cdot T_i$.
- **Mandatory Placebo / A/A Refutation Test:** Randomly permute $T_i$ within the control/training set and run the full pipeline—verified Qini AUUC under random treatment must stay near `0.0` (proving zero feature leakage).
- **4 Actionable Quadrants:**
  1. **Persuadables** ($\hat{\tau}(x) > \text{threshold}$): Target discount.
  2. **Sure Things** ($\hat{M}_0(x)$ high, $\hat{\tau}(x) \le 0$): **Suppress discount** (saves promo leakage).
  3. **Lost Causes** ($\hat{M}_1(x)$ low, $\hat{M}_0(x)$ low): Do not target.
  4. **Sleeping Dogs** ($\hat{\tau}(x) < -\epsilon$): Strictly exclude.

---

### 2.5 Generalized Mix-Shift Decomposition (Zero-Denominator Safe)
For **any** ratio KPI $M = \frac{\sum N_i}{\sum D_i}$ (e.g., `CM2 %` uses $D=\text{GMV}$; `Return Rate` uses $D=\text{Settled Orders}$; `Conversion` uses $D=\text{Sessions}$), let $w_{i,t} = \frac{D_{i,t}}{\sum_j D_{j,t}}$ and $m_{i,t} = \frac{N_{i,t}}{D_{i,t}}$ (with **New/Churned Segment Convention**: if $D_{i,0} = 0$, set $m_{i,0} = M_0$; if $D_{i,1} = 0$, set $m_{i,1} = M_0$, preventing `0/0 = NaN` crashes while keeping 100% reconciliation):
- **Rate Effect:** $\sum_i w_{i,0}(m_{i,1} - m_{i,0})$
- **Mix Effect:** $\sum_i (w_{i,1} - w_{i,0})(m_{i,0} - M_0)$
- **Interaction Effect:** $\sum_i (w_{i,1} - w_{i,0})(m_{i,1} - m_{i,0})$
- **Hard Assertion:** $\left|(\text{Rate} + \text{Mix} + \text{Interaction}) - (M_1 - M_0)\right| < 10^{-6}$.

---

## 3. Multi-Dataset Strategy (Real-First Architecture, Relationships & Blind-Spot Overcomes)

> **Why No Single Public Real Dataset Covers Everything:** Corporate privacy keeps unit costs (`COGS`), shipping freight, returns, clickstream logs, and randomized A/B experiments locked inside private warehouses. Public datasets that claim to have *all* of them (`DataCo Smart Supply Chain`) are forensically proven to use synthetic modulo equations. MarginLens therefore uses a **Real-First Multi-Dataset Architecture**—using **100% real public datasets** for Logistics/Payments, Clickstream Funnels, Return/Cancellation Audits, and Randomized Experimentation/Uplift, paired with **TheLook** strictly for unified COGS/Inventory/Multi-DC Star Schema continuity.

### 3.1 Dataset Deep-Dive: Why We Use Each, What Is Special & How It Helps

| Dataset (`data/raw/` Folder) | Real / Synthetic & Scale | Why We Use It | What Is Special (Unique Signal) | How It Helps MarginLens |
| :--- | :--- | :--- | :--- | :--- |
| **1. Olist Brazilian E-Commerce** (`data/raw/olist/`) | **100% Real** (~99.4K orders, 9 relational CSVs) | Captures real marketplace unit logistics, multi-seller fulfillment, and payment fees | Native `freight_value`, `payment_installments`, seller-to-buyer zip coordinates, and `estimated vs delivered` SLA timestamps | Powers the **Real Logistics & SLA Bleed Diagnostics** + calibrates dimensionless **Freight-Elasticity** and **Late-Delivery Risk Multipliers** |
| **2. REES46 Multi-Category Store** (`data/raw/rees46/`) | **100% Real** (`3,000,000` events, `2019-11-01` → `2019-11-02`) | Replaces synthetic clickstream logs with actual human browsing & checkout | Tracks `view` (`2.917M`), `cart` (`38.3K`), `purchase` (`44.3K`), real SKU `price`, `brand`, `category_code`, and `user_session` | Powers **30-min Sessionization**, **Strict Sequential Funnel** (`View → Cart → Purchase`), and **Express Checkout (`View → Purchase`)** split |
| **3. Hillstrom MineThatData** (`data/raw/hillstrom/`) | **100% Real RCT** (64,000 customer rows) | Eliminates fake/circular synthetic A/B and uplift experiments | **Only open e-commerce RCT with native 12-month pre-experiment spend (`history` = $X$) AND 2-week post-experiment spend (`spend` = $Y$)** + random `Control / Mens / Womens` arms | Proves **SRM Gate + Control-p99 Winsorization + Pooled CUPED + Welch's $t$-test + T-Learner/DR-Learner Uplift** on 100% real human outcomes |
| **4. Criteo Uplift v2.1** (`data/raw/criteo/`) | **100% Real RCT** (13.9M rows; 2M–2.5M slice) | Stress-tests causal uplift models at production ad-tech scale | Huge unbiased randomized holdout (`85%` treatment / `15%` control) with `exposure`, `visit`, `conversion` | Validates **Qini Curve / AUUC**, **Placebo Refutation**, and large-scale **Imbalanced T-Learner vs. DR-Learner** stability |
| **5. UCI Online Retail II** (`data/raw/uci_online_retail/`) | **100% Real** (~1.06M UK transactions) | Benchmarks real return/cancellation rate sensitivity across baskets | Explicit `'C*'` cancellation `InvoiceNo` records paired with negative `Quantity` and `UnitPrice` | Cross-validates **Cancellation/Return Rate Skew** and **Small-Basket Return Write-offs** on real UK merchant invoices |
| **6. TheLook E-Commerce** (`data/raw/thelook/`) | **Synthetic Relational Core** (`users`, `orders`, `order_items`, `products`, `inventory_items`, `distribution_centers`) | Provides one unified foreign-key relational schema linking COGS + Inventory + Multi-DC + Returns | Native wholesale `cost` vs `retail_price` vs `sale_price`, `inventory_items` aging (`created_at`/`sold_at`), `Returned` status, and `distribution_center_id` | Powers the single-model **Power BI Star Schema**, **CM1→CM2→CM3 Waterfall**, **Split-Shipment Multi-DC Penalty**, and **DIO / GMROI** |

### 3.2 Cross-Dataset Relationship Architecture (How They Connect Without Fake Joins)

> **Golden Integrity Rule:** We **NEVER** fabricate cross-company foreign keys (e.g., never fake-join an Olist `order_id` to a REES46 `user_session`). Instead, the datasets connect across **4 clean analytical integration bridges**:

```text
[1. OLIST (100% Real Orders & Freight)]
   ├─► Standalone Mart: Real Freight-to-GMV %, Payment Installment Drag & SLA Delay Bleed
   └─► Dimensionless Calibration Bridge (Freight Elasticity + Delay Risk Multiplier)
          │
          ▼
[6. THELOOK (Unified Relational Core)] ◄── [5. UCI ONLINE RETAIL II (Real 'C*' Cancellation Benchmark)]
   ├─► Power BI Star Schema (CM1 → CM2 → CM3, Split-DC Penalty, DIO/GMROI, What-If)
   └─► Mix-Shift Root-Cause Engine (Exact Rate + Mix + Interaction -> Verified LLM Brief)

[2. REES46 (100% Real Clickstream)]
   └─► Funnel & Sessionization Mart (30-min SQL Sessions: Strict View → Cart → Purchase + Express Buy)

[3. HILLSTROM (64K Real RCT) + 4. CRITEO UPLIFT (Real Scale RCT)]
   └─► 6-Gate A/B Engine (SRM + Winsorized Pooled CUPED + Delta Method + Simpson)
   └─► Causal Uplift Engine (5-Fold T/DR-Learner + Qini AUUC + Promo ROI + Placebo Test)
```

### 3.3 Datasets Audited & Rejected (Iterative Elimination)
- **DataCo Smart Supply Chain (REJECTED):** Claims profit/shipping/discounts, but forensic analysis shows deterministic modulo-ID formulas—fake corporate data.
- **H&M Personalized Fashion (REJECTED):** 31.8M real transactions, but `price` is scaled/anonymized and lacks COGS, freight, returns, and clickstream.
- **Dunnhumby Complete Journey (REJECTED FOR E-COM):** Real grocery coupons (`COUPON_DISC`), but lacks COGS, shipping, returns, and digital clickstream.
- **Retailrocket (BEATEN BY REES46):** 2.75M real events, but all IDs/categories are hashed and lacks `price`, `category_code`, and `brand`.

### 3.4 Blind Spots per Dataset & How MarginLens Overcomes Each One

| Dataset | Specific Blind Spots / Traps | How MarginLens Overcomes It |
| :--- | :--- | :--- |
| **Olist** | (1) No SKU `COGS`; (2) BRL currency (`2016–2018`); (3) `2,961` multi-payment orders; (4) `981,148` duplicate zip rows + `40` non-Brazil coordinates (`lat=45.07, lng=121.11`); (5) `775` canceled/created orders with `0` items; (6) 4-digit São Paulo zips (`'9790'`) dropped leading zeros | Keep Olist BRL isolated; aggregate payments to `order_id`; **5-digit `LPAD` zip normalization**; filter geolocation to Brazil bounds (`lat∈[-35,7], lng∈[-75,-33]`) + `MEDIAN` centroid; use `LEFT JOIN` on `orders`; export dimensionless elasticities only |
| **REES46** | (1) `2019-Nov` file contains `view/cart/purchase` (no `remove_from_cart`), and `purchase (44.3K) > cart (38.3K)` due to Express Buy; (2) `960,185` (`32%`) `NULL` categories; (3) `2,161` `price <= 0`; (4) `24` shared `user_session`s across users & `915` same-second timestamp ties | Stream via DuckDB ZSTD Parquet; enforce **Strict Sequential Session Funnel** with deterministic tiebreaker (`view=1 → cart=2 → purchase=3`) + Express Buy split; partition by `user_session`; quarantine `price <= 0`; bucket `NULL` taxonomy |
| **Hillstrom** | (1) 3-arm `1/3` split (`21,387 / 21,307 / 21,306`); (2) `99.1%` zero `spend`; (3) Empirical $\rho(\text{history}, \text{spend}) = 0.0217$ (low CUPED gain on sparse 2w window!); (4) `mens=1 & womens=1` (`6,448` rows) are historical purchase covariates, NOT treatment arms | Parameterize 3-arm ratios; apply **Conditional Positive-Tail Winsorization**; honestly report low 2-week $\rho=0.0217$ on Hillstrom while demonstrating high-$\rho$ CUPED (`r = 0.8168`, `~66%` raw variance cut) on **UCI Year 1 → Year 2** repeat buyers |
| **Criteo Uplift** | (1) `f0–f11` anonymized; (2) `85% / 15%` imbalance; (3) Only **`3.6%`** (`428,212`) of `treatment=1` won the ad auction (`exposure=1`) | Enforce **Intent-to-Treat (`treatment`)** evaluation (never filter `exposure=1` which breaks randomization!); run DR-Learner vs T-Learner + Placebo A/A test |
| **UCI Online Retail II** | (1) Missing COGS/freight/sessions; (2) `22.77%` `NULL CustomerID`; (3) `5,327` non-merchandise codes (`POST`, `DOT`, `M`, `BANK CHARGES`); (4) `6` `'A*'` bad-debt adjustments (`-£53.6K`); (5) `±80,995` self-canceling whale washout; (6) `34,337` duplicate lines | Strip non-merchandise & `'A*'` invoices; pair `'C*'` cancellations + washouts cleanly; retain guests as `'GUEST_ANON'`; use `Yr1→Yr2` repeat customers (`5,942` buyers, `r = 0.8168`) for real continuous-spend CUPED validation |
| **TheLook** | (1) `49.97%` (`90,828`) `Processing`/`Shipped` across all years; (2) Pre-2023 vs 2023+ repeat spend has artificial negative correlation (`r = -0.2431`); (3) US-only DCs vs global users; (4) `orders` mixed naive/TZ timestamps | Enforce uniform `TIMESTAMPTZ` + `UTC`; track **Settled vs Delivered-Proxy** modes; apply **Zone-Capped Logistics Tiers** + `[Modeled]` badges; never use synthetic TheLook spend correlation for CUPED proofs |

### 3.5 Verified Local Dataset Inventory (`data/raw/`)

| Dataset Folder | Files Verified on Disk | Verified Rows | Total Disk Size | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `data/raw/olist/` | 9 official CSVs (`orders`, `order_items`, `order_payments`, `order_reviews`, `customers`, `products`, `sellers`, `geolocation`, `category_translation`) | `99,441` orders / `112,650` items / `1,000,163` geo rows | `~119.36 MB` | Complete official Olist marketplace bundle |
| `data/raw/rees46/` | `rees46_2019_nov_3m.csv` | `3,000,000` real events | `384.26 MB` | `2019-11-01` to `2019-11-02` (`view`, `cart`, `purchase`) |
| `data/raw/hillstrom/` | `hillstrom_email.csv` | `64,000` RCT users | `3.78 MB` | Complete real e-commerce email RCT (`history` + `spend`) |
| `data/raw/criteo/` | `criteo-research-uplift-v2.1.csv.gz` | `13,979,592` RCT rows | `297.00 MB` | Complete compressed Criteo AI Lab RCT |
| `data/raw/uci_online_retail/` | `online_retail_II.xlsx` | ~1.06M UK rows (2 sheets) | `43.51 MB` | Real UK transactions + `'C*'` cancellations |
| `data/raw/thelook/` | `orders.csv`, `order_items.csv`, `products.csv`, `users.csv` | `125,226` orders / `181,759` items / `29,120` products / `100,000` users | `48.86 MB` | `events.csv` replaced by real **REES46**; `distribution_centers` (`id 1–10`) & optional `inventory_items` can be added from BigQuery/Kaggle if full DIO timestamps are needed |

### 3.6 Domain Isolation & Anti-Frankenstein Policy (How Different Datasets Stay Accurate)
Because `Olist` (Brazil BRL, 2016–2018), `REES46` (Electronics/Retail Clickstream, 2019), `Hillstrom` (US Email RCT, 2008), `Criteo` (Ad-Tech RCT), `UCI` (UK Giftware GBP, 2009–2011), and `TheLook` (Apparel USD) operate under **completely different business conditions**, MarginLens enforces 4 strict isolation boundaries so one dataset's conditions **never corrupt** another's outputs:
1. **Zero Cross-Dataset Row Blending:** Each dataset lives in its own isolated mart namespace (`dataset_id` in DuckDB/Parquet & API), never joined or summed into a fake combined table.
2. **Domain Config Contract (`config/domains.yaml`):** Every `dataset_id` explicitly registers its native `currency` (`BRL`, `GBP`, `USD`), `snapshot_max_date` (for cohort maturity instead of system clock), `return_definition`, `expected_arm_ratios`, and **relative** guardrail bounds (`% of baseline` rather than hardcoded `$` cutoffs).
3. **Explicit Logistics Mode Switch (No Forced Olist Distortion):** Olist's heavy-freight Brazil ratios never overwrite real datasets—when viewing `TheLook`, the user explicitly chooses between `[US Parcel Carrier Rate Card]` (default apparel) vs. `[Olist-Elasticity Stress Test]` (sensitivity simulation).
4. **Canonical Engine Invariance:** Instead of blending datasets, we run the *same deterministic math engines* (Mix-Shift, 6-Gate A/B, Funnel Sessionizer, Return Pareto) independently per isolated domain—proving our formulas generalize across real UK, Brazilian, US, and clickstream edge cases without breaking.

### 3.7 Database Connectivity & Schema Isolation Architecture (`data/marginlens.duckdb`)
To make cross-dataset contamination **structurally impossible** at the database layer:
```text
data/marginlens.duckdb
├── SCHEMA olist        ──► Reads ONLY data/parquet/olist/*.parquet        (BRL, 2016-2018)
├── SCHEMA rees46       ──► Reads ONLY data/parquet/rees46/*.parquet       (USD, 2019-Nov)
├── SCHEMA hillstrom    ──► Reads ONLY data/parquet/hillstrom/*.parquet    (USD, 2008 3-Arm RCT)
├── SCHEMA criteo       ──► Reads ONLY data/parquet/criteo/*.parquet       (Ad-Tech 2-Arm RCT)
├── SCHEMA uci_retail   ──► Reads ONLY data/parquet/uci_retail/*.parquet   (GBP, 2009-2011)
├── SCHEMA thelook      ──► Reads ONLY data/parquet/thelook/*.parquet      (USD, Apparel Core)
└── SCHEMA meta         ──► dataset_registry, qa_audit_log, ingestion_runs (Governance ONLY)
```
- **Hard Connectivity Rules:**
  1. Every SQL transform and FastAPI repository method requires an explicit `dataset_id` validated against `config/domains.yaml`.
  2. **Zero Cross-Schema Joins:** No view or query in `sql/` ever references two domain schemas (`olist.*` + `thelook.*` in the same `FROM`/`JOIN` is forbidden and verified by `pytest`).
  3. **CSV Multiline & Type Safety:** Ingestion always runs through DuckDB's RFC-4180 CSV parser (`read_csv_auto`)—never naive line-splitting (which miscounts embedded `\n` newlines inside Olist review comments!).
  4. **TheLook 50% In-Flight Synthetic Artifact Guard:** Empirical audit shows `90,828 / 181,759` (`50.0%`) of TheLook `order_items` across all years have `Processing`/`Shipped` status randomly sampled by Looker's generator (`18,232` `Returned`, `45,609` `Complete`, `27,090` `Cancelled`). Both **Strict Settled (`Complete + Returned`)** and **Delivered-Proxy (`Complete + Shipped + Returned`)** margin modes are explicitly tracked.

---

## 4. Failure Modes, Fake Decisions, Hallucinations & Exact Mitigations

### 4.1 Data, Logistics & Warehouse Traps
1. **In-Flight Order Distortion (`Processing` / `Shipped`):** Counting them as `NetRev = 0` with full `COGS > 0` creates fake `-100%` recent margin crashes. *Fix:* Filter CM1/CM2 realization strictly to settled statuses (`Complete`, `Returned`), and report `In-Flight GMV` separately.
2. **Right-Censoring & Cohort Survivorship Bias:** Orders `< 21 days` old haven't realized their return curve yet; similarly, counting users signed up 15 days ago in `D90 Retention` drags retention toward `0%`. *Fix:* Enforce **D+21 Matured Vintage toggle** + cohort maturity eligibility mask (`snapshot_date - cohort_date >= k`).
3. **US-DC vs. Global-User Haversine Explosion:** TheLook `distribution_centers` are US-only while `users` are worldwide—linear Haversine pricing charges `$400` shipping on a `$25` shirt in Beijing! *Fix:* Apply **Zone-Capped Logistics Tiers** (`Local <250 km`, `Regional <1200 km`, `National <4000 km`, `International Zone Cap`).
4. **Sold-Only GMROI & Synthetic Time-Travel DIO:** Computing inventory cost only on `sold_at IS NOT NULL` inflates GMROI `5x–10x`, while negative `sold_at - created_at` timestamps in synthetic tables corrupt DIO. *Fix:* Include all unsold stock in `Avg Inventory Cost`, audit `sold_at >= created_at`, and quarantine/flag synthetic anomalies.
5. **Anonymous Event Drop, Midnight Session Splits & Bot Scrapers:** Inner joining `events` on `user_id` deletes pre-login traffic; partitioning sessions by `(visitor_key, date)` breaks midnight sessions; bots with `5,000` pageviews wreck conversion rates. *Fix:* `visitor_key = COALESCE(CAST(user_id AS VARCHAR), session_id)`, partition strictly by `visitor_key`, and add a **Bot Session Filter** (`> 100 events/session` or `< 1s` inter-event burst).
6. **Discount Double-Counting:** Subtracting `retail_price - sale_price` from `sale_price`. *Fix:* Bridge `MSRP -> Markdown -> GMV (sale_price) -> Return Loss -> NetRev`.
7. **8 GB RAM OOM on `events.csv`:** Reading 2.4M+ CSV rows into `pandas`. *Fix:* Stream CSV → ZSTD Parquet via **DuckDB out-of-core execution**.

### 4.2 Statistical, Experimental & ML Traps
8. **SRM Ignored:** Telemetry loss in one arm creates fake lift. *Fix:* Mandatory Gate 1 (`p < 0.001`) locks output to `INVALID_SRM`.
9. **Immortal-Time / Timestamp Leakage in CUPED $X$:** Including orders at `t >= t_assign` in `pre_exp_spend` creates fake `85%` variance reduction and biased lift. *Fix:* Strict second-level cutoff `order.created_at < assignment_timestamp`.
10. **Post-CUPED P-Hacking:** Switching between Raw Welch and CUPED after seeing which gives `p < 0.05`. *Fix:* Pre-register CUPED whenever blinded pooled $|\rho(X, Y)| \ge 0.15$.
11. **Cluster Correlation in Order-Level Ratio Metrics:** Running row-level t-tests on `Return Rate` or `CM2/Order` when randomized by `user_id` creates fake low p-values. *Fix:* User-level aggregation + **Delta Method variance**.
12. **Underpowered Type-M Noise & Fixed-Scale Thresholds:** Calling `SHIP` on small samples (`N < N_req`) exaggerates effect sizes, and flat `-$0.50` guardrails fail on `$5` vs `$500` items. *Fix:* **Gate 0 Power/MDE Gate** + hybrid relative/absolute guardrails.
13. **Per-Arm CUPED $\theta$ Bias:** Estimating $\theta$ separately per arm leaks treatment status. *Fix:* Compute $\theta$ strictly on **pooled** arrays.
14. **Self-Fulfilling Synthetic Uplift & Positivity Violations:** Training LightGBM on a clean linear formula you just wrote gives fake `0.95 AUUC`; running uplift on non-randomized VIP promos violates positivity. *Fix:* Inject latent noise, validate on **real Hillstrom/Criteo uplift data**, enforce propensity overlap ($0.05 < e(x) < 0.95$), and run **Placebo A/A Permutation** (AUUC $\approx 0$).

### 4.3 GenAI, Mix-Shift & Frontend Hallucination Traps (v2.1)
15. **LLM Arithmetic & Entity-Number Mismatch:** Asking LLM to do math, or letting a naive numeric regex pass *"Accessories drove -61.2%"* when JSON said **Outerwear** drove `-61.2%`. *Fix:* Zero math in LLM + **Entity-Value Binding Verifier**.
16. **Non-Numeric Qualitative Excuse Hallucination:** LLM inventing *"Chicago snowstorm delays"* or *"competitor discounts"* absent from data. *Fix:* Prompt & Pydantic `evidence_citations` ban external real-world excuses not backed by an explicit dataset field.
17. **Stale Filter Context & Mix-Shift `0/0` Crash:** Running global Mix-Shift when UI has `Category=Outerwear` filtered, or crashing on brand-new categories (`D_{i,0}=0`). *Fix:* Enforce `filter_hash` verification between UI and AI response + baseline `M_0` fallback for `D=0` segments.
18. **Silent UI Fallback Illusion & Correlation Overclaiming:** Frontend silently displaying hardcoded mock JSON when API fails, or narrative claiming causation from observational Mix-Shift. *Fix:* Mandatory `[LIVE API]` vs `[STATIC SNAPSHOT]` banner + `evidence_basis` schema lock + deterministic Python fallback brief.

---

## 5. Senior Full-Stack UI/UX Design System (Anti-AI-Slop Standard)

Built to look like **Linear / Stripe Dashboard / Vercel Analytics / Datadog**—never like an AI-generated template.

### 5.1 Strict Anti-Patterns (Banned)
- **NO** purple/indigo/pink gradients, neon glows, or `backdrop-blur` glassmorphism cards.
- **NO** `✨` sparkle icons, "AI Magic" labels, or `hover:scale-105` bouncy cards.
- **NO** marketing hero sections inside the app; **NO** 3D charts, rainbow palettes, or multi-slice pie charts.

### 5.2 Typography, Palette & Component Rules
- **Fonts:** `Geist Sans` / `IBM Plex Sans` for UI + `JetBrains Mono` / `Geist Mono` with `font-variant-numeric: tabular-nums` on **every** number, table cell, p-value, and ms latency badge.
- **Palette:** `#FAFAFA` canvas, `#FFFFFF` cards, `1px solid #E4E4E7` hairline borders (`rounded-md` / `6px`), `#09090B` ink, `#52525B` secondary ink. Semantic colors (`#059669` SHIP/positive, `#B45309` HOLD/modeled, `#DC2626` KILL/leak) appear **only** on data deltas and verdict pills.
- **Buttons:** Solid `#18181B` primary CTA (`h-8` / `32px`, `rounded-md`, zero gradient, fixed width during loading), `#FFFFFF` + `1px solid #D4D4D8` secondary buttons.
- **Provenance Transparency:** Modeled/calibrated figures (`ship_out`, `pg_fee`, synthetic promos) display a muted `[Modeled]` mono badge with tooltip formula.

---

## 6. Requirements & Layer-by-Layer Tech Stack

- **Local Environment:** Windows, 8 GB+ RAM, 4–5 GB SSD, `Python 3.13.7`, `Git 2.52.0`, PostgreSQL 16 + pgAdmin 4, Power BI Desktop, Node.js 20 LTS.
- **Data & SQL:** `DuckDB` (out-of-core ETL & marts), `ZSTD Parquet`, `PostgreSQL 16` (`EXPLAIN (ANALYZE, BUFFERS)` benchmarks).
- **Analytics, Stats & ML:** `pandas`, `numpy`, `pyarrow`, `scipy`, `statsmodels`, `scikit-learn`, `lightgbm`.
- **AI & Backend:** `pydantic`, `Gemini API` / `Groq`, `FastAPI`, `uvicorn`, `pytest`.
- **Frontend & Hosting:** `Next.js` (App Router, TypeScript, Tailwind CSS, Recharts/ECharts) on **Vercel** + `FastAPI` Docker service on **Hugging Face Spaces / Render** (with static snapshot fallback mode).

---

## 7. Phase-by-Phase Execution Plan (Phases 1–6)

1. **Phase 1 — Scaffold, `.venv` & Data QA:** Monorepo layout, Python 3.13 dependency lock, DuckDB streaming CSV → ZSTD Parquet, `run_data_quality_audit` (separating `Processing`/`Shipped` vs settled orders, flagging `NULL user_id`).
2. **Phase 2 — Kimball Star Schema, Multi-Source Calibration & SQL Benchmarks:** Star Schema DDL, Olist normalized freight/SLA calibration, 30-min sessionization, Split-DC & Inventory DIO marts, PostgreSQL `EXPLAIN (ANALYZE, BUFFERS)` before/after proofs.
3. **Phase 3 — Power BI 3-Page Suite:** `CM1→CM2→CM3` Waterfall + What-If Simulator, Funnel & D+21 Matured Cohorts, Warehouse Split-DC / DIO / Return Abuse Pareto `.pbix` + screenshots.
4. **Phase 4 — 6-Gate Experimentation & Uplift ML:** Power + SRM + Control-p99 Winsorize + Pooled CUPED + Delta Method Ratios + Simpson check; 5-Fold T-Learner & DR-Learner + Placebo A/A refutation + `pytest` suite.
5. **Phase 5 — Mix-Shift AI Engine, FastAPI & Next.js UI:** Generalized Mix-Shift decomposer, Entity-Value Binding Verifier, FastAPI endpoints, 4-tab anti-AI-slop Next.js UI (including Margin Leak Diagnostics: Split-DC, DIO, Free-Shipping Threshold, Serial Returners).
6. **Phase 6 — Deployment & Portfolio Packaging:** Vercel + Docker FastAPI deploy, static snapshot fallback, final README with reproducible benchmarks.

---

## 8. Complete Feature & Function Catalog

| Module | Function | Core Working | Why It Exists |
| :--- | :--- | :--- | :--- |
| `etl/ingest.py` | `ingest_csv_to_parquet()` | DuckDB out-of-core CSV → ZSTD Parquet | Prevents 8 GB RAM crash on `2.4M` event rows |
| `etl/qa.py` | `run_data_quality_audit()` | Checks PK/FK, negative costs, timestamps, in-flight separation | Blocks silent join inflation & censoring bias |
| `etl/logistics.py` | `calibrate_shipping_and_split_dc()` | Haversine DC↔user distance + Olist normalized curve + multi-DC order flag | Captures distance & split-shipment freight bleed |
| `etl/inventory.py` | `compute_inventory_health()` *(Optional BigQuery Ext.)* | Computes DIO (`sold_at - created_at`) & category GMROI when `inventory_items.csv` is supplied | Surfaces deadstock & markdown margin drag |
| `experimentation/ab.py` | `evaluate_experiment()` | Power → SRM → Control-p99 Winsorize → Pooled CUPED → Delta Method → Simpson | Eliminates fake winners & cluster p-value bugs |
| `uplift/models.py` | `train_uplift_with_placebo()` | 5-fold OOF T-Learner/DR-Learner on `CM2` + shuffled-T Placebo check | Stops promo leakage & proves zero feature leakage |
| `uplift/simulator.py` | `simulate_shipping_threshold()` | Evaluates CM2 impact across `$35–$85` free-shipping thresholds | Prevents filler-cart shipping losses |
| `root_cause/mix_shift.py` | `decompose_kpi_mix_shift()` | Generalized Rate + Mix + Interaction for any numerator/denominator KPI | Reconciles `100.0%` of weekly KPI shifts |
| `root_cause/ai_brief.py` | `generate_verified_brief()` | Pydantic LLM brief + **Entity-Value Binding Verifier** + fallback template | Guarantees zero hallucinated numbers or misattributions |
