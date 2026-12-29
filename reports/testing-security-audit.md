# Testing & Security Audit — RetainIQ Phase 1

**Date:** 29 Dec 2026 · **Scope:** pipeline scripts, dashboard website,
data outputs, repository files. Client-product (Phase 2) auth/workspace
security is specified in docs but not built yet, so it is not tested here.

## Functional tests — PASS
All six pipeline stages rerun end to end in the project venv:
1. `01_eda.py` — 7,043 rows, 21 columns, churn 26.54%.
2. `02_clean_and_load.py` — cleaning + SQLite + 6 SQL queries;
   **SQL vs Python cross-check PASSED** (churn 26.54%,
   revenue at risk 139,130.85 in both).
3. `03_eda_charts.py` — 6 charts regenerated.
4. `04_build_dashboard.py` — dashboard rebuilt, 7,043 customers embedded.
5. `05_train_model.py` — metrics reproduced exactly:
   Logistic AUC 0.8385/recall 0.7754; XGBoost AUC 0.8401/precision
   0.6478/recall 0.5214. Deterministic with random_state=42.
6. `06_shap_playbooks.py` — SHAP drivers reproduced
   (Contract 0.9274, tenure 0.5867, InternetService 0.2841).

Dashboard overview and SHAP chart were visually inspected.
One pandas deprecation warning (select_dtypes object/str) — cosmetic,
fix before pandas 4; does not affect results.

## Security checks
- **Secrets scan:** no API keys, tokens, passwords or private keys in
  project files. Matches were only the words password/secrets in docs.
- **Dashboard:** no external URLs, no fetch, no localStorage, no eval.
  Fully self-contained static page. One `innerHTML` use renders segment
  names from embedded static demo data — safe here, but Phase 2 must
  escape client-supplied labels to prevent XSS.
- **Data:** public Kaggle dataset only; customerIDs are synthetic.
  No personal data, credentials or client data in the repo.
- **Sharing link:** the temporary Muse file link for the dashboard is
  public to anyone with the link and expires 31 Dec 2026. Do not use
  this method for real client data.
- **Auth:** none in Phase 1 demo by design. Do not put real client
  data into this dashboard; Phase 2 adds login, workspace isolation
  and role checks (SRS AUTH-01..03) before any client use.

## Known gaps / not yet done
1. GitHub repository creation via connector failed with 403
   (integration cannot create repos). Owner must create
   `retainiq-churn-analytics` (public, empty) and grant the Muse
   GitHub App access to it; then text files can be pushed.
   PNG charts are binary and cannot go through the snapshot push;
   upload them via GitHub web or accept README image link pending.
2. Power BI `.pbix` not built (no Windows/Power BI here); DAX guide ready.
3. Permanent website hosting not set up; current link is temporary.
   Options: GitHub Pages after repo creation, Netlify, or Muse space.
4. Dependency versions unpinned in requirements.txt; pin before
   client pilot for reproducibility.
5. No automated test suite yet; pipeline rerun + KPI cross-check is
   the current regression test. Add pytest in Phase 2.

## Verdict
Phase 1 demo is working, reproducible and safe to share as a portfolio
project with sample data. It is **not** client-ready for real data
until Phase 2 auth, isolation, hosting and data terms exist.
