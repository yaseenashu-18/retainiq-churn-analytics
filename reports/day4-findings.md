# Day 4 — Dashboard

**Date:** 29 Dec 2026
Power BI Desktop is not available in this environment, so the dashboard
was built as a self-contained interactive web page with the same KPIs,
layout and slicers, plus a Power BI recreation guide with DAX measures.

## Deliverables
- `dashboard/index.html` — interactive dashboard, real data embedded
  (7,043 customers), working slicers for Contract / Internet service /
  Tenure band; KPIs and all 4 segment charts recompute on filter.
  Built by `src/04_build_dashboard.py`.
- `reports/charts/00_dashboard_overview.png` — dashboard overview
  screenshot for README/LinkedIn (visually verified).
- `dashboard/powerbi-guide.md` — step-by-step Power BI build with DAX
  measures and verification values.

## KPI cards (unfiltered, verified against SQL Day 2)
Customers 7,043 · Churn 26.54% · Monthly revenue 456,117 ·
Revenue at risk 139,131 · Churned 1,869.

## Design
Per `docs/04-UI-UX.md`: answer-first KPI row, red = churn/high risk,
teal = healthy, business-question chart titles, insights panel,
empty-filter state, responsive layout.

## Honest status for resume/interviews
Say: "Built an interactive churn dashboard with KPI cards and segment
slicers; Power BI version documented with DAX measures."
Do not claim a published Power BI report until the `.pbix` is built
on a Windows machine using the guide.

## Next (Day 5)
ML model: Logistic Regression baseline vs XGBoost/Random Forest,
held-out metrics, score every customer, risk bands.
