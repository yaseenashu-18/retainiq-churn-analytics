# Client Product Vision — Retention Analytics Platform

**Version:** 1.0 · **Date:** 29 Dec 2026
**Working name:** RetainIQ (alternatives: ChurnGuard, Retainly Analytics)
**Idea:** Grow the telecom churn portfolio project into a sellable,
multi-industry customer retention application that a client can log
into, connect their data to, and see live churn risk, revenue at risk
and recommended retention actions.

## 1. Positioning
Not "a churn model". The product promise is:
> "Know which customers will leave, why, how much revenue is at risk,
> and what to do about it — updated automatically from your own data."

That promise works in every subscription/repeat-purchase business.

## 2. Industries and how churn is defined in each
| Industry | Churn definition | Key signals |
|---|---|---|
| Telecom | Cancels connection | Contract, tenure, charges, complaints, network issues |
| SaaS / software | Cancels or stops renewing subscription | Logins, feature usage, seats, support tickets, payment failures |
| Banking / fintech | Closes account or goes inactive | Balance trend, transactions, app activity, product holdings |
| E-commerce | No repeat purchase in X days | Recency, frequency, basket value, returns, delivery experience |
| Edtech | Drops course / does not renew | Attendance, assignment completion, login streaks, payment status |
| OTT / media | Cancels subscription | Watch time, content completion, plan type, payment failures |
| Insurance | Does not renew policy | Premium, claims experience, tenure, agent interaction |
| Gym / local subscription | Does not renew membership | Visit frequency, plan type, payment failures |

The engine stays the same; each industry gets a template: churn
definition, default KPIs, feature list, dashboard layout, playbooks.

## 3. Client-facing product features
### Core (V1, sellable pilot)
1. **Login + workspace** per client (their data never mixes).
2. **Data connection:** CSV/Excel upload first; then database/CRM/API sync.
3. **Auto data cleaning + quality report** (missing, duplicates, bad types).
4. **Live dashboard:** customers, churn %, revenue at risk, trend over time,
   segment breakdowns, filters.
5. **Churn prediction:** every customer scored daily (probability + risk band).
6. **Why-risk explanations:** top reasons per customer/segment (SHAP).
7. **High-risk customer list:** exportable (CSV/Excel) for the client's team.
8. **Retention playbooks:** recommended action per segment
   (offer, call, support fix, plan change) with estimated revenue saved.
9. **Alerts:** email/WhatsApp alert when high-value customers turn high-risk
   or churn % crosses a threshold.
10. **Reports:** one-click PDF/Excel monthly retention report.

### Later (V2)
- CRM integrations (HubSpot, Zoho, Salesforce), billing (Razorpay/Stripe),
  product analytics events, campaign sending + A/B testing of offers,
  multi-user roles, audit logs, white-label branding, billing/subscription
  for the product itself.

## 4. "Real-time" — honest definition
Clients say real-time; what they actually need is **fresh enough to act**.
- **Pilot:** scheduled sync (daily/hourly) + dashboard refresh. Enough for
  almost every churn use case, because churn risk changes over days, not seconds.
- **V1:** webhook/API updates for key events (payment failed, cancellation
  request, support ticket) so alerts fire within minutes.
- **V2 (only if a client pays for it):** event streaming pipeline.
Do not sell true streaming before a client needs it; it multiplies cost
and complexity without improving retention decisions.

## 5. Product architecture (practical, not over-engineered)
```
Client data sources
  CSV/Excel upload · CRM · Billing · Product events · Database
        │
        ▼
Ingestion API (FastAPI) ──► validation + cleaning jobs
        │
        ▼
PostgreSQL (per-client workspace data, KPIs, scores)
        │
        ├──► ML scoring service (Python, XGBoost, SHAP)
        │      scheduled daily + on-demand rescore
        │
        ├──► Web app (Next.js/React dashboard, auth, roles)
        │
        └──► Alerts + reports (email/WhatsApp, PDF/Excel export)
Deployment: Docker on a cloud VM / managed platform; HTTPS; backups.
```
Stack rationale: Next.js for a professional client UI, FastAPI because
the ML/data code is Python, PostgreSQL because client data is relational,
Supabase is an acceptable shortcut for auth + Postgres in the pilot.

## 6. Security and trust (required before charging a client)
- Per-client data isolation; role-based access (admin, manager, viewer).
- Encryption in transit (HTTPS) and at rest; daily backups.
- No client data used to train other clients' models without written consent.
- Data deletion/export on request; clear privacy terms.
- Audit log of logins, exports and data changes (V1.5).

## 7. How to sell it (pilot-first, not SaaS-first)
1. **Demo:** show the telecom dashboard + one other industry template
   (e.g. SaaS or edtech) with sample data. Sell the outcome, not the model.
2. **Paid pilot (2–4 weeks):** connect the client's real data, deliver
   dashboard + high-risk list + retention recommendations. Fixed price.
3. **Monthly plan:** automatic refresh, scoring, alerts and monthly report.
   Price by customer count / data volume, not by features alone.
4. **Proof metric:** agree upfront how success is measured
   (e.g. churn % reduction, revenue saved from retained high-risk customers).
Never promise a guaranteed churn reduction; promise visibility, targeting
and measurement.

## 8. Build roadmap
| Phase | What | Purpose |
|---|---|---|
| Phase 1 (now) | Telecom portfolio MVP: SQL, Python, Power BI, XGBoost, report | Resume + demo foundation |
| Phase 2 | Web app MVP: login, CSV upload, dashboard, scoring, export | Client-demoable product |
| Phase 3 | One industry template beyond telecom + alerts + PDF report | First paid pilot |
| Phase 4 | CRM/billing connectors, roles, multi-client workspaces | Repeatable sales |
| Phase 5 | Webhook real-time events, campaign A/B testing, billing | SaaS scale |

## 9. What stays from the current project
The analysis engine is already the product core: cleaning, KPI SQL,
segmentation, churn model, SHAP explanations, revenue-at-risk logic and
recommendations. The product work adds: user interface, client data
connection, automation, security and packaging. Nothing built in
Phase 1 is wasted.

## 10. Risks and honest limits
- Client data quality is the biggest risk; onboarding must include a
  data-quality check before promising results.
- A model trained on telecom data does not transfer to another industry;
  each client/industry needs its own training data and churn definition.
- Retention impact depends on the client's actions; the product targets
  and measures, it does not retain customers by itself.
- Selling requires support, contracts and data-protection responsibility;
  start with one pilot client, not public SaaS launch.
