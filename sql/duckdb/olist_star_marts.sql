-- Olist Brazilian E-Commerce Isolated Star Schema & Logistics Marts (100% Real)
-- Zero cross-schema references; enforces geo deduplication, Brazil bounds, and payment pre-aggregation.

CREATE OR REPLACE TABLE olist.dim_geo_zip AS
SELECT
    geolocation_zip_code_prefix AS zip_prefix,
    MEDIAN(geolocation_lat) AS lat,
    MEDIAN(geolocation_lng) AS lng,
    ANY_VALUE(geolocation_city) AS city,
    ANY_VALUE(geolocation_state) AS state,
    COUNT(*) AS raw_pin_count
FROM olist.geolocation
WHERE geolocation_lat BETWEEN -35.0 AND 7.0
  AND geolocation_lng BETWEEN -75.0 AND -33.0
GROUP BY 1;

CREATE OR REPLACE TABLE olist.dim_order_payments AS
SELECT
    order_id,
    SUM(payment_value) AS total_payment_value,
    MAX(payment_installments) AS max_installments,
    COUNT(*) AS payment_row_count,
    ARG_MAX(payment_type, payment_value) AS primary_payment_type
FROM olist.order_payments
GROUP BY 1;

CREATE OR REPLACE TABLE olist.dim_order_reviews AS
SELECT
    order_id,
    AVG(review_score) AS avg_review_score,
    MIN(review_score) AS min_review_score,
    COUNT(DISTINCT review_id) AS unique_review_count
FROM olist.order_reviews
GROUP BY 1;

CREATE OR REPLACE TABLE olist.dim_products AS
SELECT
    p.product_id,
    COALESCE(t.product_category_name_english, p.product_category_name, 'uncategorized') AS category_english,
    COALESCE(p.product_category_name, 'uncategorized') AS category_portuguese,
    COALESCE(p.product_weight_g, 0) AS product_weight_g,
    (COALESCE(p.product_length_cm, 0) * COALESCE(p.product_height_cm, 0) * COALESCE(p.product_width_cm, 0)) / 1000.0 AS volume_liters
FROM olist.products p
LEFT JOIN olist.category_translation t
  ON p.product_category_name = t.product_category_name;

CREATE OR REPLACE TABLE olist.fact_orders AS
WITH item_agg AS (
    SELECT
        order_id,
        COUNT(*) AS item_count,
        COUNT(DISTINCT seller_id) AS split_seller_count,
        SUM(price) AS order_items_price,
        SUM(freight_value) AS order_freight_value
    FROM olist.order_items
    GROUP BY 1
)
SELECT
    o.order_id,
    o.customer_id,
    c.customer_unique_id,
    c.customer_zip_code_prefix,
    c.customer_state,
    o.order_status,
    CASE
        WHEN o.order_status IN ('delivered', 'canceled', 'unavailable') THEN TRUE
        ELSE FALSE
    END AS is_settled,
    CASE
        WHEN o.order_status IN ('invoiced', 'shipped', 'processing', 'created', 'approved') THEN TRUE
        ELSE FALSE
    END AS is_in_flight,
    o.order_purchase_timestamp,
    o.order_approved_at,
    o.order_delivered_carrier_date,
    o.order_delivered_customer_date,
    o.order_estimated_delivery_date,
    DATE_DIFF('day', o.order_estimated_delivery_date, o.order_delivered_customer_date) AS sla_delay_days,
    CASE
        WHEN o.order_delivered_customer_date IS NOT NULL
         AND o.order_delivered_customer_date::DATE > o.order_estimated_delivery_date::DATE THEN TRUE
        ELSE FALSE
    END AS is_late_delivery,
    COALESCE(ia.item_count, 0) AS item_count,
    COALESCE(ia.split_seller_count, 0) AS split_seller_count,
    COALESCE(ia.order_items_price, 0.0) AS order_items_price,
    COALESCE(ia.order_freight_value, 0.0) AS order_freight_value,
    COALESCE(pay.total_payment_value, 0.0) AS total_payment_value,
    COALESCE(pay.max_installments, 1) AS max_installments,
    COALESCE(pay.primary_payment_type, 'unknown') AS primary_payment_type,
    rev.avg_review_score,
    rev.min_review_score
FROM olist.orders o
LEFT JOIN olist.customers c ON o.customer_id = c.customer_id
LEFT JOIN item_agg ia ON o.order_id = ia.order_id
LEFT JOIN olist.dim_order_payments pay ON o.order_id = pay.order_id
LEFT JOIN olist.dim_order_reviews rev ON o.order_id = rev.order_id;

CREATE OR REPLACE TABLE olist.fact_order_items AS
WITH base AS (
    SELECT
        oi.order_id,
        oi.order_item_id,
        oi.product_id,
        oi.seller_id,
        fo.customer_id,
        fo.customer_unique_id,
        fo.customer_state,
        s.seller_state,
        fo.order_status,
        fo.is_settled,
        fo.is_in_flight,
        fo.order_purchase_timestamp,
        DATE_TRUNC('month', fo.order_purchase_timestamp)::DATE AS order_month,
        fo.is_late_delivery,
        fo.sla_delay_days,
        fo.split_seller_count,
        fo.avg_review_score,
        fo.primary_payment_type,
        fo.max_installments,
        dp.category_english,
        dp.product_weight_g,
        oi.price AS item_price_brl,
        oi.freight_value AS item_freight_brl,
        cg.lat AS cust_lat,
        cg.lng AS cust_lng,
        sg.lat AS seller_lat,
        sg.lng AS seller_lng
    FROM olist.order_items oi
    JOIN olist.fact_orders fo ON oi.order_id = fo.order_id
    LEFT JOIN olist.dim_products dp ON oi.product_id = dp.product_id
    LEFT JOIN olist.sellers s ON oi.seller_id = s.seller_id
    LEFT JOIN olist.dim_geo_zip cg ON fo.customer_zip_code_prefix = cg.zip_prefix
    LEFT JOIN olist.dim_geo_zip sg ON s.seller_zip_code_prefix = sg.zip_prefix
)
SELECT
    *,
    CASE
        WHEN cust_lat IS NOT NULL AND seller_lat IS NOT NULL THEN
            2.0 * 6371.0 * ASIN(
                LEAST(
                    1.0,
                    SQRT(
                        POWER(SIN(RADIANS(cust_lat - seller_lat) / 2.0), 2)
                        + COS(RADIANS(seller_lat)) * COS(RADIANS(cust_lat))
                        * POWER(SIN(RADIANS(cust_lng - seller_lng) / 2.0), 2)
                    )
                )
            )
        ELSE NULL
    END AS haversine_km,
    CASE
        WHEN item_price_brl > 0 THEN item_freight_brl / item_price_brl
        ELSE NULL
    END AS freight_to_price_ratio
FROM base;

CREATE OR REPLACE TABLE olist.mart_unit_logistics AS
SELECT
    order_month,
    category_english,
    customer_state,
    seller_state,
    is_late_delivery,
    CASE
        WHEN haversine_km IS NULL THEN 'Unknown'
        WHEN haversine_km < 100 THEN '01_Local (<100km)'
        WHEN haversine_km < 500 THEN '02_Regional (100-500km)'
        WHEN haversine_km < 1500 THEN '03_National (500-1500km)'
        ELSE '04_LongHaul (1500km+)'
    END AS distance_band,
    COUNT(*) AS item_count,
    COUNT(DISTINCT order_id) AS order_count,
    COUNT(*) FILTER (WHERE split_seller_count > 1) AS split_seller_items,
    SUM(item_price_brl) AS gmv_brl,
    SUM(item_freight_brl) AS total_freight_brl,
    AVG(freight_to_price_ratio) AS avg_freight_to_price_ratio,
    AVG(avg_review_score) AS avg_review_score,
    COUNT(*) FILTER (WHERE avg_review_score <= 2.0) AS low_review_items
FROM olist.fact_order_items
WHERE order_status = 'delivered'
GROUP BY 1, 2, 3, 4, 5, 6;

CREATE OR REPLACE TABLE olist.mart_orders_sla AS
SELECT
    DATE_TRUNC('month', order_purchase_timestamp)::DATE AS order_month,
    customer_state,
    order_status,
    is_settled,
    is_in_flight,
    is_late_delivery,
    primary_payment_type,
    (split_seller_count > 1) AS is_split_seller_order,
    COUNT(*) AS order_count,
    SUM(item_count) AS total_items,
    SUM(order_items_price) AS items_gmv_brl,
    SUM(order_freight_value) AS freight_brl,
    SUM(total_payment_value) AS payment_brl,
    AVG(avg_review_score) AS avg_review_score
FROM olist.fact_orders
GROUP BY 1, 2, 3, 4, 5, 6, 7, 8;
