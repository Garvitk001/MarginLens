-- PostgreSQL 16/18 EXPLAIN (ANALYZE, BUFFERS) Benchmarks — TheLook Isolated Schema

EXPLAIN (ANALYZE, BUFFERS)
SELECT
    dc_name,
    category,
    COUNT(*) FILTER (WHERE status IN ('Complete', 'Returned')) AS settled_items,
    COUNT(*) FILTER (WHERE status = 'Returned') AS returned_items,
    SUM(gmv_usd) FILTER (WHERE status IN ('Complete', 'Returned')) AS settled_gmv_usd,
    SUM(cm2_settled_usd) AS net_settled_cm2_usd
FROM thelook.fact_order_items_enriched
GROUP BY 1, 2
ORDER BY net_settled_cm2_usd ASC;

EXPLAIN (ANALYZE, BUFFERS)
SELECT *
FROM thelook.mv_dc_category_margin_pareto
ORDER BY net_settled_cm2_usd ASC;
