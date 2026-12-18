"""Phase 2 Star Schema builder, mart exporter, reconciliation validator, and latency benchmarker."""

from dataclasses import dataclass
from pathlib import Path
import time
from typing import Dict, List, Tuple
import duckdb

from marginlens.config import MarginLensConfig, PROJECT_ROOT, load_config
from marginlens.db import assert_no_cross_schema_sql, get_connection


MART_SCRIPTS: List[Tuple[str, str]] = [
    ("olist", "sql/duckdb/olist_star_marts.sql"),
    ("rees46", "sql/duckdb/rees46_funnel_marts.sql"),
    ("thelook", "sql/duckdb/thelook_warehouse_marts.sql"),
    ("uci_retail", "sql/duckdb/uci_retail_marts.sql"),
]

MART_EXPORTS: List[Tuple[str, str, str]] = [
    ("olist", "olist.mart_unit_logistics", "olist_unit_logistics.parquet"),
    ("olist", "olist.mart_orders_sla", "olist_orders_sla.parquet"),
    ("rees46", "rees46.mart_funnel_summary", "rees46_funnel_summary.parquet"),
    ("thelook", "thelook.mart_unit_economics", "thelook_unit_economics.parquet"),
    ("thelook", "thelook.mart_cohorts_90d", "thelook_cohorts_90d.parquet"),
    ("thelook", "thelook.mart_return_pareto", "thelook_return_pareto.parquet"),
    ("uci_retail", "uci_retail.mart_customer_yr1_yr2", "uci_customer_yr1_yr2.parquet"),
]


@dataclass(frozen=True)
class BenchmarkResult:
    name: str
    schema: str
    raw_ms: float
    mart_ms: float
    speedup_x: float
    explain_snippet: str


def build_all_marts(
    cfg: MarginLensConfig | None = None,
    root: Path = PROJECT_ROOT,
) -> Dict[str, float]:
    """Execute schema-isolated SQL mart scripts and export ZSTD Parquet BI marts."""
    active_cfg = cfg or load_config()
    con = get_connection(active_cfg, root=root)
    timings_sec: Dict[str, float] = {}
    marts_dir = root / active_cfg.marts_root
    marts_dir.mkdir(parents=True, exist_ok=True)

    try:
        for schema_name, rel_sql_path in MART_SCRIPTS:
            sql_path = root / rel_sql_path
            sql_text = sql_path.read_text(encoding="utf-8")
            assert_no_cross_schema_sql(sql_text, allowed_schema=schema_name)

            t0 = time.perf_counter()
            con.execute(sql_text)
            timings_sec[schema_name] = round(time.perf_counter() - t0, 3)

        for schema_name, table_ref, filename in MART_EXPORTS:
            dest = (marts_dir / filename).resolve().as_posix()
            export_sql = f"COPY (SELECT * FROM {table_ref}) TO '{dest}' (FORMAT PARQUET, COMPRESSION ZSTD);"
            assert_no_cross_schema_sql(export_sql, allowed_schema=schema_name)
            con.execute(export_sql)
    finally:
        con.close()

    return timings_sec


def verify_mart_reconciliation(
    cfg: MarginLensConfig | None = None,
    root: Path = PROJECT_ROOT,
) -> Dict[str, str]:
    """Verify 100% row-count, GMV conservation, and funnel monotonicity invariants across all marts."""
    active_cfg = cfg or load_config()
    con = get_connection(active_cfg, root=root, read_only=True)
    summary: Dict[str, str] = {}

    try:
        # 1. Olist conservation (no 52x geo fan-out or 2,961 multi-payment GMV inflation!)
        o_cnt, fo_cnt = con.execute(
            "SELECT (SELECT COUNT(*) FROM olist.orders), (SELECT COUNT(*) FROM olist.fact_orders);"
        ).fetchone()
        assert o_cnt == fo_cnt, f"Olist order count mismatch: {o_cnt} vs {fo_cnt}"

        oi_cnt, foi_cnt, oi_sum, foi_sum = con.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM olist.order_items),
                (SELECT COUNT(*) FROM olist.fact_order_items),
                (SELECT SUM(price) FROM olist.order_items),
                (SELECT SUM(item_price_brl) FROM olist.fact_order_items);
            """
        ).fetchone()
        assert oi_cnt == foi_cnt, f"Olist item count mismatch: {oi_cnt} vs {foi_cnt}"
        assert abs(oi_sum - foi_sum) < 1e-4, f"Olist GMV mismatch: {oi_sum} vs {foi_sum}"
        nan_haversine = con.execute(
            "SELECT COUNT(*) FROM olist.fact_order_items WHERE isnan(haversine_km);"
        ).fetchone()[0]
        assert nan_haversine == 0, f"Olist NaN haversine rows: {nan_haversine}"

        sla_orders = con.execute("SELECT SUM(order_count) FROM olist.mart_orders_sla;").fetchone()[0]
        assert sla_orders == o_cnt, f"Olist SLA order mart count mismatch: {sla_orders} vs {o_cnt}"
        summary["olist"] = f"{fo_cnt:,} orders, {foi_cnt:,} items, BRL {foi_sum:,.2f} reconciled"

        # 2. REES46 conservation & monotone sequential funnel
        raw_ev, clean_ev, q_ev = con.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM rees46.events),
                (SELECT COUNT(*) FROM rees46.clean_events),
                (SELECT COUNT(*) FROM rees46.quarantine_events);
            """
        ).fetchone()
        assert raw_ev == clean_ev + q_ev, f"REES46 row conservation failed: {raw_ev} != {clean_ev}+{q_ev}"

        clean_gmv, sess_gmv = con.execute(
            """
            SELECT
                (SELECT SUM(price) FROM rees46.clean_events WHERE event_type = 'purchase'),
                (SELECT SUM(purchase_gmv_usd) FROM rees46.fact_sessions);
            """
        ).fetchone()
        assert abs(clean_gmv - sess_gmv) < 1e-2, f"REES46 GMV mismatch: {clean_gmv} vs {sess_gmv}"

        v_s, c_s, p_s, exp_s, edge_s, tot_p = con.execute(
            """
            SELECT
                SUM(view_sessions),
                SUM(cart_after_view_sessions),
                SUM(purchase_after_cart_sessions),
                SUM(express_purchase_sessions),
                SUM(edge_direct_purchase_sessions),
                SUM(total_purchasing_sessions)
            FROM rees46.mart_funnel_summary
            WHERE NOT is_bot_session AND NOT is_edge_truncated;
            """
        ).fetchone()
        assert v_s >= c_s >= p_s >= 0, f"REES46 sequential funnel violated: view={v_s}, cart={c_s}, purch={p_s}"
        assert p_s + exp_s + edge_s == tot_p, f"REES46 MECE purchase mismatch: {p_s}+{exp_s}+{edge_s} != {tot_p}"
        summary["rees46"] = (
            f"{clean_ev:,} clean events, view={v_s:,} -> cart={c_s:,} -> purch={p_s:,} "
            f"(+ express={exp_s:,} + edge={edge_s:,} == {tot_p:,}), ${sess_gmv:,.2f} reconciled"
        )

        # 3. TheLook conservation & mart CM2 parity
        tl_raw_cnt, tl_fact_cnt, tl_raw_gmv, tl_fact_gmv = con.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM thelook.order_items),
                (SELECT COUNT(*) FROM thelook.fact_order_items_enriched),
                (SELECT SUM(sale_price) FROM thelook.order_items),
                (SELECT SUM(gmv_usd) FROM thelook.fact_order_items_enriched);
            """
        ).fetchone()
        assert tl_raw_cnt == tl_fact_cnt, f"TheLook item count mismatch: {tl_raw_cnt} vs {tl_fact_cnt}"
        assert abs(tl_raw_gmv - tl_fact_gmv) < 1e-4, f"TheLook GMV mismatch: {tl_raw_gmv} vs {tl_fact_gmv}"

        fact_cm2, mart_cm2 = con.execute(
            """
            SELECT
                (SELECT SUM(cm2_settled_usd) FROM thelook.fact_order_items_enriched),
                (SELECT SUM(settled_cm2_usd) FROM thelook.mart_unit_economics);
            """
        ).fetchone()
        assert abs(fact_cm2 - mart_cm2) < 1e-2, f"TheLook mart CM2 mismatch: {fact_cm2} vs {mart_cm2}"
        summary["thelook"] = (
            f"{tl_fact_cnt:,} items, raw GMV ${tl_fact_gmv:,.2f}, settled CM2 ${mart_cm2:,.2f} reconciled"
        )

        # 4. UCI Retail conservation
        uci_raw, uci_kept, uci_q = con.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM uci_retail.transactions),
                (SELECT SUM(pos_duplicate_count) FROM uci_retail.fact_transactions),
                (SELECT COUNT(*) FROM uci_retail.quarantine_transactions);
            """
        ).fetchone()
        assert uci_raw == uci_kept + uci_q, f"UCI conservation failed: {uci_raw} != {uci_kept}+{uci_q}"
        yr_corr = con.execute(
            "SELECT CORR(yr1_net_gbp, yr2_net_gbp) FROM uci_retail.mart_customer_yr1_yr2;"
        ).fetchone()[0]
        summary["uci_retail"] = f"{uci_kept:,} clean lines + {uci_q:,} quarantined, Yr1->Yr2 r={yr_corr:.4f}"
    finally:
        con.close()

    return summary


def run_duckdb_benchmarks(
    cfg: MarginLensConfig | None = None,
    root: Path = PROJECT_ROOT,
) -> List[BenchmarkResult]:
    """Benchmark raw heavy scans vs pre-aggregated Star Schema marts in DuckDB."""
    active_cfg = cfg or load_config()
    con = get_connection(active_cfg, root=root, read_only=True)
    marts_dir = root / active_cfg.marts_root

    cases = [
        (
            "Olist Deduplicated Geo + Logistics",
            "olist",
            """
            WITH geo AS (
                SELECT geolocation_zip_code_prefix AS z, MEDIAN(geolocation_lat) AS lat, MEDIAN(geolocation_lng) AS lng
                FROM olist.geolocation
                WHERE geolocation_lat BETWEEN -35 AND 7 AND geolocation_lng BETWEEN -75 AND -33
                GROUP BY 1
            )
            SELECT c.customer_state, COUNT(*), SUM(oi.price), SUM(oi.freight_value)
            FROM olist.order_items oi
            JOIN olist.orders o ON oi.order_id = o.order_id
            JOIN olist.customers c ON o.customer_id = c.customer_id
            LEFT JOIN geo g ON c.customer_zip_code_prefix = g.z
            WHERE o.order_status = 'delivered'
            GROUP BY 1;
            """,
            f"""
            SELECT customer_state, SUM(item_count), SUM(gmv_brl), SUM(total_freight_brl)
            FROM read_parquet('{(marts_dir / "olist_unit_logistics.parquet").resolve().as_posix()}')
            GROUP BY 1;
            """,
        ),
        (
            "REES46 3M-Event Funnel Scan vs Mart",
            "rees46",
            """
            WITH s AS (
                SELECT user_session,
                       COUNT(*) AS n,
                       COUNT(*) FILTER (WHERE event_type='view') AS v,
                       COUNT(*) FILTER (WHERE event_type='cart') AS c,
                       COUNT(*) FILTER (WHERE event_type='purchase') AS p
                FROM rees46.events
                WHERE price > 0
                GROUP BY 1
            )
            SELECT COUNT(*) FILTER (WHERE v>0), COUNT(*) FILTER (WHERE v>0 AND c>0), COUNT(*) FILTER (WHERE p>0)
            FROM s WHERE n <= 100;
            """,
            f"""
            SELECT SUM(view_sessions), SUM(cart_after_view_sessions), SUM(total_purchasing_sessions)
            FROM read_parquet('{(marts_dir / "rees46_funnel_summary.parquet").resolve().as_posix()}')
            WHERE NOT is_bot_session AND NOT is_edge_truncated;
            """,
        ),
        (
            "TheLook DC x Category Margin Pareto",
            "thelook",
            """
            SELECT p.distribution_center_id, p.category,
                   COUNT(*) FILTER (WHERE oi.status IN ('Complete','Returned')) AS settled,
                   SUM(CASE WHEN oi.status='Complete' THEN oi.sale_price - p.cost ELSE -0.65*p.cost END) AS cm1
            FROM thelook.order_items oi
            JOIN thelook.products p ON oi.product_id = p.id
            JOIN thelook.users u ON oi.user_id = u.id
            GROUP BY 1, 2;
            """,
            f"""
            SELECT dc_name, category, settled_items, net_settled_cm2_usd
            FROM read_parquet('{(marts_dir / "thelook_return_pareto.parquet").resolve().as_posix()}');
            """,
        ),
    ]

    results: List[BenchmarkResult] = []
    try:
        for name, schema_name, raw_sql, mart_sql in cases:
            assert_no_cross_schema_sql(raw_sql, allowed_schema=schema_name)
            assert_no_cross_schema_sql(mart_sql, allowed_schema=schema_name)

            # Warm-up once, then measure median of 3 runs
            con.execute(raw_sql).fetchall()
            raw_times = []
            for _ in range(3):
                t0 = time.perf_counter()
                con.execute(raw_sql).fetchall()
                raw_times.append((time.perf_counter() - t0) * 1000.0)

            con.execute(mart_sql).fetchall()
            mart_times = []
            for _ in range(3):
                t0 = time.perf_counter()
                con.execute(mart_sql).fetchall()
                mart_times.append((time.perf_counter() - t0) * 1000.0)

            raw_ms = sorted(raw_times)[1]
            mart_ms = sorted(mart_times)[1]
            plan_rows = con.execute(f"EXPLAIN ANALYZE {mart_sql}").fetchall()
            snippet = "\n".join(str(r[1]) for r in plan_rows)[:800]

            results.append(
                BenchmarkResult(
                    name=name,
                    schema=schema_name,
                    raw_ms=round(raw_ms, 2),
                    mart_ms=round(mart_ms, 2),
                    speedup_x=round(raw_ms / max(mart_ms, 0.01), 1),
                    explain_snippet=snippet,
                )
            )
    finally:
        con.close()

    _write_benchmark_report(root / "sql" / "benchmarks" / "duckdb_benchmark_report.md", results)
    return results


def _write_benchmark_report(path: Path, results: List[BenchmarkResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# MarginLens — Phase 2 SQL Query Optimization Benchmark (DuckDB)",
        "",
        "| Benchmark Query | Domain Schema | Raw Scan Median (ms) | Pre-Aggregated Mart Median (ms) | Speedup |",
        "| :--- | :--- | ---: | ---: | ---: |",
    ]
    for r in results:
        lines.append(
            f"| {r.name} | `{r.schema}` | {r.raw_ms:.2f} | {r.mart_ms:.2f} | **{r.speedup_x:.1f}x** |"
        )
    lines.extend(["", "## Sample `EXPLAIN ANALYZE` Plans (Mart Layer)", ""])
    for r in results:
        lines.extend([f"### {r.name}", "```text", r.explain_snippet, "```", ""])
    path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    timings = build_all_marts()
    print("Mart build timings (s):", timings)
    reconciliation = verify_mart_reconciliation()
    for k, v in reconciliation.items():
        print(f"[RECONCILED] {k}: {v}")
    benches = run_duckdb_benchmarks()
    for b in benches:
        print(f"[BENCH] {b.name}: {b.raw_ms:.2f}ms -> {b.mart_ms:.2f}ms ({b.speedup_x:.1f}x)")
