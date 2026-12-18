-- PostgreSQL 16/18 EXPLAIN (ANALYZE, BUFFERS) Benchmarks — REES46 Isolated Schema

EXPLAIN (ANALYZE, BUFFERS)
SELECT
    primary_category_l1,
    COUNT(*) AS sessions,
    COUNT(*) FILTER (WHERE has_view) AS view_sessions,
    COUNT(*) FILTER (WHERE has_cart_after_view) AS cart_after_view_sessions,
    COUNT(*) FILTER (WHERE has_purchase_after_cart) AS purchase_after_cart_sessions,
    COUNT(*) FILTER (WHERE has_express_purchase) AS express_purchase_sessions
FROM rees46.fact_sessions
WHERE NOT is_bot_session AND NOT is_edge_truncated
GROUP BY 1
ORDER BY sessions DESC;

EXPLAIN (ANALYZE, BUFFERS)
SELECT *
FROM rees46.mv_funnel_category
ORDER BY sessions DESC;
