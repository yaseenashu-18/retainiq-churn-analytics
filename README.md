# RetainAI — AI Retention Copilot (Multi-tenant SaaS)

**Live platform: https://retainai.duckdns.org** · App: https://retainai.duckdns.org/app

![CI](https://github.com/yaseenashu-18/retainiq-churn-analytics/actions/workflows/ci.yml/badge.svg)

RetainAI is a live, multi-tenant AI retention copilot. A business
uploads its customer CSV (any industry) and RetainAI shows who is
likely to leave, why, how much revenue is at risk, **who is most
saveable and what to do next** — then the team acts inside the same
platform: assignments, playbooks, Gmail outreach, outcomes, and
measured revenue saved. Ask RetainAI (LLM copilot) answers from live
workspace data and executes tasks by chat (assign customers, launch
saved mails, launch/approve playbooks).

## What makes it different from a churn-prediction notebook

- **Next-best-action / saveability** — not only "who will churn",
  but who can still be saved and the recommended action per customer.
- **Revenue saved, measured** — counted only from real
  Renewal Confirmed outcomes, valued at each customer's own charge.
- **Risk-shift (drift) monitoring** — every upload is compared with
  the previous one (distribution shift + average-risk change).
- **Explainability in plain English** — top drivers per customer.
- **Agentic copilot** — Ask RetainAI executes platform tasks, with
  audit trail, not just Q&A.
- **Real SaaS** — organisations, role hierarchy (Owner/Admin/
  Analyst/Viewer), owner console, announcements, audit log,
  upload history with Restore & Resume, per-client Gmail sending.
- **No mock data** — every value is computed from the uploaded CSV;
  clean empty state before upload.

## Architecture

```
Browser (static dashboard, Caddy)
        │  HTTPS
        ▼
FastAPI API ── PostgreSQL (row-level security per organisation)
   │    ├──── Keycloak (OIDC auth, roles)
   │    ├──── Valkey (cache / queues)
   │    ├──── Garage (S3-compatible object storage)
   │    └──── Workers (ingest + training)
   ├─ ML: calibrated XGBoost + SHAP reasons, saveability score
   └─ LLM: Gemini (Ask copilot, AI CSV understanding,
           AI outreach templates) — one platform-level key
Deployed with Docker Compose on AWS EC2 (Mumbai).
```

## Tech stack

Python · FastAPI · XGBoost · SHAP · scikit-learn · Gemini LLM ·
PostgreSQL (RLS) · Keycloak · Valkey · Garage S3 · Docker ·
Caddy · AWS EC2 · GitHub Actions CI (ruff + pytest + Docker builds)

## Try the demo

1. Open https://retainai.duckdns.org/app and create an organisation.
2. Upload any customer CSV in **Data & Upload** (an ID column, a
   churn/outcome column if you have one, and a monthly spend column
   unlock revenue views).
3. Overview fills with risk distribution, revenue at risk,
   next-best-action focus, revenue saved and risk-shift check.
4. Open **High-Risk**, assign a customer, resolve with an outcome —
   revenue saved updates from the real outcome.
5. Ask RetainAI: "assign top 20", "launch all saved mails",
   "launch playbook".

## Repository structure

```
production/   live platform: app/ (FastAPI+ML), dashboard/,
              docker-compose, Caddy, Keycloak, workers
tests/        pytest suite (API, RBAC, tenant isolation, ML,
              revenue-saved / saveability / drift)
docs/         PRD, SRS, architecture, security audits, runbooks
src/ sql/     original Telco churn analysis (Phase 1)
reports/      findings, charts, model metrics
```

## Run tests

```bash
pip install -r production/requirements.txt ruff pytest
ruff check production/app tests --select E,F --ignore E501
python -m pytest tests -q
```

## Phase 1 analysis (where it started)

IBM Telco Customer Churn (7,043 customers): churn 26.54%, revenue
at risk 30.5% of monthly revenue, XGBoost ROC-AUC 0.840 held-out,
SHAP drivers Contract / tenure / InternetService / MonthlyCharges.
Full findings in `reports/` and `docs/`.

![Dashboard overview](reports/charts/00_dashboard_overview.png)

## Honest limitations

- Saveability is a heuristic score (peaks at mid-high risk), not a
  causal uplift estimate — labelled as such in the product.
- Revenue-saved is measured from team-confirmed outcomes, not a
  controlled experiment.
- Associations in drivers are not causation.

## Author

Mohammed Yaseen — B.Tech CSE (AI & ML), Parul University.
GitHub: [yaseenashu-18](https://github.com/yaseenashu-18) ·
Kaggle: [yaseenashu](https://www.kaggle.com/yaseenashu)
