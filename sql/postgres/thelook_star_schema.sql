-- PostgreSQL 16/18 Production DDL, Composite Indexes & Materialized Views (TheLook Isolated Schema)

CREATE SCHEMA IF NOT EXISTS thelook;

CREATE TABLE IF NOT EXISTS thelook.dim_distribution_centers (
    distribution_center_id INTEGER PRIMARY KEY,
    dc_name VARCHAR(120) NOT NULL,
    dc_lat DOUBLE PRECISION NOT NULL,
    dc_lng DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS thelook.dim_products (
    product_id BIGINT PRIMARY KEY,
    product_name TEXT,
    category VARCHAR(120),
    brand VARCHAR(120),
    department VARCHAR(40),
    sku VARCHAR(64),
    cost DOUBLE PRECISION NOT NULL,
    retail_price DOUBLE PRECISION NOT NULL,
    distribution_center_id INTEGER REFERENCES thelook.dim_distribution_centers(distribution_center_id)
);

CREATE TABLE IF NOT EXISTS thelook.dim_users (
    user_id BIGINT PRIMARY KEY,
    age INTEGER,
    gender VARCHAR(16),
    country VARCHAR(80),
    state VARCHAR(80),
    traffic_source VARCHAR(64),
    user_lat DOUBLE PRECISION,
    user_lng DOUBLE PRECISION,
    cohort_month DATE
);

CREATE TABLE IF NOT EXISTS thelook.fact_order_items_enriched (
    order_item_id BIGINT PRIMARY KEY,
    order_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL REFERENCES thelook.dim_users(user_id),
    product_id BIGINT NOT NULL REFERENCES thelook.dim_products(product_id),
    status VARCHAR(32) NOT NULL,
    status_group VARCHAR(32) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    order_month DATE NOT NULL,
    category VARCHAR(120),
    dc_name VARCHAR(120),
    traffic_source VARCHAR(64),
    logistics_zone VARCHAR(48),
    split_dc_count INTEGER,
    gmv_usd DOUBLE PRECISION,
    net_revenue_settled_usd DOUBLE PRECISION,
    effective_cogs_settled_usd DOUBLE PRECISION,
    ship_out_modeled_usd DOUBLE PRECISION,
    ship_ret_modeled_usd DOUBLE PRECISION,
    cm1_settled_usd DOUBLE PRECISION,
    cm2_settled_usd DOUBLE PRECISION,
    cm2_proxy_usd DOUBLE PRECISION
);

CREATE INDEX IF NOT EXISTS idx_thelook_fact_status_month_cat
    ON thelook.fact_order_items_enriched (status, order_month, category)
    INCLUDE (dc_name, gmv_usd, cm2_settled_usd);

CREATE INDEX IF NOT EXISTS idx_thelook_fact_user_month
    ON thelook.fact_order_items_enriched (user_id, order_month)
    WHERE status IN ('Complete', 'Shipped', 'Returned');

CREATE MATERIALIZED VIEW IF NOT EXISTS thelook.mv_dc_category_margin_pareto AS
SELECT
    dc_name,
    category,
    COUNT(*) FILTER (WHERE status IN ('Complete', 'Returned')) AS settled_items,
    COUNT(*) FILTER (WHERE status = 'Returned') AS returned_items,
    SUM(gmv_usd) FILTER (WHERE status IN ('Complete', 'Returned')) AS settled_gmv_usd,
    SUM(cm2_settled_usd) AS net_settled_cm2_usd
FROM thelook.fact_order_items_enriched
GROUP BY 1, 2;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_dc_cat_pareto
    ON thelook.mv_dc_category_margin_pareto (dc_name, category);

ANALYZE thelook.fact_order_items_enriched;
