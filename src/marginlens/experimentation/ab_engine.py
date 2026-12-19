"""6-Gate Production Experimentation Engine (Power, SRM, Winsorize, Pooled CUPED, Delta Method, Simpson)."""

from dataclasses import dataclass
from typing import Dict, List, Literal, Optional, Sequence
import numpy as np
import pandas as pd
from pydantic import BaseModel, Field
from scipy import stats
from statsmodels.stats.power import NormalIndPower


VerdictType = Literal["SHIP", "HOLD", "KILL", "INVALID_SRM"]


class PowerResult(BaseModel):
    observed_n_control: int
    observed_n_treatment: int
    required_n_per_arm: int
    mde_relative: float
    estimated_power: float
    is_underpowered: bool


class SRMResult(BaseModel):
    passed: bool
    chi2_stat: float
    p_value: float
    observed_counts: Dict[str, int]
    expected_ratios: Dict[str, float]


class WinsorizeResult(BaseModel):
    applied: bool
    policy: str
    cap_value: Optional[float] = None
    clipped_control_count: int = 0
    clipped_treatment_count: int = 0


class CUPEDResult(BaseModel):
    applied: bool
    reason: str
    pearson_r: float
    theta: float
    variance_reduction_pct: float


class MetricTestResult(BaseModel):
    metric_name: str
    control_mean: float
    treatment_mean: float
    absolute_lift: float
    relative_lift_pct: float
    ci_95_low: float
    ci_95_high: float
    p_value_welch: float
    p_value_mannwhitney: Optional[float] = None
    significant: bool


class GuardrailResult(BaseModel):
    metric_name: str
    is_ratio: bool
    control_value: float
    treatment_value: float
    delta: float
    p_value: float
    breached: bool
    reason: str


class SegmentSliceResult(BaseModel):
    dimension: str
    segment: str
    share_pct: float
    control_n: int
    treatment_n: int
    treatment_share_in_segment: float
    absolute_lift: float
    p_value: float
    q_value_fdr: float
    reverses_overall: bool


class ExperimentReport(BaseModel):
    experiment_name: str
    verdict: VerdictType
    verdict_reasons: List[str]
    power: PowerResult
    srm: SRMResult
    winsorization: WinsorizeResult
    cuped: CUPEDResult
    raw_primary: Optional[MetricTestResult] = None
    final_primary: Optional[MetricTestResult] = None
    guardrails: List[GuardrailResult] = Field(default_factory=list)
    simpson_warning: bool = False
    segment_slices: List[SegmentSliceResult] = Field(default_factory=list)


@dataclass(frozen=True)
class GuardrailSpec:
    name: str
    numerator_col: str
    denominator_col: Optional[str] = None
    direction: Literal["lower_is_worse", "higher_is_worse"] = "lower_is_worse"
    abs_threshold: float = 0.50
    rel_threshold_pct: float = 0.03


def check_srm(
    observed_counts: Dict[str, int],
    expected_ratios: Dict[str, float],
    alpha: float = 0.001,
) -> SRMResult:
    """Gate 1: Two-sided Chi-Square Goodness-of-Fit supporting 2-arm or multi-arm experiments."""
    arms = list(expected_ratios.keys())
    obs = np.array([observed_counts.get(arm, 0) for arm in arms], dtype=float)
    ratios = np.array([expected_ratios[arm] for arm in arms], dtype=float)
    ratios = ratios / ratios.sum()
    total = float(obs.sum())
    exp = ratios * total

    if total <= 0 or np.any(exp <= 0):
        return SRMResult(
            passed=False,
            chi2_stat=float("inf"),
            p_value=0.0,
            observed_counts=observed_counts,
            expected_ratios=expected_ratios,
        )

    chi2, p_val = stats.chisquare(obs, f_exp=exp)
    return SRMResult(
        passed=bool(p_val >= alpha),
        chi2_stat=round(float(chi2), 4),
        p_value=float(p_val),
        observed_counts={k: int(observed_counts.get(k, 0)) for k in arms},
        expected_ratios={k: round(float(r), 6) for k, r in zip(arms, ratios)},
    )


def check_power_and_mde(
    y_control: np.ndarray,
    n_treatment: int,
    mde_relative: float = 0.10,
    alpha: float = 0.05,
    target_power: float = 0.80,
) -> PowerResult:
    """Gate 0: Compute required sample size and achieved power from Control baseline variance."""
    n_ctrl = len(y_control)
    ctrl_mean = float(np.mean(y_control)) if n_ctrl > 0 else 0.0
    ctrl_std = float(np.std(y_control, ddof=1)) if n_ctrl > 1 else 0.0

    if n_ctrl < 2 or n_treatment < 2 or ctrl_mean <= 0 or ctrl_std <= 0:
        return PowerResult(
            observed_n_control=n_ctrl,
            observed_n_treatment=n_treatment,
            required_n_per_arm=0,
            mde_relative=mde_relative,
            estimated_power=0.0,
            is_underpowered=True,
        )

    effect_size = abs(ctrl_mean * mde_relative) / ctrl_std
    power_calc = NormalIndPower()
    ratio = n_treatment / n_ctrl
    req_n = int(
        np.ceil(power_calc.solve_power(effect_size=effect_size, power=target_power, alpha=alpha, ratio=ratio))
    )
    achieved = float(
        power_calc.power(effect_size=effect_size, nobs1=n_ctrl, alpha=alpha, ratio=ratio)
    )
    return PowerResult(
        observed_n_control=n_ctrl,
        observed_n_treatment=n_treatment,
        required_n_per_arm=req_n,
        mde_relative=mde_relative,
        estimated_power=round(achieved, 4),
        is_underpowered=bool(n_ctrl < req_n or achieved < target_power - 0.02),
    )


def winsorize_control_anchored(
    y_control: np.ndarray,
    y_treatment: np.ndarray,
    quantile: float = 0.99,
    policy: Literal["auto", "standard_control_p99", "conditional_positive_p99", "none"] = "auto",
) -> tuple[np.ndarray, np.ndarray, WinsorizeResult]:
    """Gate 2: Control-anchored upper Winsorization safe for zero-inflated revenue arrays."""
    y_c = y_control.astype(float).copy()
    y_t = y_treatment.astype(float).copy()

    # Never winsorize binary flags
    unique_vals = np.unique(np.concatenate([y_c, y_t]))
    if policy == "none" or len(unique_vals) <= 2:
        return y_c, y_t, WinsorizeResult(applied=False, policy="binary_or_none")

    zero_share = float(np.mean(y_c <= 0))
    chosen = policy
    if chosen == "auto":
        chosen = "conditional_positive_p99" if zero_share >= 0.90 else "standard_control_p99"

    if chosen == "conditional_positive_p99":
        positives = y_c[y_c > 0]
        if len(positives) < 10:
            return y_c, y_t, WinsorizeResult(applied=False, policy=f"{chosen}_insufficient_positives")
        cap = float(np.quantile(positives, quantile))
    else:
        cap = float(np.quantile(y_c, quantile))
        if cap <= 0:
            return y_c, y_t, WinsorizeResult(applied=False, policy="zero_cap_skipped")

    c_clipped = int(np.sum(y_c > cap))
    t_clipped = int(np.sum(y_t > cap))
    return (
        np.minimum(y_c, cap),
        np.minimum(y_t, cap),
        WinsorizeResult(
            applied=True,
            policy=chosen,
            cap_value=round(cap, 4),
            clipped_control_count=c_clipped,
            clipped_treatment_count=t_clipped,
        ),
    )


def apply_cuped(
    y_control: np.ndarray,
    x_control: Optional[np.ndarray],
    y_treatment: np.ndarray,
    x_treatment: Optional[np.ndarray],
    min_abs_corr: float = 0.10,
) -> tuple[np.ndarray, np.ndarray, CUPEDResult]:
    """Gate 3: Pooled OLS CUPED adjustment with pre-registered correlation threshold."""
    if x_control is None or x_treatment is None:
        return y_control, y_treatment, CUPEDResult(
            applied=False, reason="No pre-experiment covariate supplied", pearson_r=0.0, theta=0.0, variance_reduction_pct=0.0
        )

    y_pool = np.concatenate([y_control, y_treatment]).astype(float)
    x_pool = np.concatenate([x_control, x_treatment]).astype(float)

    var_x = float(np.var(x_pool, ddof=1))
    var_y = float(np.var(y_pool, ddof=1))
    if var_x <= 1e-12 or var_y <= 1e-12:
        return y_control, y_treatment, CUPEDResult(
            applied=False, reason="Zero covariate or outcome variance", pearson_r=0.0, theta=0.0, variance_reduction_pct=0.0
        )

    cov_xy = float(np.cov(y_pool, x_pool, ddof=1)[0, 1])
    pearson_r = cov_xy / np.sqrt(var_x * var_y)
    theta = cov_xy / var_x

    if abs(pearson_r) < min_abs_corr:
        return y_control, y_treatment, CUPEDResult(
            applied=False,
            reason=f"Pre-post |r|={abs(pearson_r):.4f} < {min_abs_corr:.2f} gate; using Winsorized Welch",
            pearson_r=round(float(pearson_r), 4),
            theta=round(float(theta), 6),
            variance_reduction_pct=0.0,
        )

    x_mean_pool = float(np.mean(x_pool))
    y_c_adj = y_control - theta * (x_control - x_mean_pool)
    y_t_adj = y_treatment - theta * (x_treatment - x_mean_pool)

    var_before = float(np.var(y_control, ddof=1) + np.var(y_treatment, ddof=1))
    var_after = float(np.var(y_c_adj, ddof=1) + np.var(y_t_adj, ddof=1))
    var_red = (1.0 - (var_after / var_before)) * 100.0 if var_before > 0 else 0.0

    return y_c_adj, y_t_adj, CUPEDResult(
        applied=True,
        reason="Pooled CUPED applied",
        pearson_r=round(float(pearson_r), 4),
        theta=round(float(theta), 6),
        variance_reduction_pct=round(float(var_red), 2),
    )


def _welch_test(
    metric_name: str,
    y_c: np.ndarray,
    y_t: np.ndarray,
    raw_mean_c: Optional[float] = None,
    raw_mean_t: Optional[float] = None,
    alpha: float = 0.05,
    include_mw: bool = True,
) -> MetricTestResult:
    """Compute Welch's t-test with exact Welch-Satterthwaite CI + Mann-Whitney sanity check."""
    n_c, n_t = len(y_c), len(y_t)
    m_c = float(np.mean(y_c))
    m_t = float(np.mean(y_t))
    disp_c = float(raw_mean_c) if raw_mean_c is not None else m_c
    disp_t = float(raw_mean_t) if raw_mean_t is not None else m_t
    diff = m_t - m_c
    rel_pct = (diff / abs(disp_c) * 100.0) if abs(disp_c) > 1e-12 else 0.0

    v_c = float(np.var(y_c, ddof=1)) if n_c > 1 else 0.0
    v_t = float(np.var(y_t, ddof=1)) if n_t > 1 else 0.0
    se = np.sqrt((v_c / max(n_c, 1)) + (v_t / max(n_t, 1)))

    if se <= 1e-12:
        p_val = 1.0 if abs(diff) <= 1e-12 else 0.0
        ci_low, ci_high = diff, diff
    else:
        _, p_val = stats.ttest_ind(y_t, y_c, equal_var=False)
        p_val = float(p_val)
        num = ((v_c / n_c) + (v_t / n_t)) ** 2
        den = (((v_c / n_c) ** 2) / max(n_c - 1, 1)) + (((v_t / n_t) ** 2) / max(n_t - 1, 1))
        df = max(num / max(den, 1e-12), 1.0)
        t_crit = float(stats.t.ppf(1.0 - alpha / 2.0, df=df))
        ci_low = diff - t_crit * se
        ci_high = diff + t_crit * se

    mw_p: Optional[float] = None
    if include_mw and n_c > 0 and n_t > 0:
        _, mw_raw = stats.mannwhitneyu(y_t, y_c, alternative="two-sided")
        mw_p = float(mw_raw)

    return MetricTestResult(
        metric_name=metric_name,
        control_mean=round(disp_c, 4),
        treatment_mean=round(disp_t, 4),
        absolute_lift=round(diff, 4),
        relative_lift_pct=round(rel_pct, 2),
        ci_95_low=round(float(ci_low), 4),
        ci_95_high=round(float(ci_high), 4),
        p_value_welch=p_val,
        p_value_mannwhitney=mw_p,
        significant=bool(p_val < alpha),
    )


def delta_method_ratio_test(
    num_c: np.ndarray,
    den_c: np.ndarray,
    num_t: np.ndarray,
    den_t: np.ndarray,
) -> tuple[float, float, float, float]:
    """Cluster-safe Delta Method two-sample z-test for ratio metrics (e.g. returns/orders)."""
    def _ratio_var(num: np.ndarray, den: np.ndarray) -> tuple[float, float]:
        n = len(num)
        mean_n = float(np.mean(num))
        mean_d = float(np.mean(den))
        if n < 2 or abs(mean_d) <= 1e-12:
            return 0.0, 0.0
        r = mean_n / mean_d
        var_n = float(np.var(num, ddof=1))
        var_d = float(np.var(den, ddof=1))
        cov_nd = float(np.cov(num, den, ddof=1)[0, 1])
        var_r = max(0.0, (var_n + (r**2) * var_d - 2.0 * r * cov_nd) / (n * (mean_d**2)))
        return r, var_r

    r_c, v_c = _ratio_var(num_c, den_c)
    r_t, v_t = _ratio_var(num_t, den_t)
    diff = r_t - r_c
    se = np.sqrt(v_c + v_t)
    if se <= 1e-12:
        return r_c, r_t, diff, 1.0
    z = diff / se
    p_val = float(2.0 * (1.0 - stats.norm.cdf(abs(z))))
    return r_c, r_t, diff, p_val


def _benjamini_hochberg(p_values: Sequence[float]) -> List[float]:
    """Adjust p-values using Benjamini-Hochberg FDR."""
    m = len(p_values)
    if m == 0:
        return []
    order = np.argsort(p_values)
    ranked = np.array(p_values, dtype=float)[order]
    raw_adj = ranked * m / np.arange(1, m + 1)
    # Enforce monotonicity from largest to smallest
    adj_sorted = np.minimum.accumulate(raw_adj[::-1])[::-1]
    adj_sorted = np.clip(adj_sorted, 0.0, 1.0)
    out = np.empty(m, dtype=float)
    out[order] = adj_sorted
    return [float(x) for x in out]


def evaluate_experiment(
    df: pd.DataFrame,
    experiment_name: str,
    arm_col: str,
    control_arm: str,
    treatment_arm: str,
    primary_col: str,
    pre_col: Optional[str] = None,
    expected_ratios: Optional[Dict[str, float]] = None,
    guardrails: Optional[List[GuardrailSpec]] = None,
    segment_cols: Optional[List[str]] = None,
    winsorize_policy: Literal["auto", "standard_control_p99", "conditional_positive_p99", "none"] = "auto",
    mde_relative: float = 0.10,
    alpha: float = 0.05,
    srm_alpha: float = 0.001,
) -> ExperimentReport:
    """Run the full 6-Gate experimentation pipeline and return an auditable verdict."""
    # Gate 1: SRM on ALL arms configured (supports 2-arm and 3-arm tests like Hillstrom)
    obs_counts = df[arm_col].value_counts().to_dict()
    if expected_ratios is None:
        exp_ratios = {control_arm: 0.5, treatment_arm: 0.5}
        sub_df = df[df[arm_col].isin([control_arm, treatment_arm])].copy()
        srm_counts = {arm: int(obs_counts.get(arm, 0)) for arm in exp_ratios}
    else:
        exp_ratios = expected_ratios
        sub_df = df[df[arm_col].isin([control_arm, treatment_arm])].copy()
        srm_counts = {arm: int(obs_counts.get(arm, 0)) for arm in exp_ratios}

    srm_res = check_srm(srm_counts, exp_ratios, alpha=srm_alpha)
    ctrl_df = sub_df[sub_df[arm_col] == control_arm]
    trt_df = sub_df[sub_df[arm_col] == treatment_arm]

    y_c_raw = ctrl_df[primary_col].to_numpy(dtype=float)
    y_t_raw = trt_df[primary_col].to_numpy(dtype=float)

    power_res = check_power_and_mde(y_c_raw, len(y_t_raw), mde_relative=mde_relative, alpha=alpha)

    if not srm_res.passed:
        return ExperimentReport(
            experiment_name=experiment_name,
            verdict="INVALID_SRM",
            verdict_reasons=[f"SRM Gate failed (p={srm_res.p_value:.2e} < {srm_alpha}); telemetry/split invalid."],
            power=power_res,
            srm=srm_res,
            winsorization=WinsorizeResult(applied=False, policy="aborted_srm"),
            cuped=CUPEDResult(applied=False, reason="Aborted due to SRM", pearson_r=0.0, theta=0.0, variance_reduction_pct=0.0),
        )

    # Gate 2: Control-anchored Winsorization (symmetrically applied to continuous pre-covariate X)
    y_c_win, y_t_win, win_res = winsorize_control_anchored(y_c_raw, y_t_raw, policy=winsorize_policy)
    raw_primary = _welch_test(f"{primary_col}_raw", y_c_raw, y_t_raw, alpha=alpha)

    # Gate 3: Pooled CUPED (with symmetric Winsorization of heavy-tailed pre_col when Y is Winsorized)
    x_c = ctrl_df[pre_col].to_numpy(dtype=float) if pre_col and pre_col in sub_df.columns else None
    x_t = trt_df[pre_col].to_numpy(dtype=float) if pre_col and pre_col in sub_df.columns else None
    if win_res.applied and x_c is not None and x_t is not None:
        x_c, x_t, _ = winsorize_control_anchored(x_c, x_t, policy=winsorize_policy)
    y_c_cuped, y_t_cuped, cuped_res = apply_cuped(y_c_win, x_c, y_t_win, x_t)

    # Re-evaluate achieved power on the actual Winsorized/CUPED variance used for inference
    power_res = check_power_and_mde(y_c_cuped, len(y_t_cuped), mde_relative=mde_relative, alpha=alpha)

    final_primary = _welch_test(
        f"{primary_col}_cuped" if cuped_res.applied else f"{primary_col}_winsorized",
        y_c_cuped,
        y_t_cuped,
        raw_mean_c=float(np.mean(y_c_cuped)) if cuped_res.applied else float(np.mean(y_c_win)),
        raw_mean_t=float(np.mean(y_t_cuped)) if cuped_res.applied else float(np.mean(y_t_win)),
        alpha=alpha,
        include_mw=not cuped_res.applied,
    )

    # Gate 4: Guardrails (supports user-level & Delta Method ratio guardrails)
    guardrail_results: List[GuardrailResult] = []
    any_guardrail_breach = False
    for spec in guardrails or []:
        if spec.denominator_col:
            r_c, r_t, delta, g_p = delta_method_ratio_test(
                ctrl_df[spec.numerator_col].to_numpy(dtype=float),
                ctrl_df[spec.denominator_col].to_numpy(dtype=float),
                trt_df[spec.numerator_col].to_numpy(dtype=float),
                trt_df[spec.denominator_col].to_numpy(dtype=float),
            )
            is_ratio = True
        else:
            g_res = _welch_test(
                spec.name,
                ctrl_df[spec.numerator_col].to_numpy(dtype=float),
                trt_df[spec.numerator_col].to_numpy(dtype=float),
                alpha=alpha,
                include_mw=False,
            )
            r_c, r_t, delta, g_p = g_res.control_mean, g_res.treatment_mean, g_res.absolute_lift, g_res.p_value_welch
            is_ratio = False

        hybrid_limit = max(spec.abs_threshold, spec.rel_threshold_pct * abs(r_c))
        if spec.direction == "lower_is_worse":
            bad_dir = delta < -hybrid_limit
        else:
            bad_dir = delta > hybrid_limit

        breached = bool(bad_dir and g_p < alpha)
        if breached:
            any_guardrail_breach = True
        guardrail_results.append(
            GuardrailResult(
                metric_name=spec.name,
                is_ratio=is_ratio,
                control_value=round(r_c, 4),
                treatment_value=round(r_t, 4),
                delta=round(delta, 4),
                p_value=g_p,
                breached=breached,
                reason="Guardrail breached" if breached else "Within tolerance",
            )
        )

    # Gate 5: Simpson's Paradox + BH-FDR across segment slices
    slice_candidates: List[dict] = []
    total_n = len(sub_df)
    overall_trt_share = len(trt_df) / max(total_n, 1)
    overall_sign = 1 if final_primary.absolute_lift > 0 else (-1 if final_primary.absolute_lift < 0 else 0)

    # Attach Winsorized outcome to sub_df so Gate 5 evaluates slices on the same outlier-capped metric as Gate 3
    sub_df = sub_df.copy()
    win_col_vals = np.empty(len(sub_df), dtype=float)
    ctrl_mask = (sub_df[arm_col] == control_arm).to_numpy()
    trt_mask = (sub_df[arm_col] == treatment_arm).to_numpy()
    win_col_vals[ctrl_mask] = y_c_win
    win_col_vals[trt_mask] = y_t_win
    sub_df["_win_primary"] = win_col_vals

    for dim in segment_cols or []:
        if dim not in sub_df.columns:
            continue
        for seg_val, grp in sub_df.groupby(dim, dropna=False):
            share = len(grp) / max(total_n, 1)
            c_g = grp[grp[arm_col] == control_arm]
            t_g = grp[grp[arm_col] == treatment_arm]
            if share < 0.10 or len(c_g) < 30 or len(t_g) < 30:
                continue
            seg_res = _welch_test(
                f"{dim}={seg_val}",
                c_g["_win_primary"].to_numpy(dtype=float),
                t_g["_win_primary"].to_numpy(dtype=float),
                alpha=alpha,
                include_mw=False,
            )
            seg_sign = 1 if seg_res.absolute_lift > 0 else (-1 if seg_res.absolute_lift < 0 else 0)
            slice_candidates.append(
                {
                    "dimension": dim,
                    "segment": str(seg_val),
                    "share_pct": round(share * 100.0, 2),
                    "control_n": len(c_g),
                    "treatment_n": len(t_g),
                    "treatment_share_in_segment": round(len(t_g) / len(grp), 4),
                    "absolute_lift": seg_res.absolute_lift,
                    "p_value": seg_res.p_value_welch,
                    "seg_sign": seg_sign,
                }
            )

    fdr_q = _benjamini_hochberg([s["p_value"] for s in slice_candidates])
    segment_slices: List[SegmentSliceResult] = []
    simpson_warning = False
    for s, q_val in zip(slice_candidates, fdr_q):
        arm_skew = abs(s["treatment_share_in_segment"] - overall_trt_share)
        reverses = bool(overall_sign != 0 and s["seg_sign"] == -overall_sign and q_val < 0.10)
        if reverses and (arm_skew > 0.03 or final_primary.significant):
            simpson_warning = True
        segment_slices.append(
            SegmentSliceResult(
                dimension=s["dimension"],
                segment=s["segment"],
                share_pct=s["share_pct"],
                control_n=s["control_n"],
                treatment_n=s["treatment_n"],
                treatment_share_in_segment=s["treatment_share_in_segment"],
                absolute_lift=s["absolute_lift"],
                p_value=s["p_value"],
                q_value_fdr=round(q_val, 4),
                reverses_overall=reverses,
            )
        )

    # Final Verdict Matrix
    reasons: List[str] = []
    if any_guardrail_breach:
        verdict: VerdictType = "KILL"
        reasons.append("One or more safety guardrails significantly degraded.")
    elif final_primary.significant and final_primary.absolute_lift < 0:
        verdict = "KILL"
        reasons.append(f"Primary metric significantly harmed (lift={final_primary.absolute_lift:+.4f}, p={final_primary.p_value_welch:.4e}).")
    elif not final_primary.significant:
        verdict = "HOLD"
        reasons.append(f"Primary metric not statistically significant at alpha={alpha} (p={final_primary.p_value_welch:.4f}).")
    elif power_res.is_underpowered and (final_primary.p_value_welch >= 0.001 or power_res.observed_n_control < 500):
        verdict = "HOLD"
        reasons.append(f"Experiment underpowered (N_ctrl={power_res.observed_n_control} < req={power_res.required_n_per_arm}); beware Type-M Winner's Curse.")
    elif simpson_warning:
        verdict = "HOLD"
        reasons.append("Simpson's Paradox warning: >=1 major segment significantly reverses overall lift.")
    else:
        verdict = "SHIP"
        reasons.append(
            f"All 6 gates passed (lift={final_primary.absolute_lift:+.4f}, {final_primary.relative_lift_pct:+.2f}%, p={final_primary.p_value_welch:.4e})."
        )

    return ExperimentReport(
        experiment_name=experiment_name,
        verdict=verdict,
        verdict_reasons=reasons,
        power=power_res,
        srm=srm_res,
        winsorization=win_res,
        cuped=cuped_res,
        raw_primary=raw_primary,
        final_primary=final_primary,
        guardrails=guardrail_results,
        simpson_warning=simpson_warning,
        segment_slices=segment_slices,
    )
