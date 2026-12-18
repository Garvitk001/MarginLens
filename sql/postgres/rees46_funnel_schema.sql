-- PostgreSQL 16/18 Production DDL, Composite Indexes & Materialized Views (REES46 Isolated Schema)

CREATE SCHEMA IF NOT EXISTS rees46;

CREATE TABLE IF NOT EXISTS rees46.fact_sessions (
    session_key VARCHAR(128) PRIMARY KEY,
    raw_user_session VARCHAR(96) NOT NULL,
    session_start_utc TIMESTAMPTZ NOT NULL,
    session_end_utc TIMESTAMPTZ NOT NULL,
    session_hour_utc TIMESTAMPTZ NOT NULL,
    total_events INTEGER NOT NULL,
    is_bot_session BOOLEAN NOT NULL,
    is_edge_truncated BOOLEAN NOT NULL,
    has_view BOOLEAN NOT NULL,
    has_cart_after_view BOOLEAN NOT NULL,
    has_purchase_after_cart BOOLEAN NOT NULL,
    has_express_purchase BOOLEAN NOT NULL,
    has_cart_after_purchase_edge BOOLEAN NOT NULL,
    primary_category_l1 VARCHAR(120),
    purchase_gmv_usd DOUBLE PRECISION
);

CREATE INDEX IF NOT EXISTS idx_rees46_sess_bot_trunc_cat
    ON rees46.fact_sessions (is_bot_session, is_edge_truncated, primary_category_l1)
    INCLUDE (has_view, has_cart_after_view, has_purchase_after_cart, has_express_purchase, has_cart_after_purchase_edge, purchase_gmv_usd);

CREATE MATERIALIZED VIEW IF NOT EXISTS rees46.mv_funnel_category AS
SELECT
    primary_category_l1,
    COUNT(*) AS sessions,
    COUNT(*) FILTER (WHERE has_view) AS view_sessions,
    COUNT(*) FILTER (WHERE has_cart_after_view) AS cart_after_view_sessions,
    COUNT(*) FILTER (WHERE has_purchase_after_cart) AS purchase_after_cart_sessions,
    COUNT(*) FILTER (WHERE has_express_purchase) AS express_purchase_sessions,
    COUNT(*) FILTER (WHERE has_cart_after_purchase_edge) AS edge_direct_purchase_sessions,
    COALESCE(SUM(purchase_gmv_usd), 0.0) AS gmv_usd
FROM rees46.fact_sessions
WHERE NOT is_bot_session AND NOT is_edge_truncated
GROUP BY 1;

ANALYZE rees46.fact_sessions;
