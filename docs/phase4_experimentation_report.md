# MarginLens — Phase 4 Experimentation & Causal Uplift Benchmark Report

## 1. 6-Gate Experimentation Engine Results

| Experiment | Verdict | SRM p | CUPED Applied (r, Var Red %) | Final Lift | Welch p | Power OK? |
| :--- | :---: | ---: | :--- | ---: | ---: | :---: |
| Hillstrom Real RCT: Mens E-Mail vs No E-Mail (Spend) | **SHIP** | 0.9037 | No (r=0.0200) | +0.7677 (+117.79%) | 1.10e-07 | No |
| Hillstrom Real RCT: Womens E-Mail vs No E-Mail (Spend) | **HOLD** | 0.9037 | No (r=0.0178) | +0.4234 (+64.96%) | 1.11e-03 | No |
| Hillstrom Real RCT: Mens E-Mail vs No E-Mail (Conversion) | **SHIP** | 0.9037 | No (r=0.0298) | +0.0068 (+118.84%) | 1.50e-13 | No |
| UCI Yr1->Yr2 Repeat Baseline (+8% Promo Sim, Real r=0.8665) | **SHIP** | 0.2160 | Yes (r=0.715, -51.2%) | +124.7294 (+11.89%) | 9.32e-04 | No |

## 2. Causal Uplift & Placebo Refutation Results

| Dataset | Model | N Users | Qini AUUC | Placebo Refit AUUC | Signal Z-Score | Placebo Pass? | Optimal Target % | Gain vs Blanket ($) |
| :--- | :--- | ---: | ---: | ---: | ---: | :---: | ---: | ---: |
| Hillstrom Real RCT (Mens E-Mail, Spend $) | `dr_learner` | 42,613 | -0.02727 | 0.00147 | -0.79σ | **PASS** | 100% | $0.00 |
| Hillstrom Real RCT (Mens E-Mail, Spend $) | `t_learner` | 42,613 | 0.01155 | -0.00789 | +0.37σ | **PASS** | 70% | $3,198.28 |
| Criteo Real RCT (250K Sample, Visit Value $25) | `dr_learner` | 250,000 | 0.09350 | 0.02369 | +7.37σ | **PASS** | 10% | $55,788.64 |
| Criteo Real RCT (250K Sample, Visit Value $25) | `t_learner` | 250,000 | 0.09050 | 0.01621 | +5.83σ | **PASS** | 20% | $54,607.53 |
