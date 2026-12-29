# Day 1 Findings — Data Understanding

**Date:** 29 Dec 2026
**Dataset:** IBM Telco Customer Churn (Kaggle, blastchar), downloaded
into `data/raw/WA_Fn-UseC_-Telco-Customer-Churn.csv` (955 KB).
**Script:** `src/01_eda.py`

## Verified numbers
| Metric | Value |
|---|---|
| Customers (rows) | 7,043 |
| Columns | 21 |
| Duplicate customerIDs | 0 |
| Missing values (as loaded) | 0 per column |
| Blank `TotalCharges` after numeric conversion | 11 (all tenure = 0, brand-new customers) |
| Retained customers (Churn = No) | 5,174 |
| Churned customers (Churn = Yes) | 1,869 |
| **Churn rate** | **26.54%** |
| Total monthly revenue | 456,116.60 |
| **Monthly revenue at risk (churned)** | **139,130.85 (30.5% of monthly revenue)** |

## First insights
- Churned customers pay more per month on average (74.44) than retained
  customers (61.27) — the business is losing its higher-paying customers.
- Churned customers leave early: average tenure 17.98 months vs
  37.57 months for retained customers.
- Contract type is a major signal: month-to-month churn 42.71%,
  one-year 11.27%, two-year 2.83%.
- `TotalCharges` is stored as text with 11 blanks; all blanks are
  tenure-0 customers who have not been billed yet. Day 2 cleaning
  decision: convert to numeric, keep as null or impute with a stated rule.

## Column groups (business meaning)
- Customer: customerID, gender, SeniorCitizen, Partner, Dependents
- Account: tenure, Contract, PaperlessBilling, PaymentMethod,
  MonthlyCharges, TotalCharges
- Services: PhoneService, MultipleLines, InternetService,
  OnlineSecurity, OnlineBackup, DeviceProtection, TechSupport,
  StreamingTV, StreamingMovies
- Target: Churn (Yes = left in the last month)

## Interview line
"The dataset has 7,043 telecom customers. Churn is 26.54%, and churned
customers represent 30.5% of monthly revenue, so churn is a revenue
problem, not just a customer-count problem. Month-to-month customers
churn at 42.71% versus 2.83% on two-year contracts."

## Next (Day 2)
Clean `TotalCharges`, write processed dataset, load into SQLite,
run SQL KPIs and cross-check against these Python numbers.
