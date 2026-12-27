"""Generalized Rate + Mix + Interaction Decomposition Engine (100% Reconciled)."""

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional
import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from marginlens.config import MarginLensConfig, PROJECT_ROOT, load_config
from marginlens.db import assert_no_cross_schema_sql, get_connection


class SegmentContribution(BaseModel):
    segment: str
    prev_denominator: float
    curr_denominator: float
    prev_share_pct: float
    curr_share_pct: float
    prev_rate_pct: float
    curr_rate_pct: float
    rate_effect_bps: float
    mix_effect_bps: float
    interaction_effect_bps: float
    total_effect_bps: float
    share_of_total_delta_pct: float


class MixShiftReport(BaseModel):
    dataset_id: str
    kpi_name: str
    dimension: str
    period_prev: str
    period_curr: str
    filter_hash: str
    filters: Dict[str, str] = Field(default_factory=dict)
    prev_kpi_pct: float
    curr_kpi_pct: float
    total_delta_bps: float
    total_rate_effect_bps: float
    total_mix_effect_bps: float
    total_interaction_effect_bps: float
    reconciliation_error_bps: float
    top_negative_drivers: List[SegmentContribution] = Field(default_factory=list)
    top_positive_offsets: List[SegmentContribution] = Field(default_factory=list)
    all_segments: List[SegmentContribution] = Field(default_factory=list)
    available_periods: List[str] = Field(default_factory=list)


def compute_filter_hash(payload: Dict[str, Any]) -> str:
    """Create deterministic 12-char SHA-256 hash binding UI filter state to backend output."""
    canonical = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]


def decompose_kpi_mix_shift(
    df_prev: pd.DataFrame,
    df_curr: pd.DataFrame,
    dimension_col: str,
    numerator_col: str,
    denominator_col: str,
    dataset_id: str,
    kpi_name: str,
    period_prev: str,
    period_curr: str,
    filters: Optional[Dict[str, str]] = None,
    top_k: int = 5,
) -> MixShiftReport:
    """Decompose period-over-period ratio KPI delta into exact Rate + Mix + Interaction effects."""
    p_agg = (
        df_prev.groupby(dimension_col, dropna=False)[[numerator_col, denominator_col]]
        .sum()
        .rename(columns={numerator_col: "n0", denominator_col: "d0"})
    )
    c_agg = (
        df_curr.groupby(dimension_col, dropna=False)[[numerator_col, denominator_col]]
        .sum()
        .rename(columns={numerator_col: "n1", denominator_col: "d1"})
    )
    merged = p_agg.join(c_agg, how="outer").fillna(0.0)

    tot_n0 = float(merged["n0"].sum())
    tot_d0 = float(merged["d0"].sum())
    tot_n1 = float(merged["n1"].sum())
    tot_d1 = float(merged["d1"].sum())

    if tot_d0 <= 0 or tot_d1 <= 0:
        raise ValueError(f"Denominator totals must be positive (prev={tot_d0}, curr={tot_d1}).")

    m0_overall = tot_n0 / tot_d0
    m1_overall = tot_n1 / tot_d1
    delta_overall = m1_overall - m0_overall

    segments: List[SegmentContribution] = []
    sum_rate = 0.0
    sum_mix = 0.0
    sum_inter = 0.0

    for seg_name, row in merged.iterrows():
        n0, d0, n1, d1 = float(row["n0"]), float(row["d0"]), float(row["n1"]), float(row["d1"])
        w0 = d0 / tot_d0
        w1 = d1 / tot_d1
        # Zero-denominator safe convention: assign overall baseline rate M0 when segment has 0 denominator
        m0_i = (n0 / d0) if d0 > 0 else m0_overall
        m1_i = (n1 / d1) if d1 > 0 else m0_overall

        rate_eff = w0 * (m1_i - m0_i)
        mix_eff = (w1 - w0) * (m0_i - m0_overall)
        inter_eff = (w1 - w0) * (m1_i - m0_i)
        tot_eff = rate_eff + mix_eff + inter_eff

        sum_rate += rate_eff
        sum_mix += mix_eff
        sum_inter += inter_eff

        share_of_delta = (tot_eff / delta_overall * 100.0) if abs(delta_overall) > 1e-9 else 0.0

        segments.append(
            SegmentContribution(
                segment=str(seg_name),
                prev_denominator=round(d0, 2),
                curr_denominator=round(d1, 2),
                prev_share_pct=round(w0 * 100.0, 2),
                curr_share_pct=round(w1 * 100.0, 2),
                prev_rate_pct=round(m0_i * 100.0, 2),
                curr_rate_pct=round(m1_i * 100.0, 2),
                rate_effect_bps=round(rate_eff * 10000.0, 2),
                mix_effect_bps=round(mix_eff * 10000.0, 2),
                interaction_effect_bps=round(inter_eff * 10000.0, 2),
                total_effect_bps=round(tot_eff * 10000.0, 2),
                share_of_total_delta_pct=round(share_of_delta, 2),
            )
        )

    recon_err_bps = abs((sum_rate + sum_mix + sum_inter) - delta_overall) * 10000.0
    assert recon_err_bps < 1e-4, f"Mix-shift reconciliation error too large: {recon_err_bps} bps"

    neg_sorted = sorted([s for s in segments if s.total_effect_bps < 0], key=lambda x: x.total_effect_bps)
    pos_sorted = sorted([s for s in segments if s.total_effect_bps > 0], key=lambda x: -x.total_effect_bps)
    all_sorted = sorted(segments, key=lambda x: x.total_effect_bps)

    f_dict = filters or {}
    f_hash = compute_filter_hash(
        {
            "dataset_id": dataset_id,
            "kpi_name": kpi_name,
            "dimension": dimension_col,
            "period_prev": period_prev,
            "period_curr": period_curr,
            "filters": f_dict,
        }
    )

    return MixShiftReport(
        dataset_id=dataset_id,
        kpi_name=kpi_name,
        dimension=dimension_col,
        period_prev=period_prev,
        period_curr=period_curr,
        filter_hash=f_hash,
        filters=f_dict,
        prev_kpi_pct=round(m0_overall * 100.0, 2),
        curr_kpi_pct=round(m1_overall * 100.0, 2),
        total_delta_bps=round(delta_overall * 10000.0, 2),
        total_rate_effect_bps=round(sum_rate * 10000.0, 2),
        total_mix_effect_bps=round(sum_mix * 10000.0, 2),
        total_interaction_effect_bps=round(sum_inter * 10000.0, 2),
        reconciliation_error_bps=round(recon_err_bps, 8),
        top_negative_drivers=neg_sorted[:top_k],
        top_positive_offsets=pos_sorted[:top_k],
        all_segments=all_sorted,
    )


def analyze_warehouse_mix_shift(
    dataset_id: Literal["thelook", "olist"] = "thelook",
    period_prev: Optional[str] = None,
    period_curr: Optional[str] = None,
    dimension: str = "category",
    kpi_mode: Literal["cm2_settled", "cm2_proxy", "olist_freight_pct"] = "cm2_settled",
    filters: Optional[Dict[str, str]] = None,
    cfg: Optional[MarginLensConfig] = None,
    root: Path = PROJECT_ROOT,
) -> MixShiftReport:
    """Run deterministic Mix-Shift directly against isolated DuckDB marts."""
    active_cfg = cfg or load_config()
    con = get_connection(active_cfg, root=root, read_only=True)
    f_dict = {k: v for k, v in (filters or {}).items() if v and v != "ALL"}

    try:
        if dataset_id == "thelook":
            if kpi_mode not in ("cm2_settled", "cm2_proxy"):
                raise ValueError(f"Invalid kpi_mode '{kpi_mode}' for dataset 'thelook'. Use 'cm2_settled' or 'cm2_proxy'.")
            allowed_dims = {"category", "dc_name", "traffic_source", "logistics_zone"}
            if dimension not in allowed_dims:
                raise ValueError(f"Invalid TheLook dimension '{dimension}'. Allowed: {sorted(allowed_dims)}")

            full_months = [
                r[0].strftime("%Y-%m-%d")
                for r in con.execute(
                    "SELECT DISTINCT order_month FROM thelook.mart_unit_economics WHERE is_full_month ORDER BY 1 DESC;"
                ).fetchall()
            ]
            if period_prev is None or period_curr is None:
                period_curr = period_curr or full_months[0]
                period_prev = period_prev or full_months[1]

            where_parts = ["order_month IN (?, ?)"]
            params: List[Any] = [period_prev, period_curr]
            for col in ("dc_name", "category", "traffic_source", "logistics_zone"):
                if col in f_dict:
                    where_parts.append(f"{col} = ?")
                    params.append(f_dict[col])

            num_col = "settled_cm2_usd" if kpi_mode == "cm2_settled" else "proxy_cm2_usd"
            den_col = "settled_gmv_usd" if kpi_mode == "cm2_settled" else "proxy_gmv_usd"
            kpi_label = "Net Settled CM2 (%)" if kpi_mode == "cm2_settled" else "Delivered-Proxy CM2 (%)"

            sql = f"""
                SELECT
                    CAST(order_month AS VARCHAR) AS period,
                    {dimension},
                    SUM({num_col}) AS num_val,
                    SUM({den_col}) AS den_val
                FROM thelook.mart_unit_economics
                WHERE {' AND '.join(where_parts)}
                GROUP BY 1, 2;
            """
            assert_no_cross_schema_sql(sql, allowed_schema="thelook")
            df = con.execute(sql, params).df()
        else:
            if kpi_mode != "olist_freight_pct":
                raise ValueError(f"Invalid kpi_mode '{kpi_mode}' for dataset 'olist'. Use 'olist_freight_pct'.")
            allowed_dims = {"category_english", "customer_state", "seller_state", "distance_band"}
            if dimension not in allowed_dims:
                raise ValueError(f"Invalid Olist dimension '{dimension}'. Allowed: {sorted(allowed_dims)}")
            full_months = [
                r[0].strftime("%Y-%m-%d")
                for r in con.execute(
                    """
                    SELECT order_month
                    FROM olist.mart_unit_logistics
                    GROUP BY 1
                    HAVING SUM(item_count) >= 1000
                    ORDER BY 1 DESC;
                    """
                ).fetchall()
            ]
            if period_prev is None or period_curr is None:
                period_curr = period_curr or full_months[0]
                period_prev = period_prev or full_months[1]

            where_parts = ["order_month IN (?, ?)"]
            params = [period_prev, period_curr]
            for col in ("customer_state", "category_english", "seller_state", "distance_band"):
                if col in f_dict:
                    where_parts.append(f"{col} = ?")
                    params.append(f_dict[col])

            sql = f"""
                SELECT
                    CAST(order_month AS VARCHAR) AS period,
                    {dimension},
                    SUM(total_freight_brl) AS num_val,
                    SUM(gmv_brl) AS den_val
                FROM olist.mart_unit_logistics
                WHERE {' AND '.join(where_parts)}
                GROUP BY 1, 2;
            """
            assert_no_cross_schema_sql(sql, allowed_schema="olist")
            df = con.execute(sql, params).df()
            kpi_label = "Real Freight (% of GMV)"
    finally:
        con.close()

    if period_prev >= period_curr:
        raise ValueError(
            f"Baseline month ({period_prev}) must be earlier than comparison month ({period_curr})."
        )

    df_prev = df[df["period"] == period_prev]
    df_curr = df[df["period"] == period_curr]
    report = decompose_kpi_mix_shift(
        df_prev=df_prev,
        df_curr=df_curr,
        dimension_col=dimension,
        numerator_col="num_val",
        denominator_col="den_val",
        dataset_id=dataset_id,
        kpi_name=kpi_label,
        period_prev=period_prev,
        period_curr=period_curr,
        filters=f_dict,
    )
    report.available_periods = full_months[:18]
    return report
