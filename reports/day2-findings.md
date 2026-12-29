# Day 2 Findings — Cleaning + SQL KPIs

**Date:** 29 Dec 2026 · **Script:** `src/02_clean_and_load.py`
**Outputs:** `data/processed/customers_clean.csv` (7,043 rows, 23 cols),
SQLite `data/processed/churn.db`, table `customers`.

## Cleaning decisions
- `TotalCharges` converted from text to numeric; 11 blanks filled with 0
  because all 11 are tenure-0 customers who have not been billed yet.
- Validations passed: no duplicate customerIDs, Churn only Yes/No,
  no negative charges/tenure. No rows dropped.
- Added `churn_flag` (1/0) and `tenure_band` for dashboard/model use.
- Raw file untouched; all transforms in code.

## SQL KPI results (cross-checked vs Python: PASSED)
Overall: 7,043 customers, 1,869 churned, **churn 26.54%**,
monthly revenue 456,116.60, **revenue at risk 139,130.85**.

### Churn by contract
| Contract | Customers | Churn % | Revenue at risk |
|---|---|---|---|
| Month-to-month | 3,875 | 42.71 | 120,847.10 |
| One year | 1,473 | 11.27 | 14,118.45 |
| Two year | 1,695 | 2.83 | 4,165.30 |

Month-to-month customers are 87% of revenue at risk
(120,847.10 / 139,130.85).

### Churn by tenure band
| Tenure | Customers | Churn % |
|---|---|---|
| 0–6 months | 1,481 | 52.94 |
| 7–12 months | 705 | 35.89 |
| 13–24 months | 1,024 | 28.71 |
| 25–48 months | 1,594 | 20.39 |
| 49+ months | 2,239 | 9.51 |

More than half of new customers churn in the first 6 months.
Onboarding/early-life retention is the biggest lever.

### Churn by internet + support/security
Worst segment: **Fiber optic with no TechSupport and no OnlineSecurity:
55.01% churn (1,765 customers)**. Same fiber customers with both
add-ons churn at 14.17%. DSL with both add-ons: 6.34%.
Support/security add-ons are strongly associated with retention
(association, not proven causation — engaged customers may self-select).

### Churn by payment method
Electronic check 45.29% vs credit card (automatic) 15.24%,
bank transfer (automatic) 16.71%, mailed check 19.11%.
Automatic payment is associated with far lower churn.

### Churned vs retained
Churned: avg monthly charges 74.44, avg tenure 18.0 months.
Retained: avg monthly charges 61.27, avg tenure 37.6 months.

## Interview lines
- "I cleaned TotalCharges from text to numeric; the 11 blanks were
  tenure-0 customers, so zero was the truthful fill, and I documented it."
- "SQL is my KPI source of truth and I cross-checked it against Python;
  both give churn 26.54% and revenue at risk 139,130.85."
- "The worst segment is fiber-optic customers without tech support or
  online security at 55% churn, and over half of customers churn in
  their first six months."

## Next (Day 3)
Python EDA notebook: charts for contract, tenure, charges, internet,
payment and add-ons, each with a one-line insight.
