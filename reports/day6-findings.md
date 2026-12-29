# Day 6 Findings — SHAP Explanations + Retention Playbooks

**Date:** 29 Dec 2026 · **Script:** `src/06_shap_playbooks.py`
**Outputs:** `reports/charts/07_shap_drivers.png`,
`reports/shap_playbook.json`, top-3 reasons added to
`data/processed/scored_customers.csv` for every customer.

## Global SHAP drivers (mean |SHAP|)
Contract 0.927, tenure 0.587, InternetService 0.284,
MonthlyCharges 0.281, OnlineSecurity 0.238, PaymentMethod 0.226,
TechSupport 0.202, MultipleLines 0.143.
SHAP confirms EDA and adds tenure/charges ranking that raw XGBoost
importance understated. Direction: month-to-month, short tenure,
fiber, high charges, no security/support, electronic check push
predictions toward churn.

## Example ACTIVE high-risk customers (still retainable)
| Customer | Tenure | Monthly | Churn prob. | Top reasons |
|---|---|---|---|---|
| 4912-PIGUY | 1 mo | 84.60 | 0.912 | tenure, month-to-month, fiber |
| 2254-DLXRI | 1 mo | 79.15 | 0.899 | tenure, month-to-month, fiber |
| 4445-ZJNMU | 9 mo | 99.30 | 0.895 | monthly charges, month-to-month, tenure |

## Where the money is (active customers only)
Expected at-risk revenue = sum(churn probability × monthly charges).
| Band | Active customers | Monthly revenue | Expected at-risk / month |
|---|---|---|---|
| High | 223 | 18,055.20 | 12,614.28 |
| Medium | 828 | 58,808.90 | 25,168.58 |
| Low | 4,123 | 240,121.65 | 22,890.62 |
| **Total active** | **5,174** | **316,985.75** | **60,673.48** |

## Retention playbooks
Segments overlap; do not add their revenues together. Work the
High band first, then segment playbooks for Medium/Low prevention.

1. **High-risk rescue (223 active, 18,055/month, avg prob 0.697)**
   Action: personal outreach within 7 days, diagnose issue, targeted
   offer (plan change/discount), follow-up at 30 days.
2. **Early-life onboarding (697 active, tenure 0–6 mo, 31,172/month)**
   Action: welcome/check-in at day 7/30/60, setup help, first-bill
   explanation. 52.94% historical churn in this window.
3. **Fiber experience fix (794 active fiber, no support/security,
   69,146/month, avg prob 0.411)**
   Action: free tech-support/security trial, speed/quality check.
   Historical churn for this segment: 55.01%.
4. **Contract conversion (2,220 active month-to-month, 136,447/month)**
   Action: annual-plan incentive priced below churn cost; prioritise
   high-probability customers inside the segment.
5. **Autopay migration (1,294 active electronic-check, 96,056/month)**
   Action: small incentive to switch to automatic payment;
   historical churn 45.29% vs ~15% automatic.

## Revenue-saved scenario (assumptions stated)
Assumption: playbooks retain 20% of expected at-risk revenue in the
High+Medium bands. Expected at-risk there is 37,782.87/month, so
estimated saving is **7,556.57/month (~90,679/year)** before offer costs.
Illustrative offer cost: 10% one-month discount to all 223 active
High-band customers costs 1,805.52 once. Net first-month benefit
under these assumptions is positive even if the save rate halves.
These are scenario estimates, not guarantees; a pilot must measure
actual retention against a control group.

## Interview lines
- "SHAP shows contract and tenure drive churn most, then internet
  service and monthly charges — and every scored customer carries
  their top-3 reasons, so the retention team knows what to say."
- "I separated already-churned from still-active customers: 223 active
  High-risk customers hold 18,055 monthly revenue, and a 20% save-rate
  scenario on High+Medium is worth about 7,557 a month."

## Next (Day 7)
Final README with real results + dashboard screenshot, GitHub repo,
resume bullet, LinkedIn post draft.
