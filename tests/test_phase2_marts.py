"""Adversarial Phase 2 Star Schema, reconciliation, and mart-invariant tests."""

import pytest

from marginlens.config import PROJECT_ROOT, load_config
from marginlens.db import get_connection
from marginlens.etl.marts import verify_mart_reconciliation


def test_mart_parquet_files_exist_and_nonempty():
    cfg = load_config()
    marts_dir = PROJECT_ROOT / cfg.marts_root
    expected = [
        "olist_unit_logistics.parquet",
        "olist_orders_sla.parquet",
        "rees46_funnel_summary.parquet",
        "thelook_unit_economics.parquet",
        "thelook_cohorts_90d.parquet",
        "thelook_return_pareto.parquet",
        "uci_customer_yr1_yr2.parquet",
    ]
    for name in expected:
        p = marts_dir / name
        assert p.exists(), f"Missing mart file: {p}"
        assert p.stat().st_size > 0


def test_full_reconciliation_passes():
    summary = verify_mart_reconciliation()
    assert set(summary.keys()) == {"olist", "rees46", "thelook", "uci_retail"}


def test_adversarial_domain_invariants():
    con = get_connection(read_only=True)
    try:
        # 1. Olist geo centroids deduplicated and strictly inside Brazil + calendar-day SLA check
        dupes, out_bounds = con.execute(
            """
            SELECT
                COUNT(*) - COUNT(DISTINCT zip_prefix),
                COUNT(*) FILTER (WHERE lat NOT BETWEEN -35 AND 7 OR lng NOT BETWEEN -75 AND -33)
            FROM olist.dim_geo_zip;
            """
        ).fetchone()
        assert dupes == 0
        assert out_bounds == 0

        same_day_late = con.execute(
            "SELECT COUNT(*) FROM olist.fact_orders WHERE is_late_delivery AND sla_delay_days <= 0;"
        ).fetchone()[0]
        assert same_day_late == 0

        # 2. REES46 funnel rates never exceed 100% and purchasing buckets are MECE
        bad_funnel = con.execute(
            """
            SELECT COUNT(*) FROM rees46.mart_funnel_summary
            WHERE cart_after_view_sessions > view_sessions
               OR purchase_after_cart_sessions > cart_after_view_sessions
               OR (purchase_after_cart_sessions + express_purchase_sessions + edge_direct_purchase_sessions) != total_purchasing_sessions;
            """
        ).fetchone()[0]
        assert bad_funnel == 0

        # 3. TheLook shipping caps prevent international $400 explosions and keep apparel margin calibrated
        max_ship, min_ship, nan_ship, settled_cm2, proxy_cm2 = con.execute(
            """
            SELECT MAX(ship_out_modeled_usd), MIN(ship_out_modeled_usd),
                   COUNT(*) FILTER (WHERE isnan(cm2_settled_usd)),
                   SUM(cm2_settled_usd), SUM(cm2_proxy_usd)
            FROM thelook.fact_order_items_enriched;
            """
        ).fetchone()
        assert max_ship <= 9.51
        assert min_ship >= 0.0
        assert nan_ship == 0
        assert settled_cm2 > 0
        assert proxy_cm2 > settled_cm2

        # 4. Cohort maturity eligibility flag blocks incomplete future months
        bad_cohort = con.execute(
            """
            SELECT COUNT(*) FROM thelook.mart_cohorts_90d
            WHERE is_maturity_eligible AND retention_pct > 100.0;
            """
        ).fetchone()[0]
        assert bad_cohort == 0

        # 5. UCI clean fact table excludes 'A*' bad debt and +-80,995 washout
        bad_uci = con.execute(
            """
            SELECT COUNT(*) FROM uci_retail.fact_transactions
            WHERE invoice_no LIKE 'A%' OR ABS(quantity) >= 50000 OR unit_price <= 0;
            """
        ).fetchone()[0]
        assert bad_uci == 0
    finally:
        con.close()


def test_benchmark_report_generated():
    report = PROJECT_ROOT / "sql" / "benchmarks" / "duckdb_benchmark_report.md"
    assert report.exists()
    text = report.read_text(encoding="utf-8")
    assert "Speedup" in text
    assert "EXPLAIN ANALYZE" in text
