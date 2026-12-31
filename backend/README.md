# RetainAI Backend — Industry Architecture

Implemented and tested modules (`backend/retainiq/`):

| Layer | Module | What it does |
|---|---|---|
| Feature store | `feature_store.py` | Centralized feature events in SQLite, latest-value materialization, point-in-time-correct retrieval for training |
| Pipelines | `pipeline.py` | Automated ingest → feature store → train → shadow register → drift check → promote |
| Models | `models.py` | XGBoost + sigmoid probability calibration (Brier/ECE reported), causal uplift T-learner with persuadable/do-not-treat segments |
| MLOps | `registry.py`, `drift.py` | Champion/shadow registry, promotion blocked if shadow AUC < champion, shadow disagreement measurement, PSI drift detection with retrain trigger |
| Agentic reporting | `reporting.py` | SHAP drivers + KPIs + uplift + drift → natural-language executive report with actions; reports only computed evidence |
| CRM loop | `webhooks.py` | Outbound scored-customer/task pushes and inbound outcome events, both HMAC-SHA256 signed, retries with backoff |
| Governance | `governance.py` | RBAC (admin/analyst/viewer/crm_system), immutable hash-chained audit log with verification |
| Observability | `observability.py` | Counters, p50/p95 latency, health checks |
| API | `api.py` | Stdlib HTTP API: `/health`, `/metrics`, `/score`, `/webhook/crm`, role-checked and audited |

## Verified
- Unit tests: `tests/test_backend.py` — 6 tests pass (feature store
  point-in-time, audit chain + RBAC, calibration + uplift, drift +
  registry promotion block, webhook signatures + NL report,
  end-to-end pipeline).
- Live demo run on IBM Telco: 7,043 entities, 126,774 feature events,
  calibrated model AUC 0.8425, precision 0.6738, recall 0.5027,
  Brier 0.1362, ECE 0.0177, promoted to champion, audit chain verified.

## Production path (next, needs cloud accounts)
1. Feature store → Feast/Tecton or Postgres + Redis online store.
2. Pipelines → scheduled Airflow/Prefect jobs with data contracts.
3. Models → MLflow registry, Kubernetes shadow/canary serving.
4. Auth → OAuth/JWT + per-client workspace isolation in front of RBAC.
5. Observability → OpenTelemetry traces, Prometheus/Grafana, alerting.
6. CRM → HubSpot/Salesforce/Zoho connectors using the webhook contract.
7. Compliance → encryption at rest, data retention/deletion jobs,
   regional hosting, SOC 2 controls.

The interfaces above are deliberately the production contracts, so each
layer can be swapped for its cloud equivalent without changing callers.
