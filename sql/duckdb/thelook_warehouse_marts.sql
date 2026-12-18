-- TheLook Apparel Core Isolated Star Schema & Unit Economics Marts
-- Implements CM1 -> CM2 hierarchy, Split-Shipment Multi-DC penalty, Zone-Capped Shipping [Modeled],
-- Settled vs Delivered-Proxy comparison, and Maturity-Eligible 90-Day Cohorts.

CREATE OR REPLACE TABLE thelook.dim_distribution_centers AS
SELECT id AS distribution_center_id, name AS dc_name, latitude AS dc_lat, longitude AS dc_lng
FROM thelook.distribution_centers;

CREATE OR REPLACE TABLE thelook.dim_products AS
SELECT
    p.id AS product_id,
    p.name AS product_name,
    p.category,
    p.brand,
    p.department,
    p.sku,
    p.cost,
    p.retail_price,
    p.distribution_center_id,
    dc.dc_name,
    dc.dc_lat,
    dc.dc_lng
FROM thelook.products p
LEFT JOIN thelook.dim_distribution_centers dc
  ON p.distribution_center_id = dc.distribution_center_id;

CREATE OR REPLACE TABLE thelook.dim_users AS
SELECT
    id AS user_id,
    age,
    gender,
    country,
    state,
    city,
    traffic_source,
    latitude AS user_lat,
    longitude AS user_lng,
    created_at AS user_created_at,
    DATE_TRUNC('month', created_at AT TIME ZONE 'UTC')::DATE AS cohort_month
FROM thelook.users;

CREATE OR REPLACE TABLE thelook.fact_order_items AS
WITH enriched AS (
    SELECT
        oi.id AS order_item_id,
        oi.order_id,
        oi.user_id,
        oi.product_id,
        oi.status,
        CASE
            WHEN oi.status = 'Complete' THEN 'SETTLED_COMPLETE'
            WHEN oi.status = 'Returned' THEN 'SETTLED_RETURNED'
            WHEN oi.status = 'Cancelled' THEN 'CANCELLED'
            ELSE 'IN_FLIGHT'
        END AS status_group,
        oi.created_at,
        DATE_TRUNC('month', oi.created_at AT TIME ZONE 'UTC')::DATE AS order_month,
        oi.shipped_at,
        oi.delivered_at,
        oi.returned_at,
        dp.retail_price AS msrp_usd,
        GREATEST(0.0, dp.retail_price - oi.sale_price) AS catalog_markdown_usd,
        oi.sale_price AS gmv_usd,
        dp.cost AS unit_cost_usd,
        dp.category,
        dp.brand,
        dp.department,
        dp.distribution_center_id,
        dp.dc_name,
        du.country,
        du.state,
        du.traffic_source,
        du.gender,
        du.cohort_month,
        2.0 * 6371.0 * ASIN(
            LEAST(
                1.0,
                SQRT(
                    POWER(SIN(RADIANS(du.user_lat - dp.dc_lat) / 2.0), 2)
                    + COS(RADIANS(dp.dc_lat)) * COS(RADIANS(du.user_lat))
                    * POWER(SIN(RADIANS(du.user_lng - dp.dc_lng) / 2.0), 2)
                )
            )
        ) AS distance_km,
        COUNT(*) OVER (PARTITION BY oi.order_id) AS items_in_order,
        COUNT(*) OVER (PARTITION BY oi.order_id, dp.distribution_center_id) AS items_in_dc_shipment,
        COUNT(DISTINCT dp.distribution_center_id) OVER (PARTITION BY oi.order_id) AS split_dc_count
    FROM thelook.order_items oi
    JOIN thelook.dim_products dp ON oi.product_id = dp.product_id
    JOIN thelook.dim_users du ON oi.user_id = du.user_id
),
costed AS (
    SELECT
        *,
        CASE
            WHEN country IN ('United States', 'USA') AND distance_km < 250 THEN '01_Local (<250km)'
            WHEN country IN ('United States', 'USA') AND distance_km < 1200 THEN '02_Regional (250-1200km)'
            WHEN country IN ('United States', 'USA') THEN '03_National (1200km+)'
            ELSE '04_International_Zone'
        END AS logistics_zone,
        -- Modeled outbound shipment fee per DC-shipment (Apparel Rate Card, allocated evenly across items in DC shipment)
        CASE
            WHEN status = 'Cancelled' THEN 0.0
            WHEN country IN ('United States', 'USA') AND distance_km < 250
                THEN LEAST(4.95, 3.25 + 0.004 * distance_km) / items_in_dc_shipment
            WHEN country IN ('United States', 'USA') AND distance_km < 1200
                THEN LEAST(6.95, 4.00 + 0.0025 * distance_km) / items_in_dc_shipment
            WHEN country IN ('United States', 'USA')
                THEN LEAST(8.95, 4.75 + 0.0015 * LEAST(distance_km, 4000)) / items_in_dc_shipment
            ELSE 9.50 / items_in_dc_shipment
        END AS ship_out_modeled_usd,
        -- Olist-Elasticity Heavy-Freight Stress Test scenario (1.6x logistics inflation)
        CASE
            WHEN status = 'Cancelled' THEN 0.0
            WHEN country IN ('United States', 'USA') AND distance_km < 250
                THEN LEAST(7.90, 5.20 + 0.0064 * distance_km) / items_in_dc_shipment
            WHEN country IN ('United States', 'USA') AND distance_km < 1200
                THEN LEAST(11.10, 6.40 + 0.0040 * distance_km) / items_in_dc_shipment
            WHEN country IN ('United States', 'USA')
                THEN LEAST(14.30, 7.60 + 0.0024 * LEAST(distance_km, 4000)) / items_in_dc_shipment
            ELSE 15.20 / items_in_dc_shipment
        END AS ship_out_stress_usd,
        CASE
            WHEN status = 'Cancelled' THEN 0.0
            ELSE (0.85 / items_in_dc_shipment) + 0.25
        END AS pack_fee_modeled_usd,
        CASE
            WHEN status = 'Cancelled' THEN 0.0
            ELSE (0.022 * gmv_usd) + (0.30 / items_in_order)
        END AS pg_fee_modeled_usd
    FROM enriched
)
SELECT
    *,
    CASE
        WHEN status = 'Returned' THEN ship_out_modeled_usd
        ELSE 0.0
    END AS ship_ret_modeled_usd,
    CASE
        WHEN status = 'Returned' THEN ship_out_stress_usd
        ELSE 0.0
    END AS ship_ret_stress_usd,
    -- Strict Settled Accounting (Complete + Returned only)
    CASE WHEN status = 'Complete' THEN gmv_usd ELSE 0.0 END AS net_revenue_settled_usd,
    CASE
        WHEN status = 'Complete' THEN unit_cost_usd
        WHEN status = 'Returned' THEN 0.65 * unit_cost_usd
        ELSE 0.0
    END AS effective_cogs_settled_usd,
    -- Delivered-Proxy Accounting (Complete + Shipped + Returned)
    CASE WHEN status IN ('Complete', 'Shipped') THEN gmv_usd ELSE 0.0 END AS net_revenue_proxy_usd,
    CASE
        WHEN status IN ('Complete', 'Shipped') THEN unit_cost_usd
        WHEN status = 'Returned' THEN 0.65 * unit_cost_usd
        ELSE 0.0
    END AS effective_cogs_proxy_usd
FROM costed;

CREATE OR REPLACE TABLE thelook.fact_order_items_enriched AS
SELECT
    *,
    (net_revenue_settled_usd - effective_cogs_settled_usd) AS cm1_settled_usd,
    CASE
        WHEN status IN ('Complete', 'Returned') THEN
            (net_revenue_settled_usd - effective_cogs_settled_usd)
            - ship_out_modeled_usd - ship_ret_modeled_usd - pack_fee_modeled_usd - pg_fee_modeled_usd
        ELSE 0.0
    END AS cm2_settled_usd,
    (net_revenue_proxy_usd - effective_cogs_proxy_usd) AS cm1_proxy_usd,
    CASE
        WHEN status IN ('Complete', 'Shipped', 'Returned') THEN
            (net_revenue_proxy_usd - effective_cogs_proxy_usd)
            - ship_out_modeled_usd - ship_ret_modeled_usd - pack_fee_modeled_usd - pg_fee_modeled_usd
        ELSE 0.0
    END AS cm2_proxy_usd,
    CASE
        WHEN status IN ('Complete', 'Shipped', 'Returned') THEN
            (net_revenue_proxy_usd - effective_cogs_proxy_usd)
            - ship_out_stress_usd - ship_ret_stress_usd - pack_fee_modeled_usd - pg_fee_modeled_usd
        ELSE 0.0
    END AS cm2_proxy_stress_usd
FROM thelook.fact_order_items;

CREATE OR REPLACE TABLE thelook.mart_unit_economics AS
WITH max_dt AS (
    SELECT
        MAX(created_at AT TIME ZONE 'UTC')::DATE AS max_date,
        DATE_TRUNC('month', MAX(created_at AT TIME ZONE 'UTC'))::DATE AS max_month,
        (DATE_TRUNC('month', MAX(created_at AT TIME ZONE 'UTC')) + INTERVAL '1 month' - INTERVAL '1 day')::DATE AS max_month_end
    FROM thelook.orders
)
SELECT
    f.order_month,
    (f.order_month < m.max_month OR m.max_date >= m.max_month_end) AS is_full_month,
    f.category,
    f.dc_name,
    f.traffic_source,
    f.logistics_zone,
    COUNT(*) AS total_items,
    COUNT(*) FILTER (WHERE f.status IN ('Complete', 'Returned')) AS settled_items,
    COUNT(*) FILTER (WHERE f.status = 'Returned') AS returned_items,
    COUNT(*) FILTER (WHERE f.status IN ('Complete', 'Shipped', 'Returned')) AS proxy_delivered_items,
    COUNT(*) FILTER (WHERE f.status = 'Cancelled') AS cancelled_items,
    COUNT(*) FILTER (WHERE f.status IN ('Processing', 'Shipped')) AS in_flight_items,
    COUNT(*) FILTER (WHERE f.split_dc_count > 1) AS split_shipment_items,
    COALESCE(SUM(f.gmv_usd) FILTER (WHERE f.status IN ('Complete', 'Returned')), 0.0) AS settled_gmv_usd,
    COALESCE(SUM(f.net_revenue_settled_usd), 0.0) AS settled_net_rev_usd,
    COALESCE(SUM(f.effective_cogs_settled_usd), 0.0) AS settled_cogs_usd,
    COALESCE(SUM(f.ship_out_modeled_usd) FILTER (WHERE f.status IN ('Complete', 'Returned')), 0.0) AS settled_ship_out_usd,
    COALESCE(SUM(f.ship_ret_modeled_usd) FILTER (WHERE f.status IN ('Complete', 'Returned')), 0.0) AS settled_ship_ret_usd,
    COALESCE(SUM(f.ship_out_modeled_usd + f.ship_ret_modeled_usd) FILTER (WHERE f.status IN ('Complete', 'Returned')), 0.0) AS settled_shipping_usd,
    COALESCE(SUM(f.pack_fee_modeled_usd + f.pg_fee_modeled_usd) FILTER (WHERE f.status IN ('Complete', 'Returned')), 0.0) AS settled_fulfill_pg_usd,
    COALESCE(SUM(f.cm1_settled_usd), 0.0) AS settled_cm1_usd,
    COALESCE(SUM(f.cm2_settled_usd), 0.0) AS settled_cm2_usd,
    COALESCE(SUM(f.gmv_usd) FILTER (WHERE f.status IN ('Complete', 'Shipped', 'Returned')), 0.0) AS proxy_gmv_usd,
    COALESCE(SUM(f.cm2_proxy_usd), 0.0) AS proxy_cm2_usd,
    COALESCE(SUM(f.cm2_proxy_stress_usd), 0.0) AS proxy_cm2_stress_usd
FROM thelook.fact_order_items_enriched f
CROSS JOIN max_dt m
GROUP BY 1, 2, 3, 4, 5, 6;

CREATE OR REPLACE TABLE thelook.mart_cohorts_90d AS
WITH snap AS (
    SELECT DATE_TRUNC('month', MAX(created_at AT TIME ZONE 'UTC'))::DATE AS max_month
    FROM thelook.orders
),
user_first_order AS (
    SELECT
        user_id,
        DATE_TRUNC('month', MIN(created_at AT TIME ZONE 'UTC'))::DATE AS first_order_month
    FROM thelook.fact_order_items_enriched
    WHERE status IN ('Complete', 'Shipped', 'Returned')
    GROUP BY 1
),
cohort_sizes AS (
    SELECT first_order_month, COUNT(*) AS cohort_users
    FROM user_first_order
    GROUP BY 1
),
offsets AS (
    SELECT UNNEST(RANGE(0, 13)) AS month_offset
),
cohort_grid AS (
    SELECT
        cs.first_order_month,
        o.month_offset,
        cs.cohort_users,
        (DATE_DIFF('month', cs.first_order_month, s.max_month) >= o.month_offset) AS is_maturity_eligible
    FROM cohort_sizes cs
    CROSS JOIN offsets o
    CROSS JOIN snap s
    WHERE DATE_DIFF('month', cs.first_order_month, s.max_month) >= o.month_offset
),
activity AS (
    SELECT
        u.first_order_month,
        DATE_DIFF('month', u.first_order_month, f.order_month) AS month_offset,
        COUNT(DISTINCT f.user_id) AS active_users,
        SUM(f.gmv_usd) AS cohort_gmv_usd,
        SUM(f.cm2_proxy_usd) AS cohort_cm2_proxy_usd
    FROM thelook.fact_order_items_enriched f
    JOIN user_first_order u ON f.user_id = u.user_id
    WHERE f.status IN ('Complete', 'Shipped', 'Returned')
      AND f.order_month >= u.first_order_month
    GROUP BY 1, 2
)
SELECT
    g.first_order_month,
    g.month_offset,
    g.cohort_users,
    COALESCE(a.active_users, 0) AS active_users,
    ROUND(100.0 * COALESCE(a.active_users, 0) / g.cohort_users, 2) AS retention_pct,
    COALESCE(a.cohort_gmv_usd, 0.0) AS cohort_gmv_usd,
    COALESCE(a.cohort_cm2_proxy_usd, 0.0) AS cohort_cm2_proxy_usd,
    g.is_maturity_eligible
FROM cohort_grid g
LEFT JOIN activity a
  ON g.first_order_month = a.first_order_month
 AND g.month_offset = a.month_offset;

CREATE OR REPLACE TABLE thelook.mart_return_pareto AS
SELECT
    dc_name,
    category,
    COUNT(*) FILTER (WHERE status IN ('Complete', 'Returned')) AS settled_items,
    COUNT(*) FILTER (WHERE status = 'Returned') AS returned_items,
    COALESCE(
        ROUND(
            100.0 * COUNT(*) FILTER (WHERE status = 'Returned')
            / NULLIF(COUNT(*) FILTER (WHERE status IN ('Complete', 'Returned')), 0),
            2
        ),
        0.0
    ) AS return_rate_pct,
    COALESCE(SUM(gmv_usd) FILTER (WHERE status = 'Returned'), 0.0) AS returned_gmv_usd,
    COALESCE(SUM(ship_ret_modeled_usd + 0.65 * unit_cost_usd) FILTER (WHERE status = 'Returned'), 0.0) AS direct_return_writeoff_usd,
    COALESCE(SUM(cm2_settled_usd), 0.0) AS net_settled_cm2_usd
FROM thelook.fact_order_items_enriched
GROUP BY 1, 2;
