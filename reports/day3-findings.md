# Day 3 Findings — Python EDA

**Date:** 29 Dec 2026 · **Script:** `src/03_eda_charts.py`
**Notebook:** `notebooks/01_eda.ipynb` · **Charts:** `reports/charts/` (6 PNGs)
Overall churn benchmark on every chart: 26.54%.

## Chart insights
1. **Contract** (`01_churn_by_contract.png`): Month-to-month 42.71%,
   one-year 11.27%, two-year 2.83%. Month-to-month churns ~15x two-year.
   Insight: contract commitment is the strongest single retention signal.
2. **Tenure** (`02_churn_by_tenure.png`): 0–6 months 52.94%, 7–12 35.89%,
   13–24 28.71%, 25–48 20.39%, 49+ 9.51%.
   Insight: churn risk falls steadily with tenure; first 6 months decide.
3. **Internet** (`03_churn_by_internet.png`): Fiber optic 41.89%,
   DSL 18.96%, no internet 7.40%.
   Insight: premium fiber customers are the least satisfied or most
   price-sensitive; Day 2 showed fiber without support/security hits 55.01%.
4. **Payment** (`04_churn_by_payment.png`): Electronic check 45.29%,
   mailed check 19.11%, bank transfer (auto) 16.71%, credit card (auto) 15.24%.
   Insight: manual payment = monthly decision point to leave; autopay retains.
5. **Charges band** (`05_churn_by_charges.png`): 0–35: 10.89%, 36–55: 27.98%,
   56–75: 26.96%, 76–95: 36.33%, 96+: 32.28%.
   Insight: churn rises with price; value-for-money pressure at high charges.
6. **Charges distribution** (`06_charges_distribution.png`): churned
   customers cluster at higher monthly charges (avg 74.44 vs 61.27 retained).

## Extra segment checks
- Senior citizens churn 41.68% vs 23.61% non-senior.
- No partner 32.96% vs partner 19.66%; no dependents 31.28% vs 15.45%.
- Paperless billing 33.57% vs 16.33% (likely overlaps electronic check/fiber).
- No TechSupport 41.64% vs Yes 15.17%; no OnlineSecurity 41.77% vs Yes 14.61%.

## Caution for interviews
These are associations, not proof of causation. Example: customers who
buy support/security may already be more committed. The model (Day 5)
and SHAP will rank drivers together instead of one variable at a time.

## Interview line
"EDA shows churn concentrates in month-to-month, early-tenure,
high-charge fiber customers paying by electronic check. Those four
signals together define the priority retention segment."

## Next (Day 4)
Power BI dashboard: KPI cards, segment pages, slicers, using
`data/processed/customers_clean.csv`. If Power BI is unavailable on
this machine, build the same dashboard as a web/Excel version and
screenshot it for the README.
