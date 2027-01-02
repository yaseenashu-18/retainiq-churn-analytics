# RetainAI — AI Retention Copilot

**Live platform: [retainai.duckdns.org](https://retainai.duckdns.org)** · App: [retainai.duckdns.org/app](https://retainai.duckdns.org/app)

![CI](https://github.com/yaseenashu-18/retainiq-churn-analytics/actions/workflows/ci.yml/badge.svg)

RetainAI is a live, multi-tenant SaaS platform that helps a business
keep its customers. Upload a customer CSV from any industry and
RetainAI shows who is likely to leave, why, how much revenue is at
risk, who is most saveable and what to do next — then the team acts
inside the same platform: assignments, retention playbooks, Gmail
outreach, outcomes, and measured revenue saved.

An AI copilot, **Ask RetainAI**, answers questions from the live
workspace data and executes tasks by chat — assign customers, launch
saved mails, launch and approve playbooks — with a full audit trail.

## Why this is not a plain churn-prediction project

Most churn projects stop at a model and an accuracy score. RetainAI
is the full product around the model:

- **Next-best-action / saveability** — not only "who will churn",
  but who can still be saved and the recommended action per customer.
- **Revenue saved, measured** — counted only from real
  Renewal Confirmed outcomes, valued at each customer's own charge.
- **Risk-shift (drift) monitoring** — every upload is compared with
  the previous one: distribution shift and average-risk change.
- **Explainability in plain English** — top churn drivers per
  customer, no model jargon in the client UI.
- **Agentic copilot** — Ask RetainAI executes platform tasks, not
  just Q&A.
- **Real multi-tenant SaaS** — organisations, role hierarchy
  (Owner / Admin / Analyst / Viewer), owner console, announcements,
  audit log, upload history with Restore & Resume, per-client Gmail
  sending.
- **No mock data** — every value is computed from the uploaded CSV,
  with a clean empty state before upload. Industry and columns are
  auto-detected; every field is profiled with a conclusion.

## Ask RetainAI — fine-tuned open-source model

Ask RetainAI does not depend on a single API. The answer chain is:

```
deterministic actions → Gemini → fine-tuned local model → grounded fallback
```

- **Fine-tuned model (v1, deployed):** Qwen2.5-0.5B-Instruct,
  LoRA fine-tuned (r=16) on 3,043 training examples covering
  workspace questions, workflow actions, unseen-industry CSVs,
  missing-column honesty and secret refusals — in English and
  Hinglish. Final train loss **0.292**, mean token accuracy
  **88.5%**. Exported to GGUF (Q4_K_M, ~380 MB) and served
  internally with llama.cpp on the same server.
- **Grounded, not guessing:** answers use live workspace context,
  and a numeric grounding guard rejects any amount that is not in
  the real data.
- Gemini remains the primary LLM for rich answers; if it is
  unavailable, the fine-tuned model takes over, and a deterministic
  grounded fallback guarantees an honest answer.

## Features

- Overview: active / at-risk customers, revenue at risk, expected
  retention, next-best-action focus, revenue saved, risk-shift
  check, 10-band risk distribution, top churn drivers
- High-Risk customers with saveability, recommended action,
  assignment and outcome tracking
- Segments with net revenue retention
- Retention playbooks (human and autonomous, with cooldowns)
- Team & Outreach: task queues, AI outreach templates, saved mails,
  per-organisation Gmail sending
- Data & Upload: AI CSV understanding, every-field profiling,
  upload history, Restore & Resume
- Users & Roles, audit log, notifications, reports, feedback
- Owner console: organisations, plans, suspend/activate,
  announcements, platform health
- Light / dark theme across the whole platform

## Architecture

```
Browser (static dashboard, Caddy)
        │  HTTPS
        ▼
FastAPI API ── PostgreSQL (row-level security per organisation)
   │    ├──── Keycloak (OIDC auth, roles, MFA for master admin)
   │    ├──── Valkey (cache / queues)
   │    ├──── Garage (S3-compatible object storage)
   │    └──── Workers (ingest + training)
   ├─ ML: calibrated XGBoost + SHAP reasons, saveability score
   └─ LLM: Gemini + fine-tuned Qwen2.5-0.5B (llama.cpp, GGUF)
Deployed with Docker Compose on AWS EC2 (Mumbai).
```

## Security

- Tenant isolation: organisation identity from the database, never
  from the client; PostgreSQL row-level security
- Keycloak OIDC (RS256/JWKS), role-based permissions, Viewer
  read-only, master-admin MFA (TOTP)
- Hash-chained, append-only audit log
- Auth rate limiting, hashed single-use password-reset tokens,
  session revocation on reset
- Security headers (HSTS, nosniff, frame/referrer/permissions
  policy), no permissive CORS
- Secrets only in server environment; never stored or shown in UI

## Tech stack

Python · FastAPI · XGBoost · SHAP · scikit-learn · Gemini ·
Qwen2.5-0.5B LoRA fine-tune · llama.cpp · PostgreSQL (RLS) ·
Keycloak · Valkey · Garage S3 · Docker · Caddy · AWS EC2 ·
GitHub Actions CI

## Quality

- **70 tests passing, 3 skipped** — API, RBAC, tenant isolation,
  ML behaviour, revenue-saved / saveability / drift, Ask fallback,
  security cleanup
- CI on every push: ruff lint, pytest, Docker builds
- Live health endpoint monitored; every dashboard value verified
  against real uploaded data

## Where it started

Phase 1 analysis on IBM Telco Customer Churn (7,043 customers):
churn 26.54%, revenue at risk 30.5% of monthly revenue, XGBoost
ROC-AUC 0.840 held-out, SHAP drivers Contract / tenure /
InternetService / MonthlyCharges. That analysis grew into the live
platform above.

![Dashboard overview](reports/charts/00_dashboard_overview.png)

## Honest limitations

- Saveability is a heuristic score (peaks at mid-high risk), not a
  causal uplift estimate — labelled as such in the product.
- Revenue saved is measured from team-confirmed outcomes, not a
  controlled experiment.
- Driver associations are not causation.
- The fine-tuned 0.5B model is a grounded fallback, not a
  replacement for a frontier LLM.

## Author

**Mohammed Yaseen** — B.Tech CSE (AI & ML), Parul University.
GitHub: [yaseenashu-18](https://github.com/yaseenashu-18) ·
Kaggle: [yaseenashu](https://www.kaggle.com/yaseenashu) ·
LinkedIn: [yaseenashu18](https://www.linkedin.com/in/yaseenashu18)
