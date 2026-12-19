"""Ground-truth and adversarial tests for Phase 4 A/B Testing & Causal Uplift."""

import numpy as np
import pandas as pd
import pytest

from marginlens.config import PROJECT_ROOT
from marginlens.experimentation.ab_engine import GuardrailSpec, apply_cuped, check_srm, evaluate_experiment
from marginlens.uplift.uplift_engine import (
    FeatureLeakageError,
    PositivityViolationError,
    run_uplift_benchmark,
    validate_pretreatment_features,
)


def test_srm_catches_52_48_skew_and_passes_balanced_3arm():
    bad = check_srm({"control": 10400, "treatment": 9600}, {"control": 0.5, "treatment": 0.5})
    assert bad.passed is False
    assert bad.p_value < 0.001

    good_3arm = check_srm(
        {"No E-Mail": 21306, "Mens E-Mail": 21307, "Womens E-Mail": 21387},
        {"No E-Mail": 1 / 3, "Mens E-Mail": 1 / 3, "Womens E-Mail": 1 / 3},
    )
    assert good_3arm.passed is True


def test_cuped_unbiasedness_and_variance_reduction():
    rng = np.random.default_rng(123)
    n = 10_000
    x_c = rng.normal(50.0, 20.0, n)
    x_t = rng.normal(50.0, 20.0, n)
    y_c = 10.0 + 0.85 * x_c + rng.normal(0.0, 6.0, n)
    y_t = 10.0 + 0.85 * x_t + 1.50 + rng.normal(0.0, 6.0, n)

    adj_c, adj_t, res = apply_cuped(y_c, x_c, y_t, x_t)
    assert res.applied is True
    assert res.variance_reduction_pct > 70.0
    estimated_lift = float(np.mean(adj_t) - np.mean(adj_c))
    assert abs(estimated_lift - 1.50) < 0.25


def test_simpsons_paradox_downgrades_ship_to_hold():
    rng = np.random.default_rng(7)
    # Segment A (Mobile): Treatment receives 80% of traffic, lower baseline (5.0), true effect -1.0
    # Segment B (Desktop): Treatment receives 20% of traffic, higher baseline (20.0), true effect -1.0
    #Wait: reverse allocation so Treatment gets mostly high-baseline Desktop (80%) while Control gets Mobile (20%) -> overall lift looks POSITIVE despite BOTH segments being NEGATIVE!
    rows = []
    # Mobile: Control n=1600, Treatment n=400 -> base=5.0, lift=-1.2
    for _ in range(1600):
        rows.append(("control", "mobile", 5.0 + rng.normal(0, 1.0)))
    for _ in range(400):
        rows.append(("treatment", "mobile", 3.8 + rng.normal(0, 1.0)))
    # Desktop: Control n=400, Treatment n=1600 -> base=20.0, lift=-1.2
    for _ in range(400):
        rows.append(("control", "desktop", 20.0 + rng.normal(0, 1.0)))
    for _ in range(1600):
        rows.append(("treatment", "desktop", 18.8 + rng.normal(0, 1.0)))

    df = pd.DataFrame(rows, columns=["arm", "device", "spend"])
    rep = evaluate_experiment(
        df=df,
        experiment_name="Simpson Paradox Adversarial Test",
        arm_col="arm",
        control_arm="control",
        treatment_arm="treatment",
        primary_col="spend",
        segment_cols=["device"],
        winsorize_policy="none",
    )
    assert rep.final_primary is not None and rep.final_primary.absolute_lift > 0
    assert rep.simpson_warning is True
    assert rep.verdict == "HOLD"


def test_delta_method_guardrail_triggers_kill_even_when_primary_wins():
    rng = np.random.default_rng(99)
    n = 3000
    df = pd.DataFrame(
        {
            "arm": ["control"] * n + ["treatment"] * n,
            "revenue": np.concatenate([rng.normal(20.0, 4.0, n), rng.normal(23.0, 4.0, n)]),
            "orders": np.concatenate([rng.integers(1, 4, n), rng.integers(1, 4, n)]),
        }
    )
    # Treatment increases return rate drastically (4% -> 18%)
    df["returns"] = rng.binomial(
        n=df["orders"],
        p=np.where(df["arm"] == "treatment", 0.18, 0.04),
    )
    rep = evaluate_experiment(
        df=df,
        experiment_name="Guardrail Veto Test",
        arm_col="arm",
        control_arm="control",
        treatment_arm="treatment",
        primary_col="revenue",
        guardrails=[
            GuardrailSpec(
                name="return_rate",
                numerator_col="returns",
                denominator_col="orders",
                direction="higher_is_worse",
                abs_threshold=0.02,
            )
        ],
        winsorize_policy="none",
    )
    assert rep.final_primary is not None and rep.final_primary.significant is True
    assert rep.guardrails[0].breached is True
    assert rep.verdict == "KILL"


def test_uplift_blocks_leakage_and_positivity_violations():
    rng = np.random.default_rng(11)
    n = 1000
    X_bad = pd.DataFrame({"spend": rng.normal(10, 2, n), "age": rng.integers(20, 60, n)})
    t = rng.binomial(1, 0.5, n)
    y = rng.normal(10, 2, n)
    with pytest.raises(FeatureLeakageError):
        validate_pretreatment_features(X_bad, t, y)

    # Severe observational confounding: only score > 0 gets treated (positivity failure)
    score = rng.normal(0, 1, n)
    X_conf = pd.DataFrame({"score": score, "noise": rng.normal(0, 1, n)})
    t_conf = (score > 0.0).astype(int)
    with pytest.raises(PositivityViolationError):
        run_uplift_benchmark(X_conf, t_conf, y, dataset_name="Confounded Test")


def test_phase4_real_benchmarks_artifacts_and_placebo():
    import json

    ab_file = PROJECT_ROOT / "data" / "marts" / "phase4_ab_benchmarks.json"
    up_file = PROJECT_ROOT / "data" / "marts" / "phase4_uplift_benchmarks.json"
    assert ab_file.exists() and up_file.exists()

    ab_data = json.loads(ab_file.read_text(encoding="utf-8"))
    up_data = json.loads(up_file.read_text(encoding="utf-8"))

    # Hillstrom Mens E-Mail should pass 3-arm SRM & SHIP with positive lift
    hill_mens = ab_data[0]
    assert hill_mens["srm"]["passed"] is True
    assert hill_mens["verdict"] == "SHIP"
    assert hill_mens["winsorization"]["policy"] == "conditional_positive_p99"

    # UCI Yr1->Yr2 real repeat buyers should show strong CUPED variance reduction (>50%)
    uci_cuped = ab_data[3]
    assert uci_cuped["cuped"]["applied"] is True
    assert uci_cuped["cuped"]["variance_reduction_pct"] > 50.0

    # All real uplift benchmarks must pass Placebo A/A refutation and avoid outcome-leaked buckets
    for u in up_data:
        assert u["placebo_passed"] is True
        assert u["outcome_unit"] == "usd"
        if not u["heterogeneity_detected"]:
            assert u["incremental_gain_vs_blanket"] == 0.0
        by_b = {b["bucket"]: b for b in u["buckets"]}
        if "Lost Causes" in by_b:
            assert by_b["Lost Causes"]["observed_treatment_mean"] > 0.0
        if "Sure Things" in by_b and "Criteo" in u["dataset_name"]:
            assert by_b["Sure Things"]["observed_control_mean"] < 25.0
