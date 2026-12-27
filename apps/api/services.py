"""Shared data and analytics service layer for MarginLens FastAPI & static snapshot builder."""

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from marginlens.config import MarginLensConfig, PROJECT_ROOT, load_config
from marginlens.db import assert_no_cross_schema_sql, get_connection
from marginlens.experimentation.ab_engine import GuardrailSpec, evaluate_experiment
from marginlens.experimentation.benchmarks import _load_hillstrom_df, _load_uci_repeat_df
from marginlens.root_cause.ai_brief import ExecutiveBrief, generate_verified_brief
from marginlens.root_cause.mix_shift import MixShiftReport, analyze_warehouse_mix_shift


_SIM_DF_CACHE: Dict[str, Any] = {}


def _safe_float(val: Any, default: float = 0.0) -> float:
    return float(val) if val is not None else default


def _safe_int(val: Any, default: int = 0) -> int:
    return int(val) if val is not None else default


def get_overview_payload(
    mode: Literal["settled", "proxy", "stress"] = "settled",
    dc_name: Optional[str] = None,
    category: Optional[str] = None,
    discount_pct: float = 0.0,
    shipping_relief_per_item_usd: float = 0.0,
    cfg: Optional[MarginLensConfig] = None,
    root: Path = PROJECT_ROOT,
) -> Dict[str, Any]:
    """Return Unit Economics waterfall, filters, bleeders, split-DC table, and shipping threshold curve."""
    active_cfg = cfg or load_config()
    con = get_connection(active_cfg, root=root, read_only=True)
    pbi_dir = root / "powerbi" / "data"

    try:
        where_clauses: List[str] = []
        params: List[Any] = []
        if dc_name and dc_name != "ALL":
            where_clauses.append("dc_name = ?")
            params.append(dc_name)
        if category and category != "ALL":
            where_clauses.append("category = ?")
            params.append(category)
        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        agg_sql = f"""
            SELECT
                COALESCE(SUM(total_items), 0) AS total_items,
                COALESCE(SUM(settled_items), 0) AS settled_items,
                COALESCE(SUM(returned_items), 0) AS returned_items,
                COALESCE(SUM(proxy_delivered_items), 0) AS proxy_delivered_items,
                COALESCE(SUM(cancelled_items), 0) AS cancelled_items,
                COALESCE(SUM(in_flight_items), 0) AS in_flight_items,
                COALESCE(SUM(split_shipment_items), 0) AS split_shipment_items,
                COALESCE(SUM(settled_gmv_usd), 0.0) AS settled_gmv_usd,
                COALESCE(SUM(settled_net_rev_usd), 0.0) AS settled_net_rev_usd,
                COALESCE(SUM(settled_cogs_usd), 0.0) AS settled_cogs_usd,
                COALESCE(SUM(settled_ship_out_usd), 0.0) AS settled_ship_out_usd,
                COALESCE(SUM(settled_ship_ret_usd), 0.0) AS settled_ship_ret_usd,
                COALESCE(SUM(settled_shipping_usd), 0.0) AS settled_shipping_usd,
                COALESCE(SUM(settled_fulfill_pg_usd), 0.0) AS settled_fulfill_pg_usd,
                COALESCE(SUM(settled_cm1_usd), 0.0) AS settled_cm1_usd,
                COALESCE(SUM(settled_cm2_usd), 0.0) AS settled_cm2_usd,
                COALESCE(SUM(proxy_gmv_usd), 0.0) AS proxy_gmv_usd,
                COALESCE(SUM(proxy_cm2_usd), 0.0) AS proxy_cm2_usd,
                COALESCE(SUM(proxy_cm2_stress_usd), 0.0) AS proxy_cm2_stress_usd
            FROM thelook.mart_unit_economics
            {where_sql};
        """
        assert_no_cross_schema_sql(agg_sql, allowed_schema="thelook")
        row = con.execute(agg_sql, params).fetchone()

        (
            total_items,
            settled_items,
            returned_items,
            proxy_items,
            cancelled_items,
            in_flight_items,
            split_items,
            s_gmv,
            s_net_rev,
            s_cogs,
            s_ship_out,
            s_ship_ret,
            s_ship,
            s_fees,
            s_cm1,
            s_cm2,
            p_gmv,
            p_cm2,
            p_stress,
        ) = [float(x or 0.0) for x in row]

        ret_rev_loss = round(s_gmv - s_net_rev, 2)
        if mode == "settled":
            active_gmv = s_gmv
            active_cm2 = s_cm2
            active_items = int(settled_items)
        elif mode == "proxy":
            active_gmv = p_gmv
            active_cm2 = p_cm2
            active_items = int(proxy_items)
        else:
            active_gmv = p_gmv
            active_cm2 = p_stress
            active_items = int(proxy_items)

        active_cm2_pct = round((active_cm2 / active_gmv * 100.0) if active_gmv > 0 else 0.0, 2)
        active_return_rate_pct = round((returned_items / active_items * 100.0) if active_items > 0 else 0.0, 2)
        settled_cm2_pct = round((s_cm2 / s_gmv * 100.0) if s_gmv > 0 else 0.0, 2)
        proxy_cm2_pct = round((p_cm2 / p_gmv * 100.0) if p_gmv > 0 else 0.0, 2)
        proxy_stress_pct = round((p_stress / p_gmv * 100.0) if p_gmv > 0 else 0.0, 2)

        # What-If Simulation on Settled Basket (reconciles exactly to Power BI DAX CappedShipRelief measure)
        disc_clamped = max(0.0, min(25.0, float(discount_pct)))
        relief_clamped = max(0.0, min(20.0, float(shipping_relief_per_item_usd)))
        raw_ship_relief = relief_clamped * settled_items
        capped_ship_relief = min(s_ship, raw_ship_relief)
        shipping_cap_hit = bool(s_ship > 0 and raw_ship_relief > s_ship + 1e-6)
        whatif_cm2 = round(
            (s_net_rev * (1.0 - disc_clamped / 100.0))
            - s_cogs
            - s_ship
            - s_fees
            + capped_ship_relief,
            2,
        )
        whatif_cm2_pct = round((whatif_cm2 / s_gmv * 100.0) if s_gmv > 0 else 0.0, 2)

        waterfall = [
            {"step": "Settled GMV", "value_usd": round(s_gmv, 2), "type": "total", "provenance": "100% Real Schema"},
            {"step": "Return Revenue Loss", "value_usd": round(-ret_rev_loss, 2), "type": "leak", "provenance": "100% Real Schema"},
            {"step": "Product COGS", "value_usd": round(-s_cogs, 2), "type": "cost", "provenance": "Real COGS (65% Ret Write-off Modeled)"},
            {"step": "Outbound Freight", "value_usd": round(-s_ship_out, 2), "type": "modeled_cost", "provenance": "Modeled $4.95-$11.95"},
            {"step": "Return Freight", "value_usd": round(-s_ship_ret, 2), "type": "modeled_cost", "provenance": "Modeled Reverse"},
            {"step": "Fulfillment & PG Fees", "value_usd": round(-s_fees, 2), "type": "modeled_cost", "provenance": "Modeled 2.5%+$1.50"},
            {"step": "Settled Net CM2", "value_usd": round(s_cm2, 2), "type": "total", "provenance": "Modeled Net Margin"},
        ]

        # Monthly Trend (Full Months + Current Partial Flagged)
        trend_sql = f"""
            SELECT
                STRFTIME(order_month, '%Y-%m-%d') AS order_month,
                BOOL_AND(is_full_month) AS is_full_month,
                ROUND(SUM(settled_gmv_usd), 2) AS settled_gmv_usd,
                ROUND(SUM(settled_cm2_usd), 2) AS settled_cm2_usd,
                ROUND(100.0 * SUM(settled_cm2_usd) / NULLIF(SUM(settled_gmv_usd), 0), 2) AS settled_cm2_pct,
                ROUND(SUM(proxy_gmv_usd), 2) AS proxy_gmv_usd,
                ROUND(100.0 * SUM(proxy_cm2_usd) / NULLIF(SUM(proxy_gmv_usd), 0), 2) AS proxy_cm2_pct
            FROM thelook.mart_unit_economics
            {where_sql}
            GROUP BY 1
            ORDER BY 1 ASC;
        """
        assert_no_cross_schema_sql(trend_sql, allowed_schema="thelook")
        trend_rows = [
            {
                "order_month": r[0],
                "is_full_month": bool(r[1]),
                "settled_gmv_usd": float(r[2] or 0.0),
                "settled_cm2_usd": float(r[3] or 0.0),
                "settled_cm2_pct": float(r[4] or 0.0),
                "proxy_gmv_usd": float(r[5] or 0.0),
                "proxy_cm2_pct": float(r[6] or 0.0),
            }
            for r in con.execute(trend_sql, params).fetchall()
        ]

        # Filter option lists
        opts_sql = """
            SELECT DISTINCT dc_name FROM thelook.mart_unit_economics ORDER BY 1;
        """
        cats_sql = """
            SELECT DISTINCT category FROM thelook.mart_unit_economics ORDER BY 1;
        """
        assert_no_cross_schema_sql(opts_sql, allowed_schema="thelook")
        assert_no_cross_schema_sql(cats_sql, allowed_schema="thelook")
        dc_options = [r[0] for r in con.execute(opts_sql).fetchall()]
        category_options = [r[0] for r in con.execute(cats_sql).fetchall()]

        # Return Pareto Bleeders (filtered by dc/category if supplied)
        ret_where: List[str] = []
        ret_params: List[Any] = []
        if dc_name and dc_name != "ALL":
            ret_where.append("dc_name = ?")
            ret_params.append(dc_name)
        if category and category != "ALL":
            ret_where.append("category = ?")
            ret_params.append(category)
        ret_where_sql = f"WHERE {' AND '.join(ret_where)}" if ret_where else ""
        pareto_sql = f"""
            SELECT dc_name, category, settled_items, returned_items, return_rate_pct,
                   returned_gmv_usd, direct_return_writeoff_usd, net_settled_cm2_usd
            FROM thelook.mart_return_pareto
            {ret_where_sql}
            ORDER BY direct_return_writeoff_usd DESC
            LIMIT 25;
        """
        assert_no_cross_schema_sql(pareto_sql, allowed_schema="thelook")
        pareto_rows = [
            {
                "dc_name": r[0],
                "category": r[1],
                "settled_items": _safe_int(r[2]),
                "returned_items": _safe_int(r[3]),
                "return_rate_pct": _safe_float(r[4]),
                "returned_gmv_usd": _safe_float(r[5]),
                "direct_return_writeoff_usd": _safe_float(r[6]),
                "net_settled_cm2_usd": _safe_float(r[7]),
            }
            for r in con.execute(pareto_sql, ret_params).fetchall()
        ]

        # Split-DC Summary & Free-Shipping Threshold Curve from verified Power BI exports
        split_csv = str((pbi_dir / "thelook_split_dc_summary.csv").resolve()).replace("\\", "/")
        ship_csv = str((pbi_dir / "thelook_shipping_threshold_sim.csv").resolve()).replace("\\", "/")
        split_rows = [
            {
                "split_dc_count": int(r[0]),
                "is_multi_item_order": bool(r[1]),
                "settled_orders": int(r[2]),
                "settled_items": int(r[3]),
                "avg_items_per_order": float(r[4]),
                "settled_gmv_usd": float(r[5]),
                "avg_outbound_ship_per_order_usd": float(r[6]),
                "avg_outbound_ship_per_item_usd": float(r[7]),
                "settled_shipping_usd": float(r[8]),
                "settled_cm2_usd": float(r[9]),
                "consolidation_savings_potential_usd": float(r[10]),
            }
            for r in con.execute(f"SELECT * FROM read_csv_auto('{split_csv}', header=true) ORDER BY 2, 1;").fetchall()
        ]
        threshold_rows = [
            {
                "free_ship_threshold_usd": int(r[0]),
                "abandon_rate": float(r[1]),
                "settled_orders": int(r[2]),
                "free_ship_orders": int(r[3]),
                "total_gmv_usd": float(r[4]),
                "baseline_cm2_usd": float(r[5]),
                "recovered_shipping_usd": float(r[6]),
                "net_abandonment_cm2_impact_usd": float(r[7]),
                "net_cm2_with_recovery_usd": float(r[8]),
            }
            for r in con.execute(f"SELECT * FROM read_csv_auto('{ship_csv}', header=true) ORDER BY 1;").fetchall()
        ]

        # Use exact table-reconciled Split-DC sum when unfiltered; item-additive SQL share when filtered
        if (not dc_name or dc_name == "ALL") and (not category or category == "ALL"):
            filtered_consolidation_savings = round(
                sum(x["consolidation_savings_potential_usd"] for x in split_rows), 2
            )
        else:
            split_filter_parts: List[str] = []
            split_params: List[Any] = []
            if dc_name and dc_name != "ALL":
                split_filter_parts.append("dc_name = ?")
                split_params.append(dc_name)
            if category and category != "ALL":
                split_filter_parts.append("category = ?")
                split_params.append(category)
            split_where_sql = f"WHERE {' AND '.join(split_filter_parts)}" if split_filter_parts else ""
            split_item_sql = f"""
                SELECT ROUND(COALESCE(SUM(consolidation_savings_usd), 0.0), 2)
                FROM thelook.mart_split_dc_slices
                {split_where_sql};
            """
            assert_no_cross_schema_sql(split_item_sql, allowed_schema="thelook")
            filtered_consolidation_savings = _safe_float(con.execute(split_item_sql, split_params).fetchone()[0])

        return {
            "dataset_id": "thelook",
            "mode": mode,
            "filters": {"dc_name": dc_name or "ALL", "category": category or "ALL"},
            "filter_options": {"dc_names": ["ALL"] + dc_options, "categories": ["ALL"] + category_options},
            "kpis": {
                "total_items": int(total_items),
                "settled_items": int(settled_items),
                "returned_items": int(returned_items),
                "return_rate_pct": round((returned_items / settled_items * 100.0) if settled_items > 0 else 0.0, 2),
                "cancelled_items": int(cancelled_items),
                "in_flight_items": int(in_flight_items),
                "split_shipment_items": int(split_items),
                "settled_gmv_usd": round(s_gmv, 2),
                "settled_net_rev_usd": round(s_net_rev, 2),
                "settled_cogs_usd": round(s_cogs, 2),
                "settled_shipping_usd": round(s_ship, 2),
                "settled_fulfill_pg_usd": round(s_fees, 2),
                "settled_cm1_usd": round(s_cm1, 2),
                "settled_cm2_usd": round(s_cm2, 2),
                "settled_cm2_pct": settled_cm2_pct,
                "proxy_gmv_usd": round(p_gmv, 2),
                "proxy_cm2_usd": round(p_cm2, 2),
                "proxy_cm2_pct": proxy_cm2_pct,
                "proxy_cm2_stress_usd": round(p_stress, 2),
                "proxy_cm2_stress_pct": proxy_stress_pct,
                "active_gmv_usd": round(active_gmv, 2),
                "active_cm2_usd": round(active_cm2, 2),
                "active_cm2_pct": active_cm2_pct,
                "active_items": active_items,
                "active_return_rate_pct": active_return_rate_pct,
                "consolidation_savings_usd": round(filtered_consolidation_savings, 2),
            },
            "what_if": {
                "discount_pct": disc_clamped,
                "shipping_relief_per_item_usd": relief_clamped,
                "baseline_settled_cm2_usd": round(s_cm2, 2),
                "simulated_cm2_usd": whatif_cm2,
                "simulated_cm2_pct": whatif_cm2_pct,
                "delta_vs_baseline_usd": round(whatif_cm2 - s_cm2, 2),
                "shipping_cap_hit": shipping_cap_hit,
            },
            "waterfall": waterfall,
            "monthly_trend": trend_rows,
            "return_pareto": pareto_rows,
            "split_dc_summary": split_rows,
            "shipping_threshold_sim": threshold_rows,
        }
    finally:
        con.close()


def get_funnel_cohorts_payload(
    cfg: Optional[MarginLensConfig] = None,
    root: Path = PROJECT_ROOT,
) -> Dict[str, Any]:
    """Return REES46 bot-filtered clickstream funnel and TheLook M0-M12 cohort retention matrix."""
    active_cfg = cfg or load_config()
    con = get_connection(active_cfg, root=root, read_only=True)
    pbi_dir = root / "powerbi" / "data"

    try:
        r46_cat_csv = str((pbi_dir / "rees46_funnel_category.csv").resolve()).replace("\\", "/")
        r46_hr_csv = str((pbi_dir / "rees46_funnel_hourly.csv").resolve()).replace("\\", "/")

        tot_sql = f"""
            SELECT SUM(total_sessions), SUM(view_sessions), SUM(cart_after_view_sessions),
                   SUM(purchase_after_cart_sessions), SUM(express_purchase_sessions),
                   SUM(edge_direct_purchase_sessions), SUM(total_purchasing_sessions),
                   SUM(total_purchase_gmv_usd)
            FROM read_csv_auto('{r46_cat_csv}', header=true);
        """
        r_tot = [float(x or 0.0) for x in con.execute(tot_sql).fetchone()]
        sess, view_s, cart_s, pac_s, exp_s, edge_s, tot_p, gmv = r_tot

        cat_rows = [
            {
                "category_l1": r[0],
                "total_sessions": int(r[1]),
                "view_sessions": int(r[2]),
                "cart_after_view_sessions": int(r[3]),
                "purchase_after_cart_sessions": int(r[4]),
                "express_purchase_sessions": int(r[5]),
                "edge_direct_purchase_sessions": int(r[6]),
                "total_purchasing_sessions": int(r[7]),
                "total_purchase_gmv_usd": float(r[8]),
                "view_to_cart_pct": round(100.0 * r[3] / r[2], 2) if r[2] else 0.0,
                "cart_to_purchase_pct": round(100.0 * r[4] / r[3], 2) if r[3] else 0.0,
                "overall_conv_pct": round(100.0 * r[7] / r[1], 2) if r[1] else 0.0,
            }
            for r in con.execute(
                f"SELECT * FROM read_csv_auto('{r46_cat_csv}', header=true) ORDER BY total_sessions DESC;"
            ).fetchall()
        ]

        hourly_rows = [
            {
                "session_hour_utc": r[0].strftime("%Y-%m-%d %H:%M") if hasattr(r[0], "strftime") else str(r[0]),
                "total_sessions": int(r[1]),
                "view_sessions": int(r[2]),
                "cart_after_view_sessions": int(r[3]),
                "purchase_after_cart_sessions": int(r[4]),
                "express_purchase_sessions": int(r[5]),
                "total_purchasing_sessions": int(r[6]),
                "total_purchase_gmv_usd": float(r[7]),
            }
            for r in con.execute(
                f"SELECT * FROM read_csv_auto('{r46_hr_csv}', header=true) ORDER BY session_hour_utc;"
            ).fetchall()
        ]

        # TheLook Cohort Summary (Weighted M0-M12 + Recent 14 Cohorts Heatmap)
        coh_avg_sql = """
            SELECT month_offset,
                   SUM(cohort_users) AS cohort_users,
                   SUM(active_users) AS active_users,
                   ROUND(100.0 * SUM(active_users) / NULLIF(SUM(cohort_users), 0), 2) AS retention_pct,
                   ROUND(SUM(cohort_gmv_usd), 2) AS cohort_gmv_usd
            FROM thelook.mart_cohorts_90d
            WHERE is_maturity_eligible
            GROUP BY 1
            ORDER BY 1 ASC;
        """
        assert_no_cross_schema_sql(coh_avg_sql, allowed_schema="thelook")
        cohort_curve = [
            {
                "month_offset": int(r[0]),
                "cohort_users": int(r[1]),
                "active_users": int(r[2]),
                "retention_pct": float(r[3] or 0.0),
                "cohort_gmv_usd": float(r[4] or 0.0),
            }
            for r in con.execute(coh_avg_sql).fetchall()
        ]

        coh_matrix_sql = """
            WITH recent_cohorts AS (
                SELECT DISTINCT first_order_month
                FROM thelook.mart_cohorts_90d
                WHERE is_maturity_eligible
                ORDER BY 1 DESC
                LIMIT 12
            )
            SELECT STRFTIME(c.first_order_month, '%Y-%m') AS cohort_month,
                   c.month_offset,
                   c.cohort_users,
                   c.active_users,
                   c.retention_pct
            FROM thelook.mart_cohorts_90d c
            JOIN recent_cohorts rc ON c.first_order_month = rc.first_order_month
            WHERE c.is_maturity_eligible AND c.month_offset <= 6
            ORDER BY 1 ASC, 2 ASC;
        """
        assert_no_cross_schema_sql(coh_matrix_sql, allowed_schema="thelook")
        cohort_matrix = [
            {
                "cohort_month": r[0],
                "month_offset": int(r[1]),
                "cohort_users": int(r[2]),
                "active_users": int(r[3]),
                "retention_pct": float(r[4] or 0.0),
            }
            for r in con.execute(coh_matrix_sql).fetchall()
        ]

        return {
            "rees46_funnel": {
                "dataset_id": "rees46",
                "summary": {
                    "total_sessions": int(sess),
                    "view_sessions": int(view_s),
                    "cart_after_view_sessions": int(cart_s),
                    "purchase_after_cart_sessions": int(pac_s),
                    "express_purchase_sessions": int(exp_s),
                    "edge_direct_purchase_sessions": int(edge_s),
                    "total_purchasing_sessions": int(tot_p),
                    "total_purchase_gmv_usd": round(gmv, 2),
                    "view_to_cart_pct": round(100.0 * cart_s / view_s, 2) if view_s else 0.0,
                    "cart_to_purchase_pct": round(100.0 * pac_s / cart_s, 2) if cart_s else 0.0,
                    "overall_conversion_pct": round(100.0 * tot_p / sess, 2) if sess else 0.0,
                    "express_share_of_purchases_pct": round(100.0 * exp_s / tot_p, 2) if tot_p else 0.0,
                },
                "by_category": cat_rows,
                "by_hour_utc": hourly_rows,
            },
            "thelook_cohorts": {
                "dataset_id": "thelook",
                "weighted_retention_curve": cohort_curve,
                "heatmap_cells": cohort_matrix,
            },
        }
    finally:
        con.close()


def get_olist_logistics_payload(
    cfg: Optional[MarginLensConfig] = None,
    root: Path = PROJECT_ROOT,
) -> Dict[str, Any]:
    """Return Olist Brazil real BRL freight, distance band, and calendar-day SLA review cliff."""
    active_cfg = cfg or load_config()
    con = get_connection(active_cfg, root=root, read_only=True)
    try:
        sla_sql = """
            SELECT
                SUM(order_count) AS total_orders,
                SUM(CASE WHEN order_status = 'delivered' THEN order_count ELSE 0 END) AS delivered_orders,
                SUM(CASE WHEN is_settled THEN order_count ELSE 0 END) AS settled_orders,
                ROUND(SUM(CASE WHEN order_status = 'delivered' AND is_split_seller_order THEN order_count ELSE 0 END), 0) AS split_seller_orders
            FROM olist.mart_orders_sla;
        """
        assert_no_cross_schema_sql(sla_sql, allowed_schema="olist")
        sr = con.execute(sla_sql).fetchone()

        band_sql = """
            SELECT distance_band,
                   SUM(item_count) AS items,
                   SUM(order_count) AS orders,
                   ROUND(SUM(gmv_brl), 2) AS gmv_brl,
                   ROUND(SUM(total_freight_brl), 2) AS freight_brl,
                   ROUND(100.0 * SUM(total_freight_brl) / NULLIF(SUM(gmv_brl), 0), 2) AS freight_pct_of_gmv,
                   ROUND(100.0 * SUM(low_review_items) / NULLIF(SUM(item_count), 0), 2) AS low_review_pct
            FROM olist.mart_unit_logistics
            GROUP BY 1
            ORDER BY 1 ASC;
        """
        assert_no_cross_schema_sql(band_sql, allowed_schema="olist")
        bands = [
            {
                "distance_band": r[0],
                "items": _safe_int(r[1]),
                "orders": _safe_int(r[2]),
                "gmv_brl": _safe_float(r[3]),
                "freight_brl": _safe_float(r[4]),
                "freight_pct_of_gmv": _safe_float(r[5]),
                "low_review_pct": _safe_float(r[6]),
            }
            for r in con.execute(band_sql).fetchall()
        ]
        s_gmv = round(sum(b["gmv_brl"] for b in bands), 2)
        s_frt = round(sum(b["freight_brl"] for b in bands), 2)

        late_sql = """
            SELECT is_late_delivery,
                   SUM(item_count) AS items,
                   ROUND(100.0 * SUM(low_review_items) / NULLIF(SUM(item_count), 0), 2) AS low_review_pct
            FROM olist.mart_unit_logistics
            GROUP BY 1
            ORDER BY 1 ASC;
        """
        assert_no_cross_schema_sql(late_sql, allowed_schema="olist")
        late_map = {bool(r[0]): {"items": _safe_int(r[1]), "low_review_pct": _safe_float(r[2])} for r in con.execute(late_sql).fetchall()}

        return {
            "dataset_id": "olist",
            "currency": "BRL",
            "summary": {
                "total_orders": _safe_int(sr[0]),
                "delivered_orders": _safe_int(sr[1]),
                "settled_orders": _safe_int(sr[2]),
                "settled_gmv_brl": s_gmv,
                "settled_freight_brl": s_frt,
                "freight_pct_of_gmv": round(100.0 * s_frt / s_gmv, 2) if s_gmv > 0 else 0.0,
                "split_seller_orders": _safe_int(sr[3]),
                "ontime_low_review_pct": late_map.get(False, {}).get("low_review_pct", 0.0),
                "late_low_review_pct": late_map.get(True, {}).get("low_review_pct", 0.0),
            },
            "distance_bands": bands,
        }
    finally:
        con.close()


def get_experiments_payload(root: Path = PROJECT_ROOT) -> List[Dict[str, Any]]:
    """Load verified Phase 4 6-Gate A/B benchmark evaluations."""
    p = root / "data" / "marts" / "phase4_ab_benchmarks.json"
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def simulate_experiment(
    scenario: Literal["hillstrom_mens", "hillstrom_womens", "uci_yr1_yr2"] = "hillstrom_mens",
    mde_relative: float = 0.25,
    winsorize_policy: Literal["auto", "standard_control_p99", "conditional_positive_p99", "none"] = "conditional_positive_p99",
    srm_drop_treatment_pct: float = 0.0,
    cfg: Optional[MarginLensConfig] = None,
    root: Path = PROJECT_ROOT,
) -> Dict[str, Any]:
    """Run live 6-Gate statistical evaluation with interactive MDE / Winsorize / SRM skew stress-testing."""
    active_cfg = cfg or load_config()
    con = get_connection(active_cfg, root=root, read_only=True)
    try:
        mde_c = max(0.02, min(0.80, float(mde_relative)))
        drop_c = max(0.0, min(50.0, float(srm_drop_treatment_pct)))

        if scenario in ("hillstrom_mens", "hillstrom_womens"):
            cache_key = f"hillstrom|{active_cfg.duckdb_file(root).resolve()}"
            if cache_key not in _SIM_DF_CACHE:
                _SIM_DF_CACHE[cache_key] = _load_hillstrom_df(con)
            df = _SIM_DF_CACHE[cache_key].copy()
            trt_arm = "Mens E-Mail" if scenario == "hillstrom_mens" else "Womens E-Mail"
            if drop_c > 0.0:
                trt_idx = df.index[df["segment"] == trt_arm]
                drop_n = int(len(trt_idx) * (drop_c / 100.0))
                if drop_n > 0:
                    df = df.drop(trt_idx[:drop_n]).reset_index(drop=True)
            report = evaluate_experiment(
                df=df,
                experiment_name=f"Live Sim: Hillstrom {trt_arm} (Drop={drop_c:.1f}%)",
                arm_col="segment",
                control_arm="No E-Mail",
                treatment_arm=trt_arm,
                primary_col="spend",
                pre_col="history",
                expected_ratios=active_cfg.get_domain("hillstrom").experiment_arms,
                segment_cols=["channel", "zip_code"],
                winsorize_policy=winsorize_policy,
                mde_relative=mde_c,
            )
        else:
            cache_key = f"uci|{active_cfg.duckdb_file(root).resolve()}"
            if cache_key not in _SIM_DF_CACHE:
                _SIM_DF_CACHE[cache_key] = _load_uci_repeat_df(con, seed=42)
            df = _SIM_DF_CACHE[cache_key].copy()
            if drop_c > 0.0:
                trt_idx = df.index[df["variant"] == "treatment"]
                drop_n = int(len(trt_idx) * (drop_c / 100.0))
                if drop_n > 0:
                    df = df.drop(trt_idx[:drop_n]).reset_index(drop=True)
            report = evaluate_experiment(
                df=df,
                experiment_name=f"Live Sim: UCI Yr1->Yr2 Repeat (Drop={drop_c:.1f}%)",
                arm_col="variant",
                control_arm="control",
                treatment_arm="treatment",
                primary_col="post_spend_sim",
                pre_col="yr1_net_gbp",
                expected_ratios={"control": 0.5, "treatment": 0.5},
                guardrails=[
                    GuardrailSpec(
                        name="return_rate_ratio",
                        numerator_col="returns_sim",
                        denominator_col="orders_sim",
                        direction="higher_is_worse",
                        abs_threshold=0.015,
                        rel_threshold_pct=0.25,
                    )
                ],
                winsorize_policy=winsorize_policy if winsorize_policy != "conditional_positive_p99" else "standard_control_p99",
                mde_relative=mde_c,
            )
        return report.model_dump()
    finally:
        con.close()


def get_uplift_payload(root: Path = PROJECT_ROOT) -> List[Dict[str, Any]]:
    """Load verified Phase 4 Causal Uplift + Placebo permutation benchmarks."""
    p = root / "data" / "marts" / "phase4_uplift_benchmarks.json"
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def compute_root_cause_brief(
    dataset_id: Literal["thelook", "olist"] = "thelook",
    dimension: str = "category",
    kpi_mode: Literal["cm2_settled", "cm2_proxy", "olist_freight_pct"] = "cm2_settled",
    period_prev: Optional[str] = None,
    period_curr: Optional[str] = None,
    dc_name: Optional[str] = None,
    category: Optional[str] = None,
    use_llm: bool = True,
    cfg: Optional[MarginLensConfig] = None,
    root: Path = PROJECT_ROOT,
) -> Dict[str, Any]:
    """Run deterministic Rate+Mix+Interaction decomposition and Entity-Value verified brief."""
    filters: Dict[str, str] = {}
    if dataset_id == "thelook":
        if dc_name and dc_name != "ALL":
            if dimension == "dc_name":
                raise ValueError("Cannot filter by a single Warehouse while slicing by Warehouse.")
            filters["dc_name"] = dc_name
        if category and category != "ALL":
            if dimension == "category":
                raise ValueError("Cannot filter by a single Category while slicing by Category.")
            filters["category"] = category

    report: MixShiftReport = analyze_warehouse_mix_shift(
        dataset_id=dataset_id,
        period_prev=period_prev,
        period_curr=period_curr,
        dimension=dimension,
        kpi_mode=kpi_mode,
        filters=filters or None,
        cfg=cfg,
        root=root,
    )
    brief: ExecutiveBrief = generate_verified_brief(report=report, use_llm=use_llm)
    return {
        "report": report.model_dump(),
        "brief": brief.model_dump(),
    }


def build_static_snapshot(
    cfg: Optional[MarginLensConfig] = None,
    root: Path = PROJECT_ROOT,
) -> Dict[str, Any]:
    """Assemble the complete deterministic static JSON snapshot from live services."""
    active_cfg = cfg or load_config()
    overview_settled = get_overview_payload(mode="settled", cfg=active_cfg, root=root)
    overview_proxy = get_overview_payload(mode="proxy", cfg=active_cfg, root=root)
    overview_stress = get_overview_payload(mode="stress", cfg=active_cfg, root=root)
    funnel_cohorts = get_funnel_cohorts_payload(cfg=active_cfg, root=root)
    olist_logistics = get_olist_logistics_payload(cfg=active_cfg, root=root)
    experiments = get_experiments_payload(root=root)
    uplift = get_uplift_payload(root=root)

    # Precompute verified root-cause presets across ALL default dimensions & KPI modes
    rc_presets = {
        "thelook|category|cm2_settled": compute_root_cause_brief("thelook", "category", "cm2_settled", use_llm=False, cfg=active_cfg, root=root),
        "thelook|dc_name|cm2_settled": compute_root_cause_brief("thelook", "dc_name", "cm2_settled", use_llm=False, cfg=active_cfg, root=root),
        "thelook|traffic_source|cm2_settled": compute_root_cause_brief("thelook", "traffic_source", "cm2_settled", use_llm=False, cfg=active_cfg, root=root),
        "thelook|category|cm2_proxy": compute_root_cause_brief("thelook", "category", "cm2_proxy", use_llm=False, cfg=active_cfg, root=root),
        "thelook|dc_name|cm2_proxy": compute_root_cause_brief("thelook", "dc_name", "cm2_proxy", use_llm=False, cfg=active_cfg, root=root),
        "thelook|traffic_source|cm2_proxy": compute_root_cause_brief("thelook", "traffic_source", "cm2_proxy", use_llm=False, cfg=active_cfg, root=root),
        "olist|distance_band|olist_freight_pct": compute_root_cause_brief("olist", "distance_band", "olist_freight_pct", use_llm=False, cfg=active_cfg, root=root),
        "olist|customer_state|olist_freight_pct": compute_root_cause_brief("olist", "customer_state", "olist_freight_pct", use_llm=False, cfg=active_cfg, root=root),
        "olist|category_english|olist_freight_pct": compute_root_cause_brief("olist", "category_english", "olist_freight_pct", use_llm=False, cfg=active_cfg, root=root),
    }

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "provenance": "STATIC_SNAPSHOT_EXPORTED_FROM_DUCKDB",
        "overview": {
            "settled": overview_settled,
            "proxy": overview_proxy,
            "stress": overview_stress,
        },
        "funnel_cohorts": funnel_cohorts,
        "olist_logistics": olist_logistics,
        "experiments": experiments,
        "uplift": uplift,
        "root_cause_presets": rc_presets,
    }
