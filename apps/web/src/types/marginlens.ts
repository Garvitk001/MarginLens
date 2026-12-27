export type EconomicsMode = "settled" | "proxy" | "stress";
export type DataProvenanceMode = "LIVE_API" | "STATIC_SNAPSHOT";

export interface WaterfallStep {
  step: string;
  value_usd: number;
  type: "total" | "leak" | "cost" | "modeled_cost" | string;
  provenance: string;
}

export interface MonthlyTrendRow {
  order_month: string;
  is_full_month: boolean;
  settled_gmv_usd: number;
  settled_cm2_usd: number;
  settled_cm2_pct: number;
  proxy_gmv_usd: number;
  proxy_cm2_pct: number;
}

export interface ReturnParetoRow {
  dc_name: string;
  category: string;
  settled_items: number;
  returned_items: number;
  return_rate_pct: number;
  returned_gmv_usd: number;
  direct_return_writeoff_usd: number;
  net_settled_cm2_usd: number;
}

export interface SplitDcRow {
  split_dc_count: number;
  is_multi_item_order: boolean;
  settled_orders: number;
  settled_items: number;
  avg_items_per_order: number;
  settled_gmv_usd: number;
  avg_outbound_ship_per_order_usd: number;
  avg_outbound_ship_per_item_usd: number;
  settled_shipping_usd: number;
  settled_cm2_usd: number;
  consolidation_savings_potential_usd: number;
}

export interface ShippingThresholdRow {
  free_ship_threshold_usd: number;
  abandon_rate: number;
  settled_orders: number;
  free_ship_orders: number;
  total_gmv_usd: number;
  baseline_cm2_usd: number;
  recovered_shipping_usd: number;
  net_abandonment_cm2_impact_usd: number;
  net_cm2_with_recovery_usd: number;
}

export interface OverviewPayload {
  dataset_id: string;
  mode: string;
  filters: {
    dc_name: string;
    category: string;
  };
  filter_options: {
    dc_names: string[];
    categories: string[];
  };
  kpis: {
    total_items: number;
    settled_items: number;
    returned_items: number;
    return_rate_pct: number;
    cancelled_items: number;
    in_flight_items: number;
    split_shipment_items: number;
    settled_gmv_usd: number;
    settled_net_rev_usd: number;
    settled_cogs_usd: number;
    settled_shipping_usd: number;
    settled_fulfill_pg_usd: number;
    settled_cm1_usd: number;
    settled_cm2_usd: number;
    settled_cm2_pct: number;
    proxy_gmv_usd: number;
    proxy_cm2_usd: number;
    proxy_cm2_pct: number;
    proxy_cm2_stress_usd: number;
    proxy_cm2_stress_pct: number;
    active_gmv_usd: number;
    active_cm2_usd: number;
    active_cm2_pct: number;
    active_items?: number;
    active_return_rate_pct?: number;
    consolidation_savings_usd: number;
  };
  what_if: {
    discount_pct: number;
    shipping_relief_per_item_usd: number;
    baseline_settled_cm2_usd: number;
    simulated_cm2_usd: number;
    simulated_cm2_pct: number;
    delta_vs_baseline_usd: number;
    shipping_cap_hit?: boolean;
  };
  waterfall: WaterfallStep[];
  monthly_trend: MonthlyTrendRow[];
  return_pareto: ReturnParetoRow[];
  split_dc_summary: SplitDcRow[];
  shipping_threshold_sim: ShippingThresholdRow[];
}

export interface FunnelCohortsPayload {
  rees46_funnel: {
    dataset_id: string;
    summary: {
      total_sessions: number;
      view_sessions: number;
      cart_after_view_sessions: number;
      purchase_after_cart_sessions: number;
      express_purchase_sessions: number;
      edge_direct_purchase_sessions: number;
      total_purchasing_sessions: number;
      total_purchase_gmv_usd: number;
      view_to_cart_pct: number;
      cart_to_purchase_pct: number;
      overall_conversion_pct: number;
      express_share_of_purchases_pct: number;
    };
    by_category: Array<{
      category_l1: string;
      total_sessions: number;
      view_sessions: number;
      cart_after_view_sessions: number;
      purchase_after_cart_sessions: number;
      express_purchase_sessions: number;
      edge_direct_purchase_sessions: number;
      total_purchasing_sessions: number;
      total_purchase_gmv_usd: number;
      view_to_cart_pct: number;
      cart_to_purchase_pct: number;
      overall_conv_pct: number;
    }>;
    by_hour_utc: Array<{
      session_hour_utc: string;
      total_sessions: number;
      view_sessions: number;
      cart_after_view_sessions: number;
      purchase_after_cart_sessions: number;
      express_purchase_sessions: number;
      total_purchasing_sessions: number;
      total_purchase_gmv_usd: number;
    }>;
  };
  thelook_cohorts: {
    dataset_id: string;
    weighted_retention_curve: Array<{
      month_offset: number;
      cohort_users: number;
      active_users: number;
      retention_pct: number;
      cohort_gmv_usd: number;
    }>;
    heatmap_cells: Array<{
      cohort_month: string;
      month_offset: number;
      cohort_users: number;
      active_users: number;
      retention_pct: number;
    }>;
  };
}

export interface OlistLogisticsPayload {
  dataset_id: string;
  currency: string;
  summary: {
    total_orders: number;
    delivered_orders: number;
    settled_orders: number;
    settled_gmv_brl: number;
    settled_freight_brl: number;
    freight_pct_of_gmv: number;
    split_seller_orders: number;
    ontime_low_review_pct: number;
    late_low_review_pct: number;
  };
  distance_bands: Array<{
    distance_band: string;
    items: number;
    orders: number;
    gmv_brl: number;
    freight_brl: number;
    freight_pct_of_gmv: number;
    low_review_pct: number;
  }>;
}

export interface MetricTestResult {
  metric_name: string;
  control_mean: number;
  treatment_mean: number;
  absolute_lift: number;
  relative_lift_pct: number;
  ci_95_low: number;
  ci_95_high: number;
  p_value_welch: number;
  p_value_mannwhitney: number | null;
  significant: boolean;
}

export interface ExperimentReport {
  experiment_name: string;
  verdict: "SHIP" | "HOLD" | "KILL" | "INVALID_SRM" | string;
  verdict_reasons: string[];
  power: {
    observed_n_control: number;
    observed_n_treatment: number;
    required_n_per_arm: number;
    mde_relative: number;
    estimated_power: number;
    is_underpowered: boolean;
  };
  srm: {
    passed: boolean;
    chi2_stat: number;
    p_value: number;
    observed_counts: Record<string, number | undefined>;
    expected_ratios: Record<string, number | undefined>;
  };
  winsorization: {
    applied: boolean;
    policy: string;
    cap_value: number | null;
    clipped_control_count: number;
    clipped_treatment_count: number;
  };
  cuped: {
    applied: boolean;
    reason: string;
    pearson_r: number;
    theta: number;
    variance_reduction_pct: number;
  };
  raw_primary: MetricTestResult | null;
  final_primary: MetricTestResult | null;
  guardrails: Array<{
    metric_name: string;
    is_ratio: boolean;
    control_value: number;
    treatment_value: number;
    delta: number;
    p_value: number;
    breached: boolean;
    reason: string;
  }>;
  simpson_warning: boolean;
  segment_slices: Array<{
    dimension: string;
    segment: string;
    share_pct: number;
    control_n: number;
    treatment_n: number;
    treatment_share_in_segment: number;
    absolute_lift: number;
    p_value: number;
    q_value_fdr: number;
    reverses_overall: boolean;
  }>;
}

export interface UpliftBenchmark {
  dataset_name: string;
  model_type: string;
  outcome_unit?: string;
  n_users: number;
  treatment_rate_pct: number;
  positivity_overlap_pct: number;
  qini_auuc: number;
  placebo_refit_auuc: number;
  placebo_null_std: number;
  signal_to_noise_z: number;
  placebo_passed: boolean;
  heterogeneity_detected: boolean;
  contact_cost_per_user: number;
  optimal_target_pct: number;
  optimal_net_margin: number;
  blanket_net_margin: number;
  incremental_gain_vs_blanket: number;
  buckets: Array<{
    bucket: string;
    users: number;
    share_pct: number;
    mean_predicted_cate: number;
    observed_control_mean: number;
    observed_treatment_mean: number;
    observed_uplift: number;
  }>;
  qini_curve: Array<{
    decile_pct: number;
    targeted_users: number;
    qini_incremental_value: number;
    targeted_net_margin: number;
    blanket_net_margin: number;
  }>;
}

export interface SegmentContribution {
  segment: string;
  prev_denominator: number;
  curr_denominator: number;
  prev_share_pct: number;
  curr_share_pct: number;
  prev_rate_pct: number;
  curr_rate_pct: number;
  rate_effect_bps: number;
  mix_effect_bps: number;
  interaction_effect_bps: number;
  total_effect_bps: number;
  share_of_total_delta_pct: number;
}

export interface MixShiftReport {
  dataset_id: string;
  kpi_name: string;
  dimension: string;
  period_prev: string;
  period_curr: string;
  filter_hash: string;
  filters: Record<string, string | undefined>;
  prev_kpi_pct: number;
  curr_kpi_pct: number;
  total_delta_bps: number;
  total_rate_effect_bps: number;
  total_mix_effect_bps: number;
  total_interaction_effect_bps: number;
  reconciliation_error_bps: number;
  top_negative_drivers: SegmentContribution[];
  top_positive_offsets: SegmentContribution[];
  all_segments: SegmentContribution[];
  available_periods?: string[];
}

export interface ExecutiveBrief {
  filter_hash: string;
  dataset_id: string;
  evidence_basis: string;
  generation_mode: string;
  verification_passed: boolean;
  verification_notes: string[];
  headline: string;
  executive_summary: string[];
  top_drivers_narrative: string[];
  recommended_actions: string[];
}

export interface RootCauseBundle {
  report: MixShiftReport;
  brief: ExecutiveBrief;
}

export interface SnapshotPayload {
  generated_at_utc: string;
  provenance: string;
  overview: Record<EconomicsMode, OverviewPayload>;
  funnel_cohorts: FunnelCohortsPayload;
  olist_logistics: OlistLogisticsPayload;
  experiments: ExperimentReport[];
  uplift: UpliftBenchmark[];
  root_cause_presets: Record<string, RootCauseBundle>;
}
