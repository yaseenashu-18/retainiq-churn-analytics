# RetainAI Live Dynamic Upgrade — Migration Plan

Audit basis: production/app/main.py routes, db.py repositories,
schema.sql (RLS/audit), model_service UBJSON/S3, workers, dashboard
index.html (Lexend, cards, sidebar/mobile tabs). CSV batch upload,
RLS, hash-chained audit and SHA-256 artifacts unchanged.

## Files created
- production/app/events.py — real-time event ingestion into the same
  point-in-time feature store; immediate re-score job. Kafka-ready
  handler (webhook today, consumer calls same function).
- production/app/semantic.py — RFM/engagement semantic mapping,
  schema-drift validation, INR/currency normalization.
- production/app/intelligence.py — conversational SHAP/uplift layer;
  LLM when configured, grounded template otherwise.
- production/app/outreach.py — Twilio/Vonage SMS/WhatsApp/call,
  mandatory outcome + root-cause logging, feedback as feature events.
- production/app/orchestration.py — intervention state machine
  (sent→delivered→opened→responded/ignored→escalated→resolved),
  SLA escalation, CRM outcome sync callback.
- production/app/treatment.py — uplift-based treatment assignment
  with closed-loop bandit re-weighting.
- tests/test_updates.py — coverage for all six updates.

## Files modified
- production/app/main.py — endpoints: POST /events,
  /mapping/preview, /ask, /customers/{id}/contact, /crm/callback,
  /recommendations. All JWT + RBAC + org-scoped; audit written.
- production/dashboard/index.html — final UI retained; mapping
  review, ask box and contact actions call the new endpoints
  (clean business language only, dark/light via existing tokens).

## Database
No new tables required: events, contact feedback and CRM outcomes
land in feature_events (point-in-time, RLS) with audit entries;
intervention state persists via jobs/audit. RLS and audit triggers
unchanged. Optional future tables: interventions, mappings.

## New environment variables
- LLM_API_KEY, LLM_MODEL, LLM_BASE_URL (optional; template fallback)
- OUTREACH_PROVIDER=twilio|vonage
- TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER
- VONAGE_API_KEY, VONAGE_API_SECRET, VONAGE_FROM
- Existing webhook/org secrets unchanged (encrypted at rest).

## Rollout
1. Deploy API + workers (events re-score via existing queue).
2. Enable mapping preview in upload onboarding; confirm mappings.
3. Configure outreach provider; train team on mandatory notes.
4. Point CRM callbacks to /crm/callback with org webhook secret.
5. Monitor audit log + intervention SLA escalations.
