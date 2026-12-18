"""Tests for Phase 3 Power BI Star Schema exports, contiguous dim_date, and DAX reference KPIs."""

import csv
from datetime import date, timedelta
import json
import re

from marginlens.config import PROJECT_ROOT
from marginlens.db import get_connection


def test_powerbi_csv_exports_exist_and_nonempty():
    pbi_dir = PROJECT_ROOT / "powerbi" / "data"
    expected = [
        "thelook_dim_date.csv",
        "thelook_dim_distribution_centers.csv",
        "thelook_mart_unit_economics.csv",
        "thelook_mart_return_pareto.csv",
        "thelook_mart_cohorts_90d.csv",
        "thelook_split_dc_summary.csv",
        "thelook_shipping_threshold_sim.csv",
        "thelook_waterfall_steps.csv",
        "rees46_funnel_category.csv",
        "rees46_funnel_hourly.csv",
        "olist_mart_unit_logistics.csv",
        "olist_mart_orders_sla.csv",
    ]
    for name in expected:
        p = pbi_dir / name
        assert p.exists(), f"Missing Power BI CSV: {p}"
        assert p.stat().st_size > 0


def test_dim_date_is_strictly_contiguous_for_dax_time_intelligence():
    dim_date = PROJECT_ROOT / "powerbi" / "data" / "thelook_dim_date.csv"
    with open(dim_date, "r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    dates = [date.fromisoformat(r["date_key"]) for r in rows]
    assert len(dates) > 365
    for idx in range(1, len(dates)):
        assert dates[idx] - dates[idx - 1] == timedelta(days=1), (
            f"Gap in dim_date between {dates[idx - 1]} and {dates[idx]}"
        )


def test_waterfall_and_threshold_sim_math_integrity():
    ref = json.loads((PROJECT_ROOT / "powerbi" / "reference_kpis.json").read_text(encoding="utf-8"))
    tl = ref["thelook"]
    bridge = (
        tl["settled_gmv_usd"]
        - tl["return_rev_loss_usd"]
        - tl["settled_cogs_usd"]
        - tl["outbound_shipping_usd"]
        - tl["reverse_shipping_usd"]
        - tl["settled_fulfill_pg_usd"]
    )
    assert abs(bridge - tl["settled_cm2_usd"]) <= 0.05

    # Verify shipping threshold simulator includes abandonment drag and shows non-negative recovery
    sim_csv = PROJECT_ROOT / "powerbi" / "data" / "thelook_shipping_threshold_sim.csv"
    with open(sim_csv, "r", encoding="utf-8") as fh:
        sim_rows = list(csv.DictReader(fh))
    assert len(sim_rows) == 7
    assert float(sim_rows[0]["free_ship_threshold_usd"]) == 0.0
    assert float(sim_rows[-1]["net_abandonment_cm2_impact_usd"]) > 0.0
    # Verify curve peaks before $110 (not monotonically infinite!)
    nets = [float(r["net_cm2_with_recovery_usd"]) for r in sim_rows]
    assert max(nets) > nets[0] and max(nets) > nets[-1]

    # Verify Split-DC multi-item comparison eliminates single-item confounding
    split_csv = PROJECT_ROOT / "powerbi" / "data" / "thelook_split_dc_summary.csv"
    with open(split_csv, "r", encoding="utf-8") as fh:
        s_rows = [r for r in csv.DictReader(fh) if r["is_multi_item_order"].lower() == "true"]
    by_dc = {int(r["split_dc_count"]): float(r["avg_outbound_ship_per_item_usd"]) for r in s_rows}
    assert by_dc[2] > by_dc[1] and by_dc[3] > by_dc[1] and by_dc[4] > by_dc[1]

    # Verify REES46 funnel rates are strictly in [0, 100]
    r46 = ref["rees46"]
    assert 0.0 < r46["view_to_cart_pct"] < 100.0
    assert 0.0 < r46["cart_to_purchase_pct"] <= 100.0
    assert r46["purchase_after_cart_sessions"] <= r46["cart_after_view_sessions"] <= r46["view_sessions"]

    # Verify zero NULL/empty numeric cells in Return Pareto CSV (prevents NULLS FIRST sort distortion in Power BI)
    pareto_csv = PROJECT_ROOT / "powerbi" / "data" / "thelook_mart_return_pareto.csv"
    with open(pareto_csv, "r", encoding="utf-8") as fh:
        p_rows = list(csv.DictReader(fh))
    assert all(r["direct_return_writeoff_usd"] != "" and r["net_settled_cm2_usd"] != "" for r in p_rows)


def test_dax_and_verification_docs_exist():
    dax_path = PROJECT_ROOT / "powerbi" / "dax_measures.dax"
    assert dax_path.exists()
    assert (PROJECT_ROOT / "powerbi" / "POWERBI_BUILD_GUIDE.md").exists()
    assert (PROJECT_ROOT / "docs" / "powerbi_verification_report.md").exists()

    # Validate EVERY table[column] reference in DAX exists in exported Power BI CSVs
    pbi_dir = PROJECT_ROOT / "powerbi" / "data"
    csv_schemas = {}
    for p in pbi_dir.glob("*.csv"):
        with open(p, "r", encoding="utf-8") as fh:
            csv_schemas[p.stem] = set(next(csv.reader(fh)))

    dax_no_comments = re.sub(r"//.*", "", dax_path.read_text(encoding="utf-8"))
    for tbl, col in re.findall(r"([a-zA-Z0-9_]+)\[([a-zA-Z0-9_ ]+)\]", dax_no_comments):
        if tbl.startswith("WhatIf_"):
            continue
        assert tbl in csv_schemas, f"DAX references unknown table '{tbl}'"
        assert col in csv_schemas[tbl], f"DAX references missing column '{tbl}[{col}]'"


def test_cohort_grid_has_zero_missing_cells_and_partial_month_flagged():
    con = get_connection(read_only=True)
    try:
        expected_cells, actual_cells = con.execute(
            """
            WITH snap AS (SELECT DATE_TRUNC('month', MAX(created_at AT TIME ZONE 'UTC'))::DATE AS max_m FROM thelook.orders),
                 cohorts AS (SELECT DISTINCT first_order_month FROM thelook.mart_cohorts_90d),
                 offsets AS (SELECT UNNEST(RANGE(0, 13)) AS m_off)
            SELECT
                (SELECT COUNT(*) FROM cohorts CROSS JOIN offsets CROSS JOIN snap WHERE DATE_DIFF('month', first_order_month, max_m) >= m_off),
                (SELECT COUNT(*) FROM thelook.mart_cohorts_90d);
            """
        ).fetchone()
        assert expected_cells == actual_cells

        partial_months = con.execute(
            "SELECT DISTINCT order_month FROM thelook.mart_unit_economics WHERE NOT is_full_month;"
        ).fetchall()
        assert len(partial_months) == 1
    finally:
        con.close()
