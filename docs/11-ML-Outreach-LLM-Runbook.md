# RetainIQ ML + OSS Outreach + $0 LLM — Runbook

Zero-trust preserved: RLS, hash-chained audit, SHA-256 artifacts,
org-scoped everything. No DDL change required — anomaly flags,
root-cause themes and contact feedback land in feature_events
(point-in-time, RLS) with audit entries.

## 1. Anomaly detector (POST /events)
production/app/anomaly.py — robust median/MAD z-score per event
type. Normal noise filtered (no re-score job); adverse spikes and
cold-start adverse events trigger immediate re-scoring. Response
includes anomaly {anomaly, z_score, reason, trigger_rescore}.

## 2. NLP feedback clusterer (POST /customers/{id}/contact)
production/app/feedback_cluster.py — TF-IDF + KMeans clustering of
rep notes with keyword-theme fallback (billing_price,
service_quality, competitor_switch, support_experience,
product_fit, relocation_life). Contact logging auto-tags
root_cause_theme; mandatory outcome + root-cause note enforced.

## 3. Open-source outreach (OUTREACH_PROVIDER)
- whatsapp_oss: WAHA/Evolution API webhook adapter.
  WHATSAPP_OSS_URL, WHATSAPP_OSS_API_KEY, WHATSAPP_OSS_SESSION.
- smtp: local SMTP driver. SMTP_HOST/PORT/USER/PASSWORD/FROM/TLS.
- tel:/mailto:/wa.me action links for rep devices; every contact
  logged with mandatory outcome + root-cause note.
- twilio/vonage remain optional paid adapters.

## 4. $0 LLM defaults (POST /ask)
Presets in production/.env.example:
- Primary: Google AI Studio Gemini Flash free tier
  (LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai,
  LLM_MODEL=gemini-2.0-flash)
- Secondary: Groq free tier
  (LLM_BASE_URL=https://api.groq.com/openai/v1,
  LLM_MODEL=llama-3.3-70b-versatile)
PII masking strips emails/phones/names before any external call.
Missing key, HTTP 429 or network error falls back automatically
to the deterministic grounded template — /ask never fails.

## Verify
python -m unittest tests.test_ml_outreach_llm tests.test_updates
