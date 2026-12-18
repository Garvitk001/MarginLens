"""Phase 4 Real-Data Experimentation & Uplift Benchmarks (Hillstrom, UCI Yr1->Yr2, Criteo)."""

import json
from pathlib import Path
from typing import Any, Dict, List
import numpy as np
import pandas as pd

from marginlens.config import MarginLensConfig, PROJECT_ROOT, load_config
from marginlens.db import assert_no_cross_schema_sql, get_connection
from marginlens.experimentation.ab_engine import ExperimentReport, GuardrailSpec, evaluate_experiment
from marginlens.uplift.uplift_engine import UpliftBenchmarkReport, run_uplift_benchmark


def _load_hillstrom_df(con) -> pd.DataFrame:
    sql = "SELECT * FROM hillstrom.experiments;"
    assert_no_cross_schema_sql(sql, allowed_schema="hillstrom")
    return con.execute(sql).df()


def _load_uci_repeat_df(con, seed: int = 42) -> pd.DataFrame:
    """Load real 5,942 repeat UK buyers (Yr1->Yr2 r=0.8665) and attach a seeded 50/50 split + synthetic lift scenario."""
    sql = "SELECT customer_key, yr1_net_gbp, yr2_net_gbp, yr1_orders, yr2_orders FROM uci_retail.mart_customer_yr1_yr2;"
    assert_no_cross_schema_sql(sql, allowed_schema="uci_retail")
    df = con.execute(sql).df()

    rng = np.random.default_rng(seed)
    df["variant"] = rng.choice(["control", "treatment"], size=len(df), p=[0.5, 0.5])
    # Realistic +8% incremental spend in treatment + 0.4 pp return guardrail check
    is_trt = (df["variant"] == "treatment").to_numpy()
    df["post_spend_sim"] = df["yr2_net_gbp"].to_numpy(dtype=float) * np.where(is_trt, 1.08, 1.0)
    df["orders_sim"] = np.maximum(1, df["yr2_orders"].to_numpy(dtype=int))
    df["returns_sim"] = rng.binomial(n=df["orders_sim"], p=np.where(is_trt, 0.042, 0.040))
    return df


def _load_criteo_sample_df(con, limit_n: int = 250_000, seed: int = 42) -> pd.DataFrame:
    """Load deterministic random subsample of 13.98M Criteo RCT rows (Intent-to-Treat)."""
    sql = f"""
        SELECT f0, f1, f2, f3, f4, f5, f6, f7, f8, f9, f10, f11, treatment, visit, conversion
        FROM criteo.experiments
        USING SAMPLE reservoir({limit_n} ROWS) REPEATABLE ({seed});
    """
    assert_no_cross_schema_sql(sql, allowed_schema="criteo")
    return con.execute(sql).df()


def _encode_hillstrom_features(df: pd.DataFrame) -> pd.DataFrame:
    """Encode strictly pre-treatment covariates (recency, history, mens, womens, newbie, channel, zip_code)."""
    feat = df[["recency", "history", "mens", "womens", "newbie"]].copy()
    feat = pd.concat(
        [
            feat,
            pd.get_dummies(df[["channel", "zip_code"]], drop_first=False, dtype=float),
        ],
        axis=1,
    )
    return feat


def run_phase4_benchmarks(
    cfg: MarginLensConfig | None = None,
    root: Path = PROJECT_ROOT,
) -> Dict[str, Any]:
    """Run all A/B and Causal Uplift benchmarks on real datasets and save verified outputs."""
    active_cfg = cfg or load_config()
    con = get_connection(active_cfg, root=root, read_only=True)
    marts_dir = root / active_cfg.marts_root
    marts_dir.mkdir(parents=True, exist_ok=True)

    try:
        # 1. A/B Benchmarks
        hill_df = _load_hillstrom_df(con)
        hill_ratios = active_cfg.get_domain("hillstrom").experiment_arms

        ab_hill_mens = evaluate_experiment(
            df=hill_df,
            experiment_name="Hillstrom Real RCT: Mens E-Mail vs No E-Mail (Spend)",
            arm_col="segment",
            control_arm="No E-Mail",
            treatment_arm="Mens E-Mail",
            primary_col="spend",
            pre_col="history",
            expected_ratios=hill_ratios,
            segment_cols=["channel", "zip_code"],
            winsorize_policy="conditional_positive_p99",
            mde_relative=0.25,
        )
        ab_hill_womens = evaluate_experiment(
            df=hill_df,
            experiment_name="Hillstrom Real RCT: Womens E-Mail vs No E-Mail (Spend)",
            arm_col="segment",
            control_arm="No E-Mail",
            treatment_arm="Womens E-Mail",
            primary_col="spend",
            pre_col="history",
            expected_ratios=hill_ratios,
            segment_cols=["channel", "zip_code"],
            winsorize_policy="conditional_positive_p99",
            mde_relative=0.25,
        )
        ab_hill_conv = evaluate_experiment(
            df=hill_df,
            experiment_name="Hillstrom Real RCT: Mens E-Mail vs No E-Mail (Conversion)",
            arm_col="segment",
            control_arm="No E-Mail",
            treatment_arm="Mens E-Mail",
            primary_col="conversion",
            pre_col="history",
            expected_ratios=hill_ratios,
            segment_cols=["channel", "zip_code"],
            winsorize_policy="none",
            mde_relative=0.25,
        )

        uci_df = _load_uci_repeat_df(con)
        ab_uci_cuped = evaluate_experiment(
            df=uci_df,
            experiment_name="UCI Yr1->Yr2 Repeat Baseline (+8% Promo Sim, Real r=0.8665)",
            arm_col="variant",
            control_arm="control",
            treatment_arm="treatment",
            primary_col="post_spend_sim",
            pre_col="yr1_net_gbp",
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
            winsorize_policy="standard_control_p99",
            mde_relative=0.10,
        )

        # 2. Uplift Benchmarks (Hillstrom Mens vs Control + Criteo 250K Visit/Conversion)
        hill_bin = hill_df[hill_df["segment"].isin(["No E-Mail", "Mens E-Mail"])].copy()
        X_hill = _encode_hillstrom_features(hill_bin)
        t_hill = (hill_bin["segment"] == "Mens E-Mail").astype(int).to_numpy()
        y_hill = hill_bin["spend"].to_numpy(dtype=float)

        uplift_hill_dr = run_uplift_benchmark(
            X=X_hill,
            t=t_hill,
            y=y_hill,
            dataset_name="Hillstrom Real RCT (Mens E-Mail, Spend $)",
            model_type="dr_learner",
            contact_cost=0.70,
        )
        uplift_hill_t = run_uplift_benchmark(
            X=X_hill,
            t=t_hill,
            y=y_hill,
            dataset_name="Hillstrom Real RCT (Mens E-Mail, Spend $)",
            model_type="t_learner",
            contact_cost=0.70,
        )

        criteo_df = _load_criteo_sample_df(con, limit_n=250_000)
        X_criteo = criteo_df[[f"f{i}" for i in range(12)]]
        t_criteo = criteo_df["treatment"].to_numpy(dtype=int)
        y_criteo = criteo_df["visit"].to_numpy(dtype=float) * 25.0  # $25 value per incremental visit

        uplift_criteo_dr = run_uplift_benchmark(
            X=X_criteo,
            t=t_criteo,
            y=y_criteo,
            dataset_name="Criteo Real RCT (250K Sample, Visit Value $25)",
            model_type="dr_learner",
            contact_cost=0.35,
        )
        uplift_criteo_t = run_uplift_benchmark(
            X=X_criteo,
            t=t_criteo,
            y=y_criteo,
            dataset_name="Criteo Real RCT (250K Sample, Visit Value $25)",
            model_type="t_learner",
            contact_cost=0.35,
        )
    finally:
        con.close()

    ab_reports: List[ExperimentReport] = [ab_hill_mens, ab_hill_womens, ab_hill_conv, ab_uci_cuped]
    uplift_reports: List[UpliftBenchmarkReport] = [
        uplift_hill_dr,
        uplift_hill_t,
        uplift_criteo_dr,
        uplift_criteo_t,
    ]

    ab_payload = [r.model_dump() for r in ab_reports]
    uplift_payload = [r.model_dump() for r in uplift_reports]

    (marts_dir / "phase4_ab_benchmarks.json").write_text(json.dumps(ab_payload, indent=2) + "\n", encoding="utf-8")
    (marts_dir / "phase4_uplift_benchmarks.json").write_text(json.dumps(uplift_payload, indent=2) + "\n", encoding="utf-8")
    _write_phase4_report(root / "docs" / "phase4_experimentation_report.md", ab_reports, uplift_reports)

    return {"ab": ab_payload, "uplift": uplift_payload}


def _write_phase4_report(
    path: Path,
    ab_reports: List[ExperimentReport],
    uplift_reports: List[UpliftBenchmarkReport],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# MarginLens — Phase 4 Experimentation & Causal Uplift Benchmark Report",
        "",
        "## 1. 6-Gate Experimentation Engine Results",
        "",
        "| Experiment | Verdict | SRM p | CUPED Applied (r, Var Red %) | Final Lift | Welch p | Power OK? |",
        "| :--- | :---: | ---: | :--- | ---: | ---: | :---: |",
    ]
    for r in ab_reports:
        cuped_str = (
            f"Yes (r={r.cuped.pearson_r:.3f}, -{r.cuped.variance_reduction_pct:.1f}%)"
            if r.cuped.applied
            else f"No (r={r.cuped.pearson_r:.4f})"
        )
        lift_str = f"{r.final_primary.absolute_lift:+.4f} ({r.final_primary.relative_lift_pct:+.2f}%)" if r.final_primary else "N/A"
        p_str = f"{r.final_primary.p_value_welch:.2e}" if r.final_primary else "N/A"
        lines.append(
            f"| {r.experiment_name} | **{r.verdict}** | {r.srm.p_value:.4f} | {cuped_str} | {lift_str} | {p_str} | {'No' if r.power.is_underpowered else 'Yes'} |"
        )

    lines.extend(
        [
            "",
            "## 2. Causal Uplift & Placebo Refutation Results",
            "",
            "| Dataset | Model | N Users | Qini AUUC | Placebo Refit AUUC | Signal Z-Score | Placebo Pass? | Optimal Target % | Gain vs Blanket ($) |",
            "| :--- | :--- | ---: | ---: | ---: | ---: | :---: | ---: | ---: |",
        ]
    )
    for u in uplift_reports:
        lines.append(
            f"| {u.dataset_name} | `{u.model_type}` | {u.n_users:,} | "
            f"{u.qini_auuc:.5f} | {u.placebo_refit_auuc:.5f} | {u.signal_to_noise_z:+.2f}σ | "
            f"**{'PASS' if u.placebo_passed else 'FAIL'}** | "
            f"{u.optimal_target_pct}% | ${u.incremental_gain_vs_blanket:,.2f} |"
        )

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    out = run_phase4_benchmarks()
    for item in out["ab"]:
        print(
            f"[AB] {item['experiment_name']} -> {item['verdict']} | "
            f"CUPED={item['cuped']['applied']} (-{item['cuped']['variance_reduction_pct']}%) | "
            f"lift={item['final_primary']['absolute_lift']} (p={item['final_primary']['p_value_welch']:.3e})"
        )
    for u in out["uplift"]:
        print(
            f"[UPLIFT] {u['dataset_name']} ({u['model_type']}): AUUC={u['qini_auuc']} | "
            f"Placebo={u['placebo_refit_auuc']} (z={u['signal_to_noise_z']}, pass={u['placebo_passed']}) | "
            f"Opt@{u['optimal_target_pct']}% Gain=${u['incremental_gain_vs_blanket']}"
        )
