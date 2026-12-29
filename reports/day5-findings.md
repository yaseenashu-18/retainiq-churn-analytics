# Day 5 Findings — ML Churn Model

**Date:** 29 Dec 2026 · **Script:** `src/05_train_model.py`
**Outputs:** `data/processed/scored_customers.csv`,
`reports/model_metrics.json`
**Setup:** 80/20 stratified train/test split (5,634 train / 1,409 test,
test churn 26.54%). One-hot encoding with unknown-category handling.
`TotalCharges` dropped as redundant (~tenure × MonthlyCharges);
`tenure_band` dropped as derived from tenure.

## Held-out test results (threshold 0.5)
| Model | ROC-AUC | Precision | Recall | F1 |
|---|---|---|---|---|
| Logistic Regression (balanced) | 0.8385 | 0.507 | 0.775 | 0.613 |
| **XGBoost** | **0.8401** | **0.648** | 0.521 | 0.578 |

Confusion matrix XGBoost: TN 929, FP 106, FN 179, TP 195.
Confusion matrix Logistic: TN 753, FP 282, FN 84, TP 290.

## Honest interpretation
- XGBoost ranks customers slightly better overall (AUC 0.840) and is
  more precise: when it flags churn at 0.5, it is right 64.8% of the time.
- Logistic Regression catches far more actual churners (recall 77.5%
  vs 52.1%) but flags many false positives (282 vs 106).
- For retention, the threshold is a business choice: lower threshold =
  catch more churners, spend offers on more non-churners. AUC alone
  does not decide the operating point. This trade-off discussion is
  exactly what interviewers probe.
- Accuracy is not reported as headline: predicting "no churn" for
  everyone already scores ~73.5% while catching nobody.

## Risk bands (all 7,043 customers scored with XGBoost)
Bands defined before scoring: Low <0.30, Medium 0.30–0.60, High ≥0.60.
| Band | Customers | Actual churn % | Monthly revenue |
|---|---|---|---|
| Low | 4,448 | 7.31 | 261,174.30 |
| Medium | 1,540 | 46.23 | 109,642.30 |
| High | 1,055 | 78.86 | 85,300.00 |

The bands separate customers strongly: High-band customers churn at
~11x the Low-band rate. Note: band actuals describe the full scored
base (including training data); the test-set metrics above are the
honest performance estimate for new customers.

## Top drivers (XGBoost feature importance, grouped)
Contract 0.447, InternetService 0.148, OnlineSecurity 0.068,
TechSupport 0.045, PaymentMethod 0.040, PaperlessBilling 0.033.
Matches EDA: contract type dominates, then internet/add-ons/payment.
Day 6 SHAP will show direction and per-customer reasons.

## Interview lines
- "I compared a balanced Logistic Regression baseline with XGBoost on a
  stratified held-out set. XGBoost AUC was 0.840 with 64.8% precision;
  Logistic had higher recall, so threshold choice depends on offer cost."
- "I scored all customers into Low/Medium/High risk bands; the High
  band is 1,055 customers with 85,300 monthly revenue — that is the
  retention team's priority list."

## Next (Day 6)
SHAP global drivers + example high-risk customer reasons,
retention playbooks per segment, revenue-saved estimates with assumptions.
