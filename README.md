# RetainAI — Customer Churn & Revenue Retention Analytics

**Live platform: https://retainai.duckdns.org**

Upload a customer CSV and RetainAI shows which customers are likely
to leave, why, how much revenue is at risk, and what your team
should do first — with segments, playbooks, assignments, outreach
mails, audit log and Ask RetainAI.

- Live app: https://retainai.duckdns.org/app
- Pricing: https://retainai.duckdns.org/pricing
- Contact: https://retainai.duckdns.org/contact

Built with Python, FastAPI, XGBoost + SHAP, PostgreSQL, Keycloak
and Docker. Fully self-hosted, multi-organisation, dynamic for any
industry CSV — no mock data.

---

**Which customers will leave, why, how much revenue is at risk, and
what should the business do first?**

A Data Analyst + AIML portfolio project on the IBM Telco Customer
Churn dataset (7,043 customers), built end to end: SQL KPIs, Python
EDA, an interactive dashboard, an XGBoost churn model with SHAP
explanations, and retention playbooks with revenue impact estimates.
It is also Phase 1 of **RetainAI**, a planned multi-industry retention
analytics product (see `docs/06-Client-Product-Vision.md`).

![Dashboard overview](reports/charts/00_dashboard_overview.png)

## Key results (all verified, cross-checked SQL vs Python)
| Metric | Value |
|---|---|
| Customers | 7,043 |
| Churn rate | **26.54%** (1,869 churned) |
| Monthly revenue | 456,116.60 |
| Revenue at risk (churned) | **139,130.85/month = 30.5% of monthly revenue** |
| Worst segment | Fiber optic, no TechSupport, no OnlineSecurity: **55.01% churn** |
| Early churn | **52.94%** churn within first 6 months |
| Contract effect | Month-to-month 42.71% vs two-year 2.83% churn |
| Model (held-out test) | XGBoost **ROC-AUC 0.840**, precision 0.648, recall 0.521 |
| Baseline | Logistic Regression ROC-AUC 0.839, recall 0.775 |
| High-risk band | 1,055 customers, actual churn 78.86%, 85,300/month revenue |
| Still-active High risk | 223 customers, 18,055/month — priority retention list |
| Save scenario | 20% save rate on High+Medium expected at-risk ≈ **7,557/month** |

## What the analysis found
1. Churn is a revenue problem: 26.54% of customers hold 30.5% of
   monthly revenue at risk; churned customers paid more (74.44/month)
   than retained customers (61.27).
2. Month-to-month customers are 87% of revenue at risk.
3. Customers decide early: churn falls from 52.94% (0–6 months) to
   9.51% (49+ months).
4. Fiber customers without support/security add-ons churn at 55.01%;
   with both add-ons, 14.17%.
5. Electronic-check payers churn at 45.29% vs ~15% for automatic payment.
6. SHAP drivers: Contract, tenure, InternetService, MonthlyCharges,
   OnlineSecurity, PaymentMethod, TechSupport.

## Method
- **Cleaning:** `TotalCharges` text → numeric; 11 blanks were tenure-0
  customers, filled 0 with documented reasoning; no rows dropped.
- **SQL:** KPI queries in `sql/01_churn_analysis.sql` are the source of
  truth, cross-checked against Python (exact match).
- **EDA:** 6 charts in `reports/charts/`, notebook `notebooks/01_eda.ipynb`.
- **Dashboard:** interactive `dashboard/index.html` with working
  contract/internet/tenure slicers; Power BI recreation guide with DAX
  in `dashboard/powerbi-guide.md`.
- **Model:** stratified 80/20 split, one-hot encoding, Logistic
  Regression baseline vs XGBoost, metrics only from held-out test data.
  `TotalCharges` dropped as redundant (~tenure × MonthlyCharges).
- **Explainability:** SHAP global drivers + top-3 reasons per customer
  in `data/processed/scored_customers.csv`.
- **Playbooks:** high-risk rescue, early-life onboarding, fiber
  experience fix, contract conversion, autopay migration — with
  assumptions stated next to every revenue estimate.

## Honest limitations
- Associations are not causation (add-on buyers may be more committed).
- Static snapshot dataset; no time-based validation or live CRM data.
- Threshold choice trades recall against offer cost; AUC alone does
  not set the operating point.
- Revenue-saved figures are scenarios, to be measured in a pilot
  against a control group.

## Repository structure
```
data/raw/          original Kaggle CSV (read-only)
data/processed/    cleaned + scored customer data
sql/               KPI queries
src/               01 EDA · 02 clean+SQL · 03 charts · 04 dashboard
                   05 model · 06 SHAP+playbooks
notebooks/         EDA notebook
dashboard/         interactive HTML dashboard + Power BI guide
reports/           day-by-day findings, charts, model metrics
docs/              PRD · SRS · Architecture · UI/UX · Dev Plan · Vision
```

## How to rerun
```bash
python3 -m venv .venv
.venv/bin/pip install pandas scikit-learn xgboost shap matplotlib
.venv/bin/python src/01_eda.py
.venv/bin/python src/02_clean_and_load.py
.venv/bin/python src/03_eda_charts.py
.venv/bin/python src/04_build_dashboard.py
.venv/bin/python src/05_train_model.py
.venv/bin/python src/06_shap_playbooks.py
```
Dataset: [IBM Telco Customer Churn on Kaggle](https://www.kaggle.com/datasets/blastchar/telco-customer-churn)

## Product roadmap
Phase 1 (this repo): telecom demo + analysis engine.
Phase 2: client web app — login/workspaces, data upload, live
dashboard, scheduled scoring, alerts, reports.
Phase 3: CRM/billing connectors, webhook events, multi-industry
templates (SaaS, e-commerce, edtech, fintech), SaaS billing.
Full plan: `docs/05-Development-Plan.md`.

## Author
Mohammed Yaseen — B.Tech CSE (AI & ML), Parul University.
GitHub: [yaseenashu-18](https://github.com/yaseenashu-18) ·
Kaggle: [yaseenashu](https://www.kaggle.com/yaseenashu)
