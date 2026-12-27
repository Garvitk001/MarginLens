"""Phase 5 Verification Suite: Mix-Shift Reconciliation, AI Entity-Value Grounding, and FastAPI Endpoints."""

import pandas as pd
from fastapi.testclient import TestClient

from apps.api.main import app
from marginlens.root_cause.ai_brief import ExecutiveBrief, generate_verified_brief, verify_brief_grounding
from marginlens.root_cause.mix_shift import analyze_warehouse_mix_shift, decompose_kpi_mix_shift


client = TestClient(app)


def test_mix_shift_zero_denominator_reconciliation():
    """Verify exact Rate + Mix + Interaction reconciliation when segments appear or disappear (D0=0, D1=0)."""
    df_prev = pd.DataFrame(
        [
            {"segment": "ExistingCore", "num": 400.0, "den": 2000.0},
            {"segment": "Discontinued", "num": 50.0, "den": 500.0},
        ]
    )
    df_curr = pd.DataFrame(
        [
            {"segment": "ExistingCore", "num": 360.0, "den": 2400.0},
            {"segment": "NewLaunch", "num": 180.0, "den": 600.0},
        ]
    )
    report = decompose_kpi_mix_shift(
        df_prev=df_prev,
        df_curr=df_curr,
        dimension_col="segment",
        numerator_col="num",
        denominator_col="den",
        dataset_id="thelook",
        kpi_name="Unit Test CM2 (%)",
        period_prev="2023-11-01",
        period_curr="2023-12-01",
    )
    assert abs(report.reconciliation_error_bps) < 1e-4
    assert report.prev_kpi_pct == 18.0
    assert report.curr_kpi_pct == 18.0
    assert abs(report.total_delta_bps) < 1e-4


def test_ai_brief_verifier_catches_hallucination_range_swap_excuse_and_hash():
    """Adversarial verifier suite: rejects invented numbers, range dashes, entity swaps, excuses, and bad filter_hash."""
    report = analyze_warehouse_mix_shift(
        dataset_id="thelook",
        dimension="category",
        kpi_mode="cm2_settled",
    )
    valid_brief = generate_verified_brief(report, use_llm=False)
    ok, notes = verify_brief_grounding(valid_brief, report)
    assert ok, f"Valid brief failed: {notes}"
    assert valid_brief.filter_hash == report.filter_hash

    # 1. Invented numeric hallucination
    bad_num = ExecutiveBrief(**valid_brief.model_dump())
    bad_num.executive_summary[0] = "CM2 dropped by -99.87% due to shipping spikes."
    ok_num, notes_num = verify_brief_grounding(bad_num, report)
    assert not ok_num
    assert any("Unverified number" in n for n in notes_num)

    # 2. Range-expression loophole attack (e.g. '3.63-99.87%')
    bad_range = ExecutiveBrief(**valid_brief.model_dump())
    bad_range.executive_summary[0] = "CM2 ranged across 3.63-99.87% during the month."
    ok_range, notes_range = verify_brief_grounding(bad_range, report)
    assert not ok_range
    assert any("Unverified number" in n for n in notes_range)

    # 3. Entity-value swap (attach segment[1]'s bps to segment[0]'s name)
    if len(report.all_segments) >= 2:
        seg_a = report.all_segments[0]
        seg_b = report.all_segments[1]
        if abs(seg_a.total_effect_bps - seg_b.total_effect_bps) > 0.5:
            bad_swap = ExecutiveBrief(**valid_brief.model_dump())
            bad_swap.top_drivers_narrative[0] = (
                f"{seg_a.segment}: {seg_b.total_effect_bps:+.2f} bps impact observed."
            )
            ok_swap, notes_swap = verify_brief_grounding(bad_swap, report)
            assert not ok_swap
            assert any("Entity-number mismatch" in n for n in notes_swap)

    # 4. Banned external excuse
    bad_excuse = ExecutiveBrief(**valid_brief.model_dump())
    bad_excuse.recommended_actions[0] = (
        f"Wait out the regional snowstorm before adjusting {report.all_segments[0].segment}."
    )
    ok_excuse, notes_excuse = verify_brief_grounding(bad_excuse, report)
    assert not ok_excuse
    assert any("Ungrounded external excuse" in n for n in notes_excuse)

    # 5. Stale filter_hash mismatch
    bad_hash = ExecutiveBrief(**valid_brief.model_dump())
    bad_hash.filter_hash = "deadbeef0000"
    ok_hash, notes_hash = verify_brief_grounding(bad_hash, report)
    assert not ok_hash
    assert any("Filter hash mismatch" in n for n in notes_hash)


def test_fastapi_endpoints_reconcile_to_reference_kpis():
    """Verify live FastAPI endpoints match exact verified DuckDB/Phase 2-4 KPIs and reject invalid inputs."""
    r_root = client.get("/")
    assert r_root.status_code == 200
    assert r_root.json()["health"] == "/api/health"

    r_fav = client.get("/favicon.ico")
    assert r_fav.status_code == 204

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["mode"] == "LIVE_API"

    # Baseline + 10% discount What-If exact match to reference_kpis.json
    r_ov = client.get("/api/overview", params={"mode": "settled", "discount_pct": 10.0})
    assert r_ov.status_code == 200
    ov = r_ov.json()
    assert ov["kpis"]["settled_gmv_usd"] == 3813090.48
    assert ov["kpis"]["settled_cm2_usd"] == 200629.70
    assert ov["kpis"]["settled_cm2_pct"] == 5.26
    assert ov["kpis"]["consolidation_savings_usd"] == 152827.01
    assert ov["what_if"]["simulated_cm2_usd"] == -70948.67

    # High shipping relief ($10/item) globally is under ~$10.99/item avg settled freight
    r_cap = client.get("/api/overview", params={"mode": "settled", "shipping_relief_per_item_usd": 10.0})
    assert r_cap.status_code == 200
    cap_ov = r_cap.json()
    assert cap_ov["what_if"]["shipping_cap_hit"] is False
    assert cap_ov["what_if"]["delta_vs_baseline_usd"] <= cap_ov["kpis"]["settled_shipping_usd"] + 0.02

    # Service-layer cap ($15/item > ~$10.99 avg settled freight) must flag shipping_cap_hit=True and cap relief at settled_shipping_usd
    from apps.api.services import get_overview_payload
    svc_cap = get_overview_payload(mode="settled", shipping_relief_per_item_usd=15.0)
    assert svc_cap["what_if"]["shipping_cap_hit"] is True
    assert abs(svc_cap["what_if"]["delta_vs_baseline_usd"] - svc_cap["kpis"]["settled_shipping_usd"]) <= 0.02

    # On Socks, verify relief never exceeds settled_shipping_usd
    r_socks = client.get("/api/overview", params={"mode": "settled", "category": "Socks", "shipping_relief_per_item_usd": 10.0})
    assert r_socks.status_code == 200
    socks_ov = r_socks.json()
    expected_relief = min(socks_ov["kpis"]["settled_shipping_usd"], 10.0 * socks_ov["kpis"]["settled_items"])
    assert abs(socks_ov["what_if"]["delta_vs_baseline_usd"] - expected_relief) <= 0.02

    # Sparse empty cross-filter must NOT leak global consolidation savings
    r_empty = client.get(
        "/api/overview",
        params={"mode": "settled", "dc_name": "Port Authority NY/NJ", "category": "Clothing Sets"},
    )
    assert r_empty.status_code == 200
    assert r_empty.json()["kpis"]["settled_items"] == 0
    assert r_empty.json()["kpis"]["consolidation_savings_usd"] == 0.0

    # Funnel & Cohorts
    r_fc = client.get("/api/funnel-cohorts")
    assert r_fc.status_code == 200
    fc = r_fc.json()
    assert fc["rees46_funnel"]["summary"]["total_sessions"] == 667503
    assert fc["rees46_funnel"]["summary"]["view_to_cart_pct"] == 3.60

    # Olist Brazil Logistics
    r_ol = client.get("/api/olist-logistics")
    assert r_ol.status_code == 200
    ol = r_ol.json()
    assert ol["summary"]["freight_pct_of_gmv"] == 16.66
    assert ol["summary"]["late_low_review_pct"] == 61.32

    # Live A/B Simulator across all 3 scenarios + SRM injection
    for scenario in ("hillstrom_mens", "hillstrom_womens", "uci_yr1_yr2"):
        r_ok = client.post(
            "/api/experiments/simulate",
            json={
                "scenario": scenario,
                "mde_relative": 0.25,
                "winsorize_policy": "standard_control_p99",
                "srm_drop_treatment_pct": 0.0,
            },
        )
        assert r_ok.status_code == 200, r_ok.text
        assert r_ok.json()["srm"]["passed"] is True

        r_skew = client.post(
            "/api/experiments/simulate",
            json={
                "scenario": scenario,
                "mde_relative": 0.25,
                "winsorize_policy": "standard_control_p99",
                "srm_drop_treatment_pct": 10.0,
            },
        )
        assert r_skew.status_code == 200
        assert r_skew.json()["verdict"] == "INVALID_SRM"
        assert r_skew.json()["srm"]["passed"] is False

    # Live Root-Cause + Brief with filter_hash parity
    r_rc = client.post(
        "/api/root-cause/brief",
        json={
            "dataset_id": "olist",
            "dimension": "distance_band",
            "kpi_mode": "olist_freight_pct",
            "use_llm": False,
        },
    )
    assert r_rc.status_code == 200
    rc = r_rc.json()
    assert rc["brief"]["verification_passed"] is True
    assert rc["brief"]["filter_hash"] == rc["report"]["filter_hash"]
    assert abs(rc["report"]["reconciliation_error_bps"]) < 1e-4

    # Mismatched dataset/kpi_mode and invalid Olist dimension must return 400
    r_bad_kpi = client.post(
        "/api/root-cause/brief",
        json={"dataset_id": "olist", "dimension": "distance_band", "kpi_mode": "cm2_settled"},
    )
    assert r_bad_kpi.status_code == 400

    r_bad_dim = client.post(
        "/api/root-cause/brief",
        json={"dataset_id": "olist", "dimension": "category", "kpi_mode": "olist_freight_pct"},
    )
    assert r_bad_dim.status_code == 400

    # Filtering by the same dimension being sliced must return 400 instead of silently dropping
    r_same_dim = client.post(
        "/api/root-cause/brief",
        json={"dataset_id": "thelook", "dimension": "category", "kpi_mode": "cm2_settled", "category": "Outerwear"},
    )
    assert r_same_dim.status_code == 400

    # Backward or equal period comparison must return 400
    r_bad_period = client.post(
        "/api/root-cause/brief",
        json={
            "dataset_id": "thelook",
            "dimension": "category",
            "kpi_mode": "cm2_settled",
            "period_prev": "2023-12-01",
            "period_curr": "2023-10-01",
        },
    )
    assert r_bad_period.status_code == 400
