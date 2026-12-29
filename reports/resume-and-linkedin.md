# Resume Bullet + LinkedIn Post (Day 7)

## Resume project entry
**RetainIQ — Customer Churn & Revenue Retention Analytics**
SQL · Python (Pandas, scikit-learn, XGBoost, SHAP) · Power BI/DAX · GitHub

- Analysed 7,043 telecom customers with SQL and Python; found 26.54%
  churn representing 139,131/month (30.5%) of revenue at risk, with
  month-to-month customers holding 87% of at-risk revenue.
- Built an interactive dashboard with KPI cards and segment slicers
  (contract, tenure, internet, payment) and documented the Power BI
  version with DAX measures.
- Trained XGBoost churn model (held-out ROC-AUC 0.840, precision 0.648)
  vs Logistic Regression baseline; scored all customers into risk
  bands and added SHAP top-3 churn reasons per customer.
- Designed retention playbooks for 223 active high-risk customers
  (18,055/month revenue); 20% save-rate scenario ≈ 7,557/month saved.

One-line version (if space is tight):
"Built churn analytics platform (SQL, Python, XGBoost, SHAP, dashboard)
on 7,043 customers: 26.54% churn, 30.5% revenue at risk, model ROC-AUC
0.840, with per-customer risk scores, explanations and retention playbooks."

## LinkedIn post draft (review before posting)
I built RetainIQ — a customer churn & revenue retention analytics project.

The problem: 26.54% of 7,043 telecom customers churned, and they held
30.5% of monthly revenue. Churn is a revenue problem, not just a
customer-count problem.

What I did:
• SQL KPIs cross-checked against Python (exact match)
• EDA: month-to-month churn 42.71% vs two-year 2.83%; 52.94% churn in
  the first 6 months; fiber customers without support/security churn at 55%
• Interactive dashboard with KPI cards and segment slicers
• XGBoost model: ROC-AUC 0.840 on held-out data, compared honestly
  against a Logistic Regression baseline
• SHAP explanations: contract, tenure, internet service and monthly
  charges drive churn most — every customer gets top-3 reasons
• Retention playbooks for 223 active high-risk customers

Next step: turning this engine into a multi-industry retention
platform for SaaS, e-commerce and edtech businesses.

GitHub: <repo link after publish>

#DataAnalytics #MachineLearning #SQL #Python #PowerBI #ChurnAnalysis

## Interview pitch (60 seconds)
"I built RetainIQ to answer which customers will leave, why, and how
much revenue is at risk. On 7,043 telecom customers, churn was 26.54%
but 30.5% of monthly revenue. I used SQL as the KPI source of truth,
cross-checked with Python, built a dashboard with segment slicers,
then compared Logistic Regression with XGBoost — AUC 0.840 held-out.
SHAP showed contract and tenure drive churn most, and I scored every
customer into risk bands with top-3 reasons, so a retention team gets
a priority list of 223 active high-risk customers with playbooks and
a revenue-saved scenario. The roadmap is a multi-industry client product."
