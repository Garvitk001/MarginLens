"""Causal Uplift Modeling Engine: 5-Fold T-Learner & DR-Learner, Qini/AUUC, Margin ROI, and Placebo Refutation."""

from typing import Dict, List, Literal, Tuple
import lightgbm as lgb
import numpy as np
import pandas as pd
from pydantic import BaseModel, Field
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold
from sklearn.preprocessing import StandardScaler


FORBIDDEN_LEAKAGE_COLS = {
    "spend",
    "visit",
    "conversion",
    "exposure",
    "treatment",
    "returned",
    "cm2_settled",
    "post_spend",
}


class FeatureLeakageError(ValueError):
    """Raised when post-treatment outcomes or near-deterministic leakage enter model features."""


class PositivityViolationError(ValueError):
    """Raised when propensity overlap fails (<5% or >95% clipped mass exceeds tolerance)."""


class UpliftBucketSummary(BaseModel):
    bucket: str
    users: int
    share_pct: float
    mean_predicted_cate: float
    observed_control_mean: float
    observed_treatment_mean: float
    observed_uplift: float


class DecileROIPoint(BaseModel):
    decile_pct: int
    targeted_users: int
    qini_incremental_value: float
    targeted_net_margin: float
    blanket_net_margin: float


class UpliftBenchmarkReport(BaseModel):
    dataset_name: str
    model_type: Literal["t_learner", "dr_learner"]
    outcome_unit: Literal["usd", "pp"] = "usd"
    n_users: int
    treatment_rate_pct: float
    positivity_overlap_pct: float
    qini_auuc: float
    placebo_refit_auuc: float
    placebo_null_std: float
    signal_to_noise_z: float
    placebo_passed: bool
    heterogeneity_detected: bool
    contact_cost_per_user: float
    optimal_target_pct: int
    optimal_net_margin: float
    blanket_net_margin: float
    incremental_gain_vs_blanket: float
    buckets: List[UpliftBucketSummary] = Field(default_factory=list)
    qini_curve: List[DecileROIPoint] = Field(default_factory=list)


def validate_pretreatment_features(
    X: pd.DataFrame,
    t: np.ndarray,
    y: np.ndarray,
) -> None:
    """Block known post-treatment columns and statistical target leakage before model fitting."""
    bad_names = [c for c in X.columns if c.lower() in FORBIDDEN_LEAKAGE_COLS or c.lower().startswith("post_")]
    if bad_names:
        raise FeatureLeakageError(f"Post-treatment columns forbidden in X: {bad_names}")

    for col in X.columns:
        vals = X[col].to_numpy(dtype=float)
        if np.std(vals) <= 1e-12:
            continue
        if abs(np.corrcoef(vals, y)[0, 1]) > 0.95 or abs(np.corrcoef(vals, t)[0, 1]) > 0.95:
            raise FeatureLeakageError(f"Suspicious near-deterministic leakage (|r|>0.95) in feature '{col}'.")


def check_positivity_overlap(
    X: pd.DataFrame,
    t: np.ndarray,
    n_splits: int = 5,
    seed: int = 42,
) -> Tuple[np.ndarray, float]:
    """Estimate out-of-fold propensity scores P(T=1|X) and check positivity overlap in [0.05, 0.95]."""
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    e_hat = np.zeros(len(t), dtype=float)
    X_vals = X.to_numpy(dtype=float)

    for train_idx, val_idx in skf.split(X_vals, t):
        scaler = StandardScaler()
        X_tr = scaler.fit_transform(X_vals[train_idx])
        X_va = scaler.transform(X_vals[val_idx])
        clf = LogisticRegression(max_iter=500)
        clf.fit(X_tr, t[train_idx])
        e_hat[val_idx] = clf.predict_proba(X_va)[:, 1]

    overlap_pct = float(np.mean((e_hat >= 0.05) & (e_hat <= 0.95)) * 100.0)
    return np.clip(e_hat, 0.05, 0.95), round(overlap_pct, 2)


def _fit_lgb_regressor(X: np.ndarray, y: np.ndarray, seed: int) -> lgb.LGBMRegressor:
    model = lgb.LGBMRegressor(
        n_estimators=120,
        learning_rate=0.05,
        max_depth=4,
        num_leaves=15,
        min_child_samples=80,
        subsample=0.8,
        colsample_bytree=0.8,
        reg_alpha=1.0,
        reg_lambda=5.0,
        random_state=seed,
        n_jobs=-1,
        verbose=-1,
    )
    model.fit(X, y)
    return model


def predict_oof_cate(
    X: pd.DataFrame,
    t: np.ndarray,
    y: np.ndarray,
    e_hat: np.ndarray,
    model_type: Literal["t_learner", "dr_learner"] = "dr_learner",
    n_splits: int = 5,
    seed: int = 42,
) -> Tuple[np.ndarray, np.ndarray]:
    """Estimate out-of-fold CATE and baseline E[Y|T=0,X] via 5-fold cross-fitting."""
    X_vals = X.to_numpy(dtype=float)
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    cate = np.zeros(len(y), dtype=float)
    mu0_oof = np.zeros(len(y), dtype=float)

    for fold_idx, (tr_idx, va_idx) in enumerate(skf.split(X_vals, t)):
        X_tr, t_tr, y_tr = X_vals[tr_idx], t[tr_idx], y[tr_idx]
        X_va = X_vals[va_idx]

        if model_type == "t_learner":
            m1 = _fit_lgb_regressor(X_tr[t_tr == 1], y_tr[t_tr == 1], seed=seed + fold_idx)
            m0 = _fit_lgb_regressor(X_tr[t_tr == 0], y_tr[t_tr == 0], seed=seed + fold_idx + 100)
            mu0_va = m0.predict(X_va)
            mu0_oof[va_idx] = mu0_va
            cate[va_idx] = m1.predict(X_va) - mu0_va
        else:
            # Strict inner 2-fold cross-fitting inside training fold to avoid in-sample nuisance leakage
            inner_skf = StratifiedKFold(n_splits=2, shuffle=True, random_state=seed + fold_idx)
            mu1_tr_oof = np.zeros(len(tr_idx), dtype=float)
            mu0_tr_oof = np.zeros(len(tr_idx), dtype=float)
            for in_idx, (in_tr, in_va) in enumerate(inner_skf.split(X_tr, t_tr)):
                m1_in = _fit_lgb_regressor(
                    X_tr[in_tr][t_tr[in_tr] == 1], y_tr[in_tr][t_tr[in_tr] == 1], seed=seed + fold_idx * 10 + in_idx
                )
                m0_in = _fit_lgb_regressor(
                    X_tr[in_tr][t_tr[in_tr] == 0], y_tr[in_tr][t_tr[in_tr] == 0], seed=seed + fold_idx * 10 + in_idx + 50
                )
                mu1_tr_oof[in_va] = m1_in.predict(X_tr[in_va])
                mu0_tr_oof[in_va] = m0_in.predict(X_tr[in_va])

            m0_outer = _fit_lgb_regressor(X_tr[t_tr == 0], y_tr[t_tr == 0], seed=seed + fold_idx + 150)
            mu0_oof[va_idx] = m0_outer.predict(X_va)

            e_tr = e_hat[tr_idx]
            psi_dr = (
                (mu1_tr_oof - mu0_tr_oof)
                + (t_tr * (y_tr - mu1_tr_oof) / e_tr)
                - ((1.0 - t_tr) * (y_tr - mu0_tr_oof) / (1.0 - e_tr))
            )
            # Winsorize DR pseudo-outcomes at [1st, 99th] percentiles to prevent inverse-propensity variance spikes
            psi_lo, psi_hi = np.quantile(psi_dr, [0.01, 0.99])
            psi_dr = np.clip(psi_dr, psi_lo, psi_hi)
            dr_model = _fit_lgb_regressor(X_tr, psi_dr, seed=seed + fold_idx + 200)
            cate[va_idx] = dr_model.predict(X_va)

    return cate, mu0_oof


def compute_qini_and_roi(
    y: np.ndarray,
    t: np.ndarray,
    cate: np.ndarray,
    contact_cost: float = 0.05,
    seed: int = 42,
) -> Tuple[float, List[DecileROIPoint], int, float, float]:
    """Compute Radcliffe global-ratio Qini AUUC & incremental net margin ROI with randomized tie-breaking."""
    n = len(y)
    rng = np.random.default_rng(seed)
    perm = rng.permutation(n)
    y_s = y[perm]
    t_s = t[perm]
    c_s = cate[perm]

    order = np.argsort(-c_s, kind="mergesort")
    y_ord = y_s[order]
    t_ord = t_s[order]

    total_t = float(np.sum(t_ord == 1))
    total_c = float(np.sum(t_ord == 0))
    ratio_tc = total_t / max(total_c, 1.0)

    cum_y_t = np.cumsum(y_ord * (t_ord == 1))
    cum_y_c = np.cumsum(y_ord * (t_ord == 0))

    # Standard Radcliffe (2007) Qini curve scaled cleanly to total population N
    qini_curve_vals = (cum_y_t - cum_y_c * ratio_tc) * (n / max(total_t, 1.0))
    per_user_qini = (cum_y_t - cum_y_c * ratio_tc) / max(total_t, 1.0)

    total_inc_end = float(qini_curve_vals[-1])
    x_frac = np.arange(1, n + 1) / n
    random_line_per_user = float(per_user_qini[-1]) * x_frac
    auuc = float(np.mean(per_user_qini - random_line_per_user))

    blanket_net_margin = float(total_inc_end - n * contact_cost)
    deciles: List[DecileROIPoint] = []
    best_pct = 0
    best_margin = 0.0  # targeting 0% yields $0.00 incremental net margin

    for pct in range(10, 101, 10):
        idx = min(n - 1, int(np.floor(n * pct / 100.0)) - 1)
        inc_val = float(qini_curve_vals[idx])
        targeted_n = idx + 1
        net_margin = inc_val - targeted_n * contact_cost
        if net_margin > best_margin:
            best_margin = net_margin
            best_pct = pct
        deciles.append(
            DecileROIPoint(
                decile_pct=pct,
                targeted_users=targeted_n,
                qini_incremental_value=round(inc_val, 2),
                targeted_net_margin=round(net_margin, 2),
                blanket_net_margin=round(blanket_net_margin, 2),
            )
        )

    return round(auuc, 6), deciles, best_pct, round(best_margin, 2), round(blanket_net_margin, 2)


def _assign_uplift_buckets(
    y: np.ndarray,
    t: np.ndarray,
    cate: np.ndarray,
    mu0_oof: np.ndarray,
    contact_cost: float,
) -> List[UpliftBucketSummary]:
    """Segment users strictly from OOF predicted (CATE, baseline mu0_oof) with zero outcome leakage."""
    high_thresh = max(contact_cost, float(np.quantile(cate, 0.70)))
    neg_thresh = min(-1e-6, float(np.quantile(cate, 0.15)))
    high_baseline_thresh = float(np.quantile(mu0_oof, 0.75))

    labels = np.where(
        cate >= high_thresh,
        "Persuadables",
        np.where(
            cate <= neg_thresh,
            "Sleeping Dogs",
            np.where(mu0_oof >= high_baseline_thresh, "Sure Things", "Lost Causes"),
        ),
    )

    summaries: List[UpliftBucketSummary] = []
    n = len(y)
    for b_name in ("Persuadables", "Sure Things", "Lost Causes", "Sleeping Dogs"):
        mask = labels == b_name
        cnt = int(np.sum(mask))
        if cnt == 0:
            continue
        c_mask = mask & (t == 0)
        t_mask = mask & (t == 1)
        c_mean = float(np.mean(y[c_mask])) if np.any(c_mask) else 0.0
        t_mean = float(np.mean(y[t_mask])) if np.any(t_mask) else 0.0
        summaries.append(
            UpliftBucketSummary(
                bucket=b_name,
                users=cnt,
                share_pct=round(100.0 * cnt / n, 2),
                mean_predicted_cate=round(float(np.mean(cate[mask])), 4),
                observed_control_mean=round(c_mean, 4),
                observed_treatment_mean=round(t_mean, 4),
                observed_uplift=round(t_mean - c_mean, 4),
            )
        )
    return summaries


def run_uplift_benchmark(
    X: pd.DataFrame,
    t: np.ndarray,
    y: np.ndarray,
    dataset_name: str,
    model_type: Literal["t_learner", "dr_learner"] = "dr_learner",
    contact_cost: float = 0.05,
    seed: int = 42,
) -> UpliftBenchmarkReport:
    """Run full uplift pipeline + positivity check + shuffled-T Placebo A/A refutation test."""
    t_arr = np.asarray(t, dtype=int)
    y_arr = np.asarray(y, dtype=float)
    validate_pretreatment_features(X, t_arr, y_arr)

    e_hat, overlap_pct = check_positivity_overlap(X, t_arr, seed=seed)
    if overlap_pct < 80.0:
        raise PositivityViolationError(
            f"Positivity overlap only {overlap_pct:.1f}% (<80%): observational confounding too severe."
        )

    cate, mu0_oof = predict_oof_cate(X, t_arr, y_arr, e_hat, model_type=model_type, seed=seed)
    auuc, deciles, best_pct, best_margin, blanket_margin = compute_qini_and_roi(
        y_arr, t_arr, cate, contact_cost=contact_cost, seed=seed
    )

    # Mandatory Placebo A/A Refutation + Null-Band Calibration:
    # 1) Exact permutation null std under H0: T ⊥ (X, Y) preserving outcome heteroscedasticity along cate
    null_auucs = []
    for k in range(25):
        null_rng = np.random.default_rng(seed + 500 + k)
        null_auuc, *_ = compute_qini_and_roi(
            y_arr, null_rng.permutation(t_arr), cate, contact_cost=contact_cost, seed=seed + k
        )
        null_auucs.append(null_auuc)
    null_std = max(float(np.std(null_auucs, ddof=1)), 1e-6)

    # 2) Full refit on shuffled treatment to verify zero target/feature leakage
    rng = np.random.default_rng(seed + 999)
    t_placebo = rng.permutation(t_arr)
    e_placebo = np.full(len(t_placebo), float(np.mean(t_placebo)), dtype=float)
    cate_placebo, _ = predict_oof_cate(X, t_placebo, y_arr, e_placebo, model_type=model_type, seed=seed + 7)
    placebo_refit_auuc, *_ = compute_qini_and_roi(y_arr, t_placebo, cate_placebo, contact_cost=contact_cost, seed=seed)

    # Refit placebo must sit inside random null noise (|z| <= 2.5) and well below strong real signal
    placebo_z = abs(placebo_refit_auuc) / null_std
    placebo_passed = bool(placebo_z <= 2.5)
    signal_z = float(auuc / null_std)
    heterogeneity_detected = bool(signal_z >= 2.0)
    buckets = _assign_uplift_buckets(y_arr, t_arr, cate, mu0_oof=mu0_oof, contact_cost=contact_cost)

    # Guard against overfitting noise: if model signal fails 2-sigma vs random permutation, do not claim sub-population optimization gains
    if not heterogeneity_detected:
        best_pct = 100 if blanket_margin >= 0 else 0
        best_margin = blanket_margin if blanket_margin >= 0 else 0.0

    outcome_unit: Literal["usd", "pp"] = (
        "usd" if ("$" in dataset_name or "spend" in dataset_name.lower() or "value" in dataset_name.lower()) else "pp"
    )

    return UpliftBenchmarkReport(
        dataset_name=dataset_name,
        model_type=model_type,
        outcome_unit=outcome_unit,
        n_users=len(y_arr),
        treatment_rate_pct=round(float(np.mean(t_arr) * 100.0), 2),
        positivity_overlap_pct=overlap_pct,
        qini_auuc=auuc,
        placebo_refit_auuc=placebo_refit_auuc,
        placebo_null_std=round(null_std, 6),
        signal_to_noise_z=round(signal_z, 2),
        placebo_passed=placebo_passed,
        heterogeneity_detected=heterogeneity_detected,
        contact_cost_per_user=contact_cost,
        optimal_target_pct=best_pct,
        optimal_net_margin=best_margin,
        blanket_net_margin=blanket_margin,
        incremental_gain_vs_blanket=round(best_margin - blanket_margin, 2),
        buckets=buckets,
        qini_curve=deciles,
    )
