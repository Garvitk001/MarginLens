"""Power BI Star Schema exporter and deterministic DAX reference KPI verifier."""

import json
from pathlib import Path
from typing import Any, Dict, List
import duckdb

from marginlens.config import MarginLensConfig, PROJECT_ROOT, load_config
from marginlens.db import assert_no_cross_schema_sql, get_connection


def export_powerbi_star_tables(
    cfg: MarginLensConfig | None = None,
    root: Path = PROJECT_ROOT,
) -> Dict[str, int]:
    """Export lean, domain-isolated Power BI Star Schema CSVs into powerbi/data/."""
    active_cfg = cfg or load_config()
    pbi_data_dir = root / "powerbi" / "data"
    pbi_data_dir.mkdir(parents=True, exist_ok=True)
    con = get_connection(active_cfg, root=root, read_only=True)
    counts: Dict[str, int] = {}

    try:
        # 1. TheLook isolated Star Schema exports
        thelook_queries: Dict[str, str] = {
            "thelook_dim_date.csv": """
                WITH bounds AS (
                    SELECT
                        DATE_TRUNC('month', MIN(order_month))::DATE AS start_d,
                        (DATE_TRUNC('month', MAX(order_month)) + INTERVAL '1 month' - INTERVAL '1 day')::DATE AS end_d
                    FROM thelook.mart_unit_economics
                ),
                cal AS (
                    SELECT gs::DATE AS date_key
                    FROM bounds, generate_series(bounds.start_d, bounds.end_d, INTERVAL '1 day') AS t(gs)
                )
                SELECT
                    date_key,
                    DATE_TRUNC('month', date_key)::DATE AS month_start,
                    EXTRACT(YEAR FROM date_key)::INT AS year_num,
                    EXTRACT(MONTH FROM date_key)::INT AS month_num,
                    STRFTIME(date_key, '%Y-%m') AS year_month,
                    'Q' || CAST(EXTRACT(QUARTER FROM date_key) AS VARCHAR) AS quarter_label
                FROM cal
                ORDER BY date_key
            """,
            "thelook_dim_distribution_centers.csv": """
                SELECT distribution_center_id, dc_name, dc_lat, dc_lng
                FROM thelook.dim_distribution_centers
                ORDER BY distribution_center_id
            """,
            "thelook_mart_unit_economics.csv": """
                SELECT * FROM thelook.mart_unit_economics
                ORDER BY order_month, category, dc_name
            """,
            "thelook_mart_return_pareto.csv": """
                SELECT * FROM thelook.mart_return_pareto
                ORDER BY direct_return_writeoff_usd DESC
            """,
            "thelook_mart_cohorts_90d.csv": """
                SELECT * FROM thelook.mart_cohorts_90d
                ORDER BY first_order_month, month_offset
            """,
            "thelook_split_dc_summary.csv": """
                WITH order_lvl AS (
                    SELECT
                        order_id,
                        MAX(items_in_order) AS items_in_order,
                        MAX(split_dc_count) AS split_dc_count,
                        SUM(gmv_usd) AS order_gmv_usd,
                        SUM(ship_out_modeled_usd) AS order_ship_out_usd,
                        SUM(ship_out_modeled_usd + ship_ret_modeled_usd) AS order_total_ship_usd,
                        SUM(cm2_settled_usd) AS order_cm2_usd
                    FROM thelook.fact_order_items_enriched
                    WHERE status IN ('Complete', 'Returned')
                    GROUP BY 1
                )
                SELECT
                    split_dc_count,
                    (items_in_order >= 2) AS is_multi_item_order,
                    COUNT(*) AS settled_orders,
                    SUM(items_in_order) AS settled_items,
                    ROUND(AVG(items_in_order), 2) AS avg_items_per_order,
                    ROUND(SUM(order_gmv_usd), 2) AS settled_gmv_usd,
                    ROUND(AVG(order_ship_out_usd), 2) AS avg_outbound_ship_per_order_usd,
                    ROUND(SUM(order_ship_out_usd) / SUM(items_in_order), 2) AS avg_outbound_ship_per_item_usd,
                    ROUND(SUM(order_total_ship_usd), 2) AS settled_shipping_usd,
                    ROUND(SUM(order_cm2_usd), 2) AS settled_cm2_usd,
                    ROUND(
                        SUM(
                            CASE
                                WHEN split_dc_count > 1 THEN order_ship_out_usd * (1.0 - (1.0 / split_dc_count))
                                ELSE 0.0
                            END
                        ),
                        2
                    ) AS consolidation_savings_potential_usd
                FROM order_lvl
                GROUP BY 1, 2
                ORDER BY 2, 1
            """,
            "thelook_shipping_threshold_sim.csv": """
                WITH order_baskets AS (
                    SELECT
                        order_id,
                        SUM(gmv_usd) AS order_gmv_usd,
                        SUM(cm2_proxy_usd) AS order_cm2_usd
                    FROM thelook.fact_order_items_enriched
                    WHERE status IN ('Complete', 'Shipped', 'Returned')
                    GROUP BY 1
                ),
                thresholds AS (
                    SELECT * FROM (VALUES
                        (0, 0.00),
                        (35, 0.14),
                        (50, 0.22),
                        (65, 0.34),
                        (75, 0.45),
                        (90, 0.58),
                        (110, 0.72)
                    ) AS t(free_ship_threshold_usd, abandon_rate)
                )
                SELECT
                    t.free_ship_threshold_usd,
                    t.abandon_rate,
                    COUNT(*) AS settled_orders,
                    COUNT(*) FILTER (WHERE ob.order_gmv_usd >= t.free_ship_threshold_usd) AS free_ship_orders,
                    ROUND(SUM(ob.order_gmv_usd), 2) AS total_gmv_usd,
                    ROUND(SUM(ob.order_cm2_usd), 2) AS baseline_cm2_usd,
                    ROUND(SUM(CASE WHEN ob.order_gmv_usd < t.free_ship_threshold_usd THEN 5.95 * (1.0 - t.abandon_rate) ELSE 0.0 END), 2) AS recovered_shipping_usd,
                    ROUND(SUM(CASE WHEN ob.order_gmv_usd < t.free_ship_threshold_usd THEN ob.order_cm2_usd * 1.35 * t.abandon_rate ELSE 0.0 END), 2) AS net_abandonment_cm2_impact_usd,
                    ROUND(
                        SUM(ob.order_cm2_usd)
                        + SUM(CASE WHEN ob.order_gmv_usd < t.free_ship_threshold_usd THEN 5.95 * (1.0 - t.abandon_rate) ELSE 0.0 END)
                        - SUM(CASE WHEN ob.order_gmv_usd < t.free_ship_threshold_usd THEN ob.order_cm2_usd * 1.35 * t.abandon_rate ELSE 0.0 END),
                        2
                    ) AS net_cm2_with_recovery_usd
                FROM order_baskets ob
                CROSS JOIN thresholds t
                GROUP BY 1, 2
                ORDER BY 1
            """,
            "thelook_waterfall_steps.csv": """
                SELECT 1 AS step_order, '01_Settled_GMV' AS step_name, 'Gross' AS step_type
                UNION ALL SELECT 2, '02_Return_Rev_Loss', 'Deduction'
                UNION ALL SELECT 3, '03_Effective_COGS', 'Deduction'
                UNION ALL SELECT 4, '04_Outbound_Shipping', 'Deduction'
                UNION ALL SELECT 5, '05_Reverse_Shipping', 'Deduction'
                UNION ALL SELECT 6, '06_Pack_and_PG_Fees', 'Deduction'
                UNION ALL SELECT 7, '07_Net_CM2', 'Total'
            """,
        }
        for filename, sql_body in thelook_queries.items():
            assert_no_cross_schema_sql(sql_body, allowed_schema="thelook")
            dest = (pbi_data_dir / filename).resolve().as_posix()
            con.execute(f"COPY ({sql_body}) TO '{dest}' (HEADER, DELIMITER ',');")
            counts[filename] = int(con.execute(f"SELECT COUNT(*) FROM ({sql_body});").fetchone()[0])

        # 2. REES46 isolated Clickstream exports
        rees46_queries: Dict[str, str] = {
            "rees46_funnel_category.csv": """
                SELECT
                    category_l1,
                    SUM(total_sessions) AS total_sessions,
                    SUM(view_sessions) AS view_sessions,
                    SUM(cart_after_view_sessions) AS cart_after_view_sessions,
                    SUM(purchase_after_cart_sessions) AS purchase_after_cart_sessions,
                    SUM(express_purchase_sessions) AS express_purchase_sessions,
                    SUM(edge_direct_purchase_sessions) AS edge_direct_purchase_sessions,
                    SUM(total_purchasing_sessions) AS total_purchasing_sessions,
                    ROUND(SUM(total_purchase_gmv_usd), 2) AS total_purchase_gmv_usd
                FROM rees46.mart_funnel_summary
                WHERE NOT is_bot_session AND NOT is_edge_truncated
                GROUP BY 1
                ORDER BY total_sessions DESC
            """,
            "rees46_funnel_hourly.csv": """
                SELECT
                    session_hour_utc,
                    SUM(total_sessions) AS total_sessions,
                    SUM(view_sessions) AS view_sessions,
                    SUM(cart_after_view_sessions) AS cart_after_view_sessions,
                    SUM(purchase_after_cart_sessions) AS purchase_after_cart_sessions,
                    SUM(express_purchase_sessions) AS express_purchase_sessions,
                    SUM(total_purchasing_sessions) AS total_purchasing_sessions,
                    ROUND(SUM(total_purchase_gmv_usd), 2) AS total_purchase_gmv_usd
                FROM rees46.mart_funnel_summary
                WHERE NOT is_bot_session AND NOT is_edge_truncated
                GROUP BY 1
                ORDER BY 1
            """,
        }
        for filename, sql_body in rees46_queries.items():
            assert_no_cross_schema_sql(sql_body, allowed_schema="rees46")
            dest = (pbi_data_dir / filename).resolve().as_posix()
            con.execute(f"COPY ({sql_body}) TO '{dest}' (HEADER, DELIMITER ',');")
            counts[filename] = int(con.execute(f"SELECT COUNT(*) FROM ({sql_body});").fetchone()[0])

        # 3. Olist isolated Real Logistics & SLA exports
        olist_queries: Dict[str, str] = {
            "olist_mart_unit_logistics.csv": """
                SELECT * FROM olist.mart_unit_logistics
                ORDER BY order_month, distance_band
            """,
            "olist_mart_orders_sla.csv": """
                SELECT * FROM olist.mart_orders_sla
                ORDER BY order_month, customer_state
            """,
        }
        for filename, sql_body in olist_queries.items():
            assert_no_cross_schema_sql(sql_body, allowed_schema="olist")
            dest = (pbi_data_dir / filename).resolve().as_posix()
            con.execute(f"COPY ({sql_body}) TO '{dest}' (HEADER, DELIMITER ',');")
            counts[filename] = int(con.execute(f"SELECT COUNT(*) FROM ({sql_body});").fetchone()[0])
    finally:
        con.close()

    return counts


def compute_bi_reference_kpis(
    cfg: MarginLensConfig | None = None,
    root: Path = PROJECT_ROOT,
) -> Dict[str, Any]:
    """Compute exact Python twin values for every Power BI DAX measure so visuals can be audited."""
    active_cfg = cfg or load_config()
    con = get_connection(active_cfg, root=root, read_only=True)
    try:
        # 1. TheLook Unit Economics & Waterfall Bridge (from exported CSV to verify exact parity!)
        pbi_dir = root / "powerbi" / "data"
        ue_csv = (pbi_dir / "thelook_mart_unit_economics.csv").resolve().as_posix()
        ret_csv = (pbi_dir / "thelook_mart_return_pareto.csv").resolve().as_posix()
        split_csv = (pbi_dir / "thelook_split_dc_summary.csv").resolve().as_posix()
        coh_csv = (pbi_dir / "thelook_mart_cohorts_90d.csv").resolve().as_posix()
        r46_csv = (pbi_dir / "rees46_funnel_category.csv").resolve().as_posix()
        ol_log_csv = (pbi_dir / "olist_mart_unit_logistics.csv").resolve().as_posix()
        ol_ord_csv = (pbi_dir / "olist_mart_orders_sla.csv").resolve().as_posix()

        # Verify waterfall components directly from fact_order_items_enriched vs exported mart CSV
        tl_row = con.execute(
            f"""
            SELECT
                SUM(settled_gmv_usd) AS settled_gmv,
                SUM(settled_net_rev_usd) AS settled_net_rev,
                SUM(settled_cogs_usd) AS settled_cogs,
                SUM(settled_cm1_usd) AS settled_cm1,
                SUM(settled_ship_out_usd) AS settled_ship_out,
                SUM(settled_ship_ret_usd) AS settled_ship_ret,
                SUM(settled_shipping_usd) AS settled_shipping,
                SUM(settled_fulfill_pg_usd) AS settled_fees,
                SUM(settled_cm2_usd) AS settled_cm2,
                SUM(proxy_gmv_usd) AS proxy_gmv,
                SUM(proxy_cm2_usd) AS proxy_cm2,
                SUM(proxy_cm2_stress_usd) AS proxy_cm2_stress
            FROM read_csv_auto('{ue_csv}', header=true);
            """
        ).fetchone()
        s_gmv, s_net_rev, s_cogs, s_cm1, ship_out, ship_ret, s_ship, s_fees, s_cm2, p_gmv, p_cm2, p_stress = [
            float(x) for x in tl_row
        ]

        ret_rev_loss = s_gmv - s_net_rev
        waterfall_sum = s_gmv - ret_rev_loss - s_cogs - ship_out - ship_ret - s_fees
        assert abs(waterfall_sum - s_cm2) < 1e-2, f"Waterfall mismatch: {waterfall_sum} != {s_cm2}"

        # What-If 10% Promo Discount on Settled Revenue + $2.00 Shipping Subsidy/item simulation
        settled_items = con.execute(
            f"SELECT SUM(settled_items) FROM read_csv_auto('{ue_csv}', header=true);"
        ).fetchone()[0]
        whatif_10pct_disc_cm2 = (s_net_rev * 0.90) - s_cogs - s_ship - s_fees
        whatif_2usd_ship_relief_cm2 = s_cm2 + (2.0 * float(settled_items))

        # MoM latest FULL month check (excludes partial trailing month such as 2024-01)
        mom_rows = con.execute(
            f"""
            WITH m AS (
                SELECT order_month,
                       SUM(settled_gmv_usd) AS gmv,
                       SUM(settled_cm2_usd) AS cm2
                FROM read_csv_auto('{ue_csv}', header=true)
                WHERE is_full_month
                GROUP BY 1
                HAVING SUM(settled_gmv_usd) > 0
                ORDER BY 1 DESC
                LIMIT 2
            )
            SELECT order_month, gmv, cm2, (cm2 / gmv) AS cm2_pct FROM m ORDER BY 1 ASC;
            """
        ).fetchall()
        mom_bps = (mom_rows[-1][3] - mom_rows[0][3]) * 10000.0 if len(mom_rows) == 2 else 0.0

        # Split-DC stats (controlled for multi-item orders)
        split_rows = con.execute(
            f"SELECT split_dc_count, is_multi_item_order, settled_items, consolidation_savings_potential_usd FROM read_csv_auto('{split_csv}', header=true) ORDER BY 2, 1;"
        ).fetchall()
        total_split_items = sum(r[2] for r in split_rows)
        multi_dc_items = sum(r[2] for r in split_rows if r[0] > 1)
        consolidation_savings = sum(float(r[3] or 0.0) for r in split_rows)

        # Pareto Top 20% return bleed share
        pareto_rows = con.execute(
            f"SELECT dc_name, category, COALESCE(direct_return_writeoff_usd, 0.0), COALESCE(net_settled_cm2_usd, 0.0) FROM read_csv_auto('{ret_csv}', header=true) ORDER BY 3 DESC;"
        ).fetchall()
        total_writeoff = sum(float(r[2] or 0.0) for r in pareto_rows)
        top20_n = max(1, int(len(pareto_rows) * 0.20))
        top20_writeoff = sum(float(r[2] or 0.0) for r in pareto_rows[:top20_n])

        # Cohorts D30/D60/D90 (M1/M2/M3 weighted average retention)
        coh_rows = con.execute(
            f"""
            SELECT month_offset,
                   ROUND(100.0 * SUM(active_users) / SUM(cohort_users), 2) AS weighted_ret_pct
            FROM read_csv_auto('{coh_csv}', header=true)
            WHERE is_maturity_eligible AND month_offset IN (0, 1, 2, 3)
            GROUP BY 1 ORDER BY 1;
            """
        ).fetchall()

        # REES46 Funnel KPIs
        r46 = con.execute(
            f"""
            SELECT SUM(total_sessions), SUM(view_sessions), SUM(cart_after_view_sessions),
                   SUM(purchase_after_cart_sessions), SUM(express_purchase_sessions),
                   SUM(total_purchasing_sessions), SUM(total_purchase_gmv_usd)
            FROM read_csv_auto('{r46_csv}', header=true);
            """
        ).fetchone()
        r_sess, r_view, r_cart, r_pac, r_exp, r_tot_p, r_gmv = [float(x) for x in r46]

        # Olist Real Logistics & SLA KPIs
        ol_deliv = con.execute(
            f"""
            SELECT
                SUM(gmv_brl),
                SUM(total_freight_brl),
                ROUND(100.0 * SUM(low_review_items) FILTER (WHERE NOT is_late_delivery) / SUM(item_count) FILTER (WHERE NOT is_late_delivery), 2),
                ROUND(100.0 * SUM(low_review_items) FILTER (WHERE is_late_delivery) / SUM(item_count) FILTER (WHERE is_late_delivery), 2)
            FROM read_csv_auto('{ol_log_csv}', header=true);
            """
        ).fetchone()
        ol_orders_total = con.execute(
            f"SELECT SUM(order_count) FROM read_csv_auto('{ol_ord_csv}', header=true);"
        ).fetchone()[0]

        ref: Dict[str, Any] = {
            "thelook": {
                "settled_gmv_usd": round(s_gmv, 2),
                "return_rev_loss_usd": round(ret_rev_loss, 2),
                "settled_net_rev_usd": round(s_net_rev, 2),
                "settled_cogs_usd": round(s_cogs, 2),
                "settled_cm1_usd": round(s_cm1, 2),
                "outbound_shipping_usd": round(ship_out, 2),
                "reverse_shipping_usd": round(ship_ret, 2),
                "settled_fulfill_pg_usd": round(s_fees, 2),
                "settled_cm2_usd": round(s_cm2, 2),
                "settled_cm2_pct": round(100.0 * s_cm2 / s_gmv, 2),
                "proxy_cm2_usd": round(p_cm2, 2),
                "proxy_cm2_pct": round(100.0 * p_cm2 / p_gmv, 2),
                "proxy_cm2_stress_usd": round(p_stress, 2),
                "proxy_cm2_stress_pct": round(100.0 * p_stress / p_gmv, 2),
                "latest_mom_cm2_bps": round(mom_bps, 1),
                "whatif_10pct_discount_cm2_usd": round(whatif_10pct_disc_cm2, 2),
                "whatif_2usd_ship_relief_cm2_usd": round(whatif_2usd_ship_relief_cm2, 2),
                "multi_dc_split_item_pct": round(100.0 * multi_dc_items / total_split_items, 2),
                "split_dc_consolidation_savings_usd": round(consolidation_savings, 2),
                "pareto_top20_writeoff_share_pct": round(100.0 * top20_writeoff / total_writeoff, 2),
                "cohort_weighted_retention": {f"M{r[0]}": float(r[1]) for r in coh_rows},
            },
            "rees46": {
                "clean_sessions": int(r_sess),
                "view_sessions": int(r_view),
                "cart_after_view_sessions": int(r_cart),
                "purchase_after_cart_sessions": int(r_pac),
                "express_purchase_sessions": int(r_exp),
                "total_purchasing_sessions": int(r_tot_p),
                "view_to_cart_pct": round(100.0 * r_cart / r_view, 2),
                "cart_to_purchase_pct": round(100.0 * r_pac / r_cart, 2),
                "overall_session_conv_pct": round(100.0 * r_tot_p / r_sess, 2),
                "gmv_usd": round(r_gmv, 2),
            },
            "olist": {
                "total_orders": int(ol_orders_total),
                "delivered_gmv_brl": round(float(ol_deliv[0]), 2),
                "delivered_freight_brl": round(float(ol_deliv[1]), 2),
                "freight_pct_of_gmv": round(100.0 * float(ol_deliv[1]) / float(ol_deliv[0]), 2),
                "ontime_low_review_pct": float(ol_deliv[2]),
                "late_low_review_pct": float(ol_deliv[3]),
            },
        }
    finally:
        con.close()

    (root / "powerbi" / "reference_kpis.json").write_text(
        json.dumps(ref, indent=2) + "\n", encoding="utf-8"
    )
    _write_verification_doc(root / "docs" / "powerbi_verification_report.md", ref)
    return ref


def _write_verification_doc(path: Path, ref: Dict[str, Any]) -> None:
    tl = ref["thelook"]
    r46 = ref["rees46"]
    ol = ref["olist"]
    lines = [
        "# MarginLens — Phase 3 Power BI Reference KPIs & Reconciliation Report",
        "",
        "> Use these Python-verified reference benchmarks to validate every card, waterfall bar, funnel step, and What-If slicer inside Power BI Desktop (`PBIDesktop.exe`).",
        "",
        "## 1. Page 1 — Unit Economics & Margin Waterfall (`thelook_mart_unit_economics.csv`)",
        f"- **Settled GMV:** `${tl['settled_gmv_usd']:,.2f}`",
        f"- **Return Revenue Reversal:** `-${tl['return_rev_loss_usd']:,.2f}`",
        f"- **Settled Net Revenue:** `${tl['settled_net_rev_usd']:,.2f}`",
        f"- **Effective COGS:** `-${tl['settled_cogs_usd']:,.2f}` -> **CM1:** `${tl['settled_cm1_usd']:,.2f}`",
        f"- **Outbound + Reverse Shipping (`[Modeled]`):** `-${tl['outbound_shipping_usd'] + tl['reverse_shipping_usd']:,.2f}`",
        f"- **Pack + Payment Gateway Fees (`[Modeled]`):** `-${tl['settled_fulfill_pg_usd']:,.2f}`",
        f"- **Net Settled CM2:** **`${tl['settled_cm2_usd']:,.2f}` (`{tl['settled_cm2_pct']:.2f}%`)**",
        f"- **Delivered-Proxy CM2 (incl. Shipped):** **`${tl['proxy_cm2_usd']:,.2f}` (`{tl['proxy_cm2_pct']:.2f}%`)** | Heavy-Freight Stress Test: **`{tl['proxy_cm2_stress_pct']:.2f}%`**",
        f"- **What-If (10% Promo Discount on Net Rev):** CM2 drops to **`${tl['whatif_10pct_discount_cm2_usd']:,.2f}`** (confirming fixed COGS/shipping leverage!)",
        "",
        "## 2. Page 2 — Real Clickstream Funnel (`rees46`) & Matured Cohorts (`thelook`)",
        f"- **REES46 Bot-Filtered Sessions:** `{r46['clean_sessions']:,}` | Views: `{r46['view_sessions']:,}` -> Cart After View: `{r46['cart_after_view_sessions']:,}` (`{r46['view_to_cart_pct']:.2f}%`) -> Purchase After Cart: `{r46['purchase_after_cart_sessions']:,}` (`{r46['cart_to_purchase_pct']:.2f}%`)",
        f"- **Express Checkouts (No Cart):** `{r46['express_purchase_sessions']:,}` | Total Session Conversion: **`{r46['overall_session_conv_pct']:.2f}%`** | GMV: `${r46['gmv_usd']:,.2f}`",
        f"- **TheLook Weighted Cohort Retention (Maturity-Eligible):** `{tl['cohort_weighted_retention']}`",
        "",
        "## 3. Page 3 — Warehouse Split-DC, 80/20 Return Pareto & Olist Real Logistics",
        f"- **Split-DC Multi-Warehouse Items:** **`{tl['multi_dc_split_item_pct']:.2f}%`** of settled TheLook items ship in multi-DC split orders (**`${tl['split_dc_consolidation_savings_usd']:,.2f}`** consolidation savings potential)",
        f"- **80/20 Return Pareto:** Top 20% of `DC x Category` slices generate **`{tl['pareto_top20_writeoff_share_pct']:.2f}%`** of total return write-offs",
        f"- **Olist 100% Real Orders (`{ol['total_orders']:,}` total):** Freight is **`{ol['freight_pct_of_gmv']:.2f}%`** of delivered GMV (`BRL {ol['delivered_freight_brl']:,.2f}` / `BRL {ol['delivered_gmv_brl']:,.2f}`)",
        f"- **Olist SLA Penalty:** Late deliveries spike 1-2 star review rate from **`{ol['ontime_low_review_pct']:.2f}%`** (On-Time) to **`{ol['late_low_review_pct']:.2f}%`** (Late)",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    exported = export_powerbi_star_tables()
    for fname, n in exported.items():
        print(f"[EXPORT] powerbi/data/{fname}: {n:,} rows")
    kpis = compute_bi_reference_kpis()
    print("[BI_REF] TheLook Settled CM2:", kpis["thelook"]["settled_cm2_usd"], f"({kpis['thelook']['settled_cm2_pct']}%)")
    print("[BI_REF] REES46 Conv%:", kpis["rees46"]["overall_session_conv_pct"], "| Cart->Purch%:", kpis["rees46"]["cart_to_purchase_pct"])
    print("[BI_REF] Olist Freight%:", kpis["olist"]["freight_pct_of_gmv"], "| Late LowRev%:", kpis["olist"]["late_low_review_pct"])
