# 7-Day Plan

## Day 1 — Setup + understand the data ✅ Done 29 Dec 2026
- [x] Download dataset into `data/raw/`
- [x] Run `src/01_eda.py`; note rows, columns, missing values, churn rate
- [x] Read every column and write what it means in business terms
  (see `reports/day1-findings.md`: 7,043 customers, churn 26.54%,
  revenue at risk 139,130.85/month = 30.5% of monthly revenue)

## Day 2 — Cleaning + SQL KPIs ✅ Done 29 Dec 2026
- [x] Fix `TotalCharges` (blanks -> numeric), check duplicates
- [x] Load cleaned data into SQLite/PostgreSQL as table `customers`
- [x] Run and understand every query in `sql/01_churn_analysis.sql`
  (see `reports/day2-findings.md`; SQL vs Python cross-check passed;
  worst segment fiber + no support/security 55.01% churn;
  0–6 month tenure churn 52.94%)

## Day 3 — Python EDA ✅ Done 29 Dec 2026
- [x] Churn by contract, tenure band, monthly-charge band, internet service
- [x] Charts + one-line insight under every chart
  (6 charts in `reports/charts/`, notebook `notebooks/01_eda.ipynb`,
  findings in `reports/day3-findings.md`)

## Day 4 — Power BI dashboard ✅ Done 29 Dec 2026 (web version + Power BI guide)
- [x] KPI cards: customers, churn %, monthly revenue, revenue at risk
- [x] Segment charts + slicers (contract, internet, tenure)
  (interactive `dashboard/index.html`, overview screenshot in
  `reports/charts/00_dashboard_overview.png`, DAX guide in
  `dashboard/powerbi-guide.md`; .pbix to build on Windows later)

## Day 5 — ML model ✅ Done 29 Dec 2026
- [x] Train/test split, encoding, Logistic Regression baseline
- [x] Random Forest / XGBoost; compare ROC-AUC, recall, precision
- [x] Score all customers: churn probability + risk band
  (XGBoost AUC 0.8401, precision 0.648, recall 0.521; Logistic AUC
  0.8385, recall 0.775; High band 1,055 customers, actual churn
  78.86%, revenue 85,300/month; see `reports/day5-findings.md`)

## Day 6 — Explain + recommend ✅ Done 29 Dec 2026
- [x] SHAP: top reasons customers churn
- [x] Retention actions per segment + estimated revenue saved
  (SHAP: Contract 0.927, tenure 0.587, InternetService 0.284,
  MonthlyCharges 0.281; top-3 reasons per customer in scored CSV;
  223 active High-risk, 18,055/month; 20% save scenario on
  High+Medium ≈ 7,557/month; see `reports/day6-findings.md`)

## Day 7 — Publish (in progress 29 Dec 2026)
- [x] Final README with real results and dashboard screenshot
- [x] Resume bullet + LinkedIn draft (`reports/resume-and-linkedin.md`)
- [x] Full pipeline rerun + security audit
  (`reports/testing-security-audit.md`: all stages pass, metrics
  reproduce, no secrets; demo safe with sample data only)
- [ ] Push to GitHub — blocked: connector cannot create repos (403).
  Owner to create public empty repo `retainai-churn-analytics` and
  grant Muse GitHub App access; then push text files.
- [ ] Post on LinkedIn after repo link exists
