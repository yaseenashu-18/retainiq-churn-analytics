# Power BI Build Guide — RetainIQ Dashboard

Use this on a Windows laptop with Power BI Desktop to recreate the
web dashboard (`dashboard/index.html`) as a `.pbix` for Data Analyst
job applications. Data source: `data/processed/customers_clean.csv`.

## Steps
1. Get Data → Text/CSV → `customers_clean.csv` → Load.
2. Check types: tenure/MonthlyCharges/TotalCharges/churn_flag numeric,
   tenure_band text with sort order 0-6, 7-12, 13-24, 25-48, 49+.
3. Create the DAX measures below.
4. Build 3 pages (Overview, Segment Analysis, High-Risk Customers)
   per `docs/04-UI-UX.md`. Page 3 table is completed after Day 5 scoring.
5. Theme colours: churn/high risk #D64545, healthy #0E7C7B,
   text #1A2B3C, background #F7F9FB.

## DAX measures
```dax
Total Customers = COUNTROWS(customers_clean)

Churned Customers = CALCULATE([Total Customers], customers_clean[Churn] = "Yes")

Churn Rate % = DIVIDE([Churned Customers], [Total Customers])

Monthly Revenue = SUM(customers_clean[MonthlyCharges])

Revenue at Risk =
CALCULATE([Monthly Revenue], customers_clean[Churn] = "Yes")

Revenue at Risk % = DIVIDE([Revenue at Risk], [Monthly Revenue])

Avg Monthly Charges = AVERAGE(customers_clean[MonthlyCharges])
```
Format Churn Rate % and Revenue at Risk % as percentages (2 decimals).

## Page 1 — Overview
- Card visuals: Total Customers, Churn Rate %, Monthly Revenue,
  Revenue at Risk, Churned Customers.
- Clustered column: Churn Rate % by Contract.
- Clustered column: Churn Rate % by tenure_band (custom sort).
- Text box: top 3 insights from `reports/day3-findings.md`.
- Slicers: Contract, InternetService, tenure_band.

## Page 2 — Segment Analysis
- Churn Rate % by InternetService, by PaymentMethod.
- Matrix: InternetService × TechSupport with Churn Rate %
  (shows the 55.01% fiber/no-support segment).
- Scatter: tenure vs MonthlyCharges, legend Churn.

## Page 3 — High-Risk Customers (after Day 5)
- Import `data/processed/scored_customers.csv`.
- Cards: High-risk count, revenue in High band.
- Table: customerID, Contract, tenure, MonthlyCharges,
  churn_probability, risk_band, top reasons. Conditional formatting
  on risk_band (High red, Medium amber, Low teal).

## Verification
With no slicers selected, cards must show: 7,043 customers,
26.54% churn, 456,116.60 monthly revenue, 139,130.85 revenue at risk,
1,869 churned. If not, the model/measures are wrong — fix before sharing.
