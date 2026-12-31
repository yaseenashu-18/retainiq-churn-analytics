# System Architecture — RetainAI Retention Analytics Platform

**Version:** 2.0 (client product) · **Date:** 29 Dec 2026
Principle: smallest architecture that can be sold to a pilot client
safely, then scaled. No microservices, no streaming platform, no
Kubernetes until revenue demands it.

## 1. Phases
| Phase | Architecture |
|---|---|
| P1 Portfolio/demo | CSV + Python + SQLite + Power BI + XGBoost/SHAP + GitHub (current build) |
| P2 Client MVP | Web app + API + PostgreSQL + scheduled scoring + email alerts, single deployment, multi-workspace |
| P3 Growth | Connectors, webhooks, campaign/A-B layer, billing, audit logs; scale workers/DB as needed |

Phase 1 code (cleaning, KPI logic, model, SHAP) becomes the engine
inside Phase 2; it is not thrown away.

## 2. Recommended tech stack (P2)
| Layer | Choice | Why |
|---|---|---|
| Frontend | Next.js (React) + TypeScript | Professional client UI, fast dashboard development |
| Charts | Recharts / ECharts | Interactive, filterable visuals in-app |
| Backend API | FastAPI (Python) | ML/data code is Python; one language for engine + API |
| Database | PostgreSQL (Supabase acceptable for pilot) | Relational client data, workspace isolation, auth shortcut |
| Auth | Supabase Auth or Auth.js + server-side role checks | Do not hand-roll password security |
| ML | scikit-learn + XGBoost + SHAP | Proven in P1; per-client models |
| Jobs | Scheduled worker (cron + queue, e.g. Celery/RQ or platform scheduler) | Daily sync/scoring/alerts |
| Files | Object storage (S3-compatible) for uploads/exports/reports | Keeps DB lean |
| Email alerts | Transactional email provider (e.g. Resend/SES) | Deliverability |
| Deployment | Docker on one cloud VM / managed platform, HTTPS, backups | Cheap, understandable, enough for pilot |

## 3. System components (P2)
```
Client sources
  CSV/Excel upload · (P3: CRM · Billing · DB · Webhooks)
        │
        ▼
Next.js web app ──► FastAPI API ──► Auth + role checks
        │                │
        │                ├──► Ingestion service
        │                │      mapping, validation, quality report
        │                ├──► KPI service (template formulas, SQL)
        │                ├──► Scoring service (train/score, SHAP)
        │                └──► Alerts + reports service
        │                │
        ▼                ▼
   Dashboard UI     PostgreSQL (workspaces, customers, KPIs,
                    scores, alerts, audit) + Object storage
                         ▲
              Scheduled worker: refresh → rescore → alerts → report
```

## 4. Data model (core tables)
- `workspaces` (client, template, timezone, settings)
- `users` + `workspace_members` (role per workspace)
- `data_sources` (upload/connector, schedule, last status)
- `customers` (workspace_id, customer_id, plan, tenure/start,
  monthly_revenue, status, template signal fields as typed columns
  + JSONB for template extras)
- `kpi_snapshots` (date, churn %, revenue, revenue at risk, segments)
- `model_versions` (workspace, trained_at, metrics, threshold, bands)
- `scores` (customer, probability, risk_band, top_reasons, scored_at)
- `alerts` (rule, event, sent_at, suppressed duplicates)
- `exports` / `reports` (file refs, created_by, created_at)
Every client-data table carries `workspace_id`; every query filters by
it. This is the isolation boundary (SRS AUTH-02).

## 5. APIs (REST, workspace-scoped)
- Auth/session via chosen auth provider; API verifies role per endpoint.
- `POST /workspaces/{id}/uploads` — upload + mapping + quality report
- `GET /workspaces/{id}/kpis` · `GET .../segments` · `GET .../trend`
- `GET /workspaces/{id}/customers?risk=high&segment=...` — high-risk list
- `POST /workspaces/{id}/score` — trigger rescore; `GET .../scores/status`
- `GET/PUT /workspaces/{id}/alerts/settings`
- `POST /workspaces/{id}/reports` — generate PDF/Excel report
- `GET /workspaces/{id}/export` · `DELETE /workspaces/{id}/data`
- P3: `POST /webhooks/{source}` — payment/cancellation/ticket events.

## 6. Data flow
1. Client uploads/connects data → validation + quality report →
   cleaned customers stored per workspace.
2. KPI service computes template KPIs into snapshots (trend history).
3. Worker trains/scores on schedule → scores + reasons stored.
4. Dashboard reads KPIs/scores only (fast); filters are server queries.
5. Alert rules evaluate after each refresh/score → email if triggered.
6. Reports/exports generated from the same KPI/score tables, so every
   surface shows identical numbers.

## 7. Real-time path
P2 scheduled refresh (daily/hourly) + on-demand. P3 webhooks update
single-customer records and re-evaluate alerts within minutes.
Streaming infrastructure is explicitly deferred until a paying client
requires sub-minute updates.

## 8. Security
HTTPS, encryption at rest, hashed passwords via auth provider,
server-side authorization, workspace isolation tests, secrets in env
config, daily backups + restore test, least-privilege DB access,
no client data in logs, deletion/export support (SRS FR-21).

## 9. Deployment and environments
- Dev (local Docker), staging (demo workspace, sample data), production.
- One production deployment serves all pilot workspaces; per-client
  deployment only if a contract requires it.
- Migrations versioned; deploys must not lose client data; rollback plan
  documented before first paying pilot.

## 10. Monitoring
Uptime check, API error tracking, job success/failure alerts to owner,
scoring/refresh status per workspace visible to Admin, stale-data
banner in UI when refresh fails. Formal SLA only at SaaS stage.

## 11. Scalability path
Pilot: one VM + managed Postgres handles multiple SMB clients.
Growth levers in order: bigger DB/worker, read caching for dashboard,
queue-based scoring per workspace, object-storage exports, then
service split only if a measured bottleneck appears.

## 12. Key decisions
| Decision | Reason |
|---|---|
| Upload-first, connectors later | Fastest path to a paid pilot; every client can export CSV |
| Per-client models | Churn drivers differ by business; also a trust/privacy feature |
| KPI snapshots table | Trend history + identical numbers everywhere |
| No streaming in MVP | Cost/complexity without retention benefit |
| Supabase allowed for pilot | Auth + Postgres speed; portable to plain Postgres later |
