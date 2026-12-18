# MarginLens — Phase 1 Data Ingestion & Quality Audit Report

> **Architecture Guarantee:** Every dataset resides in its own isolated DuckDB schema (`olist`, `rees46`, `hillstrom`, `criteo`, `uci_retail`, `thelook`). All QA queries passed cross-schema SQL boundary validation.

## 1. Ingestion & ZSTD Parquet Compression Summary

| Dataset | Table | Rows | Raw Size (MB) | Parquet Size (MB) | Compression |
| :--- | :--- | ---: | ---: | ---: | ---: |
| `criteo` | `experiments` | 13,979,592 | 297.00 | 177.18 | 1.7x |
| `hillstrom` | `experiments` | 64,000 | 3.78 | 0.32 | 11.9x |
| `olist` | `category_translation` | 71 | 0.00 | 0.00 | 1.3x |
| `olist` | `customers` | 99,441 | 8.17 | 3.92 | 2.1x |
| `olist` | `geolocation` | 1,000,163 | 58.44 | 12.40 | 4.7x |
| `olist` | `order_items` | 112,650 | 14.31 | 3.82 | 3.7x |
| `olist` | `order_payments` | 103,886 | 5.39 | 2.18 | 2.5x |
| `olist` | `order_reviews` | 99,224 | 13.78 | 5.26 | 2.6x |
| `olist` | `orders` | 99,441 | 16.84 | 5.92 | 2.8x |
| `olist` | `products` | 32,951 | 2.27 | 0.82 | 2.8x |
| `olist` | `sellers` | 3,095 | 0.16 | 0.07 | 2.2x |
| `rees46` | `events` | 3,000,000 | 384.26 | 51.10 | 7.5x |
| `thelook` | `distribution_centers` | 10 | 0.00 | 0.00 | 0.4x |
| `thelook` | `order_items` | 181,759 | 18.94 | 4.60 | 4.1x |
| `thelook` | `orders` | 125,226 | 9.81 | 1.89 | 5.2x |
| `thelook` | `products` | 29,120 | 4.12 | 1.25 | 3.3x |
| `thelook` | `users` | 100,000 | 15.99 | 3.49 | 4.6x |
| `uci_retail` | `transactions` | 1,067,371 | 43.51 | 6.25 | 7.0x |

## 2. Domain-Isolated Data Quality Findings

| Dataset | Check | Severity | Metric | Detail |
| :--- | :--- | :---: | ---: | :--- |
| `olist` | `orders_pk_unique` | **PASS** | 0.00 | 99,441 unique / 99,441 total orders |
| `olist` | `multi_payment_orders` | **WARN** | 2,961.00 | Orders with >1 payment row (aggregate payments to order_id before joining items) |
| `olist` | `geolocation_duplicate_zip_rows` | **WARN** | 981,148.00 | Duplicate zip rows in geolocation (must deduplicate to 1 lat/lng per zip before joining) |
| `olist` | `unmapped_customer_zips_post_lpad` | **PASS** | 279.00 | 279 customers unmapped after 5-digit LPAD fix (<0.5%) |
| `olist` | `duplicate_review_ids` | **WARN** | 814.00 | Duplicate review_id rows across multi-order reviews |
| `olist` | `untranslated_product_categories` | **WARN** | 2.00 | Portuguese categories missing English translation row (fallback to raw name) |
| `olist` | `geolocation_out_of_brazil_coords` | **WARN** | 40.00 | Geolocation pins outside Brazil bounding box (must filter before MEDIAN centroid) |
| `olist` | `orders_without_line_items` | **WARN** | 775.00 | Canceled/unavailable orders with 0 order_items rows (preserve via LEFT JOIN) |
| `olist` | `non_positive_price_or_neg_freight` | **PASS** | 0.00 | Items with freight_value < 0 or price <= 0 |
| `olist` | `delivery_timestamp_inversions` | **PASS** | 0.00 | Orders where delivered_at < purchase_timestamp |
| `olist` | `in_flight_orders_count` | **PASS** | 1,729.00 | 1,729 in-flight orders separated from settled margin |
| `rees46` | `null_category_pct` | **WARN** | 32.01 | 960,185 / 3,000,000 events missing category_code (mapped to 'uncategorized') |
| `rees46` | `null_brand_pct` | **WARN** | 14.88 | 446,392 / 3,000,000 events missing brand (mapped to 'unbranded') |
| `rees46` | `non_positive_price_events` | **WARN** | 2,161.00 | Events with price <= 0 (quarantined from revenue metrics) |
| `rees46` | `express_checkout_purchase_gt_cart` | **WARN** | 6,059.00 | purchases=44,315 vs cart=38,256 (requires sequential funnel + direct-buy split) |
| `rees46` | `bot_candidate_sessions_gt100` | **WARN** | 136.00 | Sessions with >100 events flagged for bot sensitivity filter |
| `rees46` | `multi_user_shared_sessions` | **WARN** | 24.00 | user_session UUIDs shared across >1 user_id (partition sessions by user_session) |
| `rees46` | `same_second_timestamp_ties` | **WARN** | 915.00 | (user_session, event_time) timestamp ties requiring deterministic view->cart->purchase order |
| `hillstrom` | `three_arm_balance_spread` | **PASS** | 81.00 | Total=64,000 across 3 arms (max arm count diff=81) |
| `hillstrom` | `zero_spend_inflation_pct` | **WARN** | 99.10 | 63,422 / 64,000 rows have spend=0 (use conditional positive-tail Winsorization) |
| `hillstrom` | `pre_post_spend_corr` | **WARN** | 0.02 | Pearson r(history, spend)=0.0217 (low r on 2w sparse spend; high-r CUPED proven on UCI Yr1->Yr2 r=0.817) |
| `hillstrom` | `mens_womens_history_flags_overlap` | **PASS** | 6,448.00 | Users with mens=1 AND womens=1 (historical buyer covariates, NOT treatment arms) |
| `hillstrom` | `negative_spend_or_history` | **PASS** | 0.00 | Rows with negative history or spend |
| `criteo` | `row_count_and_null_check` | **PASS** | 13,979,592.00 | 13,979,592 RCT rows, 0 NULL f0 rows |
| `criteo` | `control_exposure_leakage` | **PASS** | 0.00 | Control users with exposure=1 (must be 0 for clean holdout) |
| `criteo` | `treated_exposure_rate_pct` | **WARN** | 3.60 | Only 3.60% of treatment=1 won ad auction (must evaluate ITT 'treatment', never filter exposure=1) |
| `criteo` | `treatment_allocation_pct` | **PASS** | 85.00 | 85.00% treated / 15.00% control (expected ~85/15) |
| `criteo` | `baseline_conversion_pct` | **PASS** | 0.29 | Overall conversion rate = 0.2917% |
| `uci_retail` | `cancellations_count` | **PASS** | 22,951.00 | 22,951 / 1,067,371 cancellation/negative-qty invoice lines |
| `uci_retail` | `non_merchandise_stock_codes` | **WARN** | 5,327.00 | Rows with POST/DOT/M/BANK CHARGES codes (must exclude from product unit economics) |
| `uci_retail` | `null_customer_id_pct` | **WARN** | 22.77 | 243,007 guest/unidentified rows retained via 'GUEST_ANON' key |
| `uci_retail` | `negative_unit_price_bad_debt` | **WARN** | 5.00 | Rows with unit_price < 0 (bad debt adjustments to quarantine) |
| `uci_retail` | `zero_unit_price_rows` | **WARN** | 6,202.00 | Rows with unit_price = 0 (manual stock write-offs/gifts to separate from GMV) |
| `uci_retail` | `exact_duplicate_invoice_lines` | **WARN** | 34,337.00 | Exact duplicate invoice lines (deduplicate or flag POS rescan rows in Phase 2) |
| `uci_retail` | `accounting_adjustments_A_prefix` | **WARN** | 6.00 | InvoiceNo starting with 'A' (accounting bad-debt write-offs down to -53,594 GBP; exclude from GMV) |
| `uci_retail` | `extreme_whale_washout_qty` | **WARN** | 4.00 | Lines with |quantity| >= 50,000 (+80,995 / -80,995 self-canceling order washout) |
| `thelook` | `in_flight_synthetic_share_pct` | **WARN** | 49.97 | 90,828 / 181,759 items are Processing/Shipped (track Settled vs Delivered-Proxy modes) |
| `thelook` | `orphan_order_foreign_keys` | **PASS** | 0.00 | order_items missing parent order_id |
| `thelook` | `orphan_product_foreign_keys` | **PASS** | 0.00 | order_items missing parent product_id |
| `thelook` | `timestamp_inversions` | **PASS** | 0.00 | Rows with delivered_at < shipped_at or returned_at < delivered_at |
| `thelook` | `non_positive_price_or_cost` | **PASS** | 0.00 | Items with sale_price <= 0 or product.cost <= 0 |
| `thelook` | `products_cost_gte_retail` | **PASS** | 0.00 | Catalog SKUs where cost >= retail_price |
