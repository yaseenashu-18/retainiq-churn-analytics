# PRD — RetainAI: Customer Retention Analytics Platform

**Version:** 2.0 (client product) · **Date:** 29 Dec 2026 · **Owner:** Mohammed Yaseen
**Status:** Product definition — portfolio MVP is Phase 1, sellable client product is the goal
**Related:** 02-SRS.md · 03-Architecture.md · 04-UI-UX.md · 05-Development-Plan.md · 06-Client-Product-Vision.md

## 1. Product summary
RetainAI is a multi-industry customer retention platform. A client
connects their customer data and gets a live dashboard answering:
which customers will leave, why, how much revenue is at risk, and what
retention action to take first — updated automatically, with alerts
when high-value customers turn high-risk.

Promise: **"Know who will leave, why, and what to do about it — before
they leave."** The product sells visibility, targeting and measurement,
never a guaranteed churn reduction.

## 2. Problem
Subscription and repeat-purchase businesses lose customers silently.
Teams usually learn about churn after it happens, retention offers go
to everyone or no one, and nobody can state the revenue at risk.
Existing BI tools show history; they do not predict churn, explain it,
or prioritise retention action per customer.

## 3. Target customers and users
**Buyers:** founders/heads of growth, retention, customer success or
revenue at telecom, SaaS, fintech, e-commerce, edtech, OTT, insurance
and subscription businesses (SMB to mid-market first).

| User | Need |
|---|---|
| Business owner / CXO | Churn %, revenue at risk, trend, ROI of retention actions |
| Retention / CS manager | High-risk list with reasons, playbooks, alerts, exports |
| Analyst / ops | Data connection status, quality report, model performance |
| Admin | Workspace, users, roles, billing, data controls |

## 4. Industry templates
The engine is industry-agnostic; each template defines churn, KPIs,
signals and playbooks. Launch templates: **Telecom** (proven in
Phase 1) and **SaaS/subscription**. Next: e-commerce repeat purchase,
edtech, fintech inactivity, OTT, insurance renewal.
A model trained on one industry/client is never reused for another;
each client gets training on their own data.

## 5. Goals
1. Client connects data (upload first, connectors later) and sees a
   working churn dashboard without analyst help.
2. Every customer is scored for churn risk on a schedule, with reasons.
3. Revenue at risk is quantified and tracked over time.
4. Retention actions are prioritised by expected revenue impact and
   their outcomes are measurable.
5. One paid pilot client proves value before SaaS scale-up.

## 6. Core features
### Phase 1 — Portfolio/demo foundation (current build)
Telecom dataset analysis: SQL KPIs, Python EDA, Power BI dashboard,
XGBoost churn model with SHAP, recommendations report, GitHub repo.
Purpose: proof of engine + sales demo + resume.

### Phase 2 — Client MVP (sellable pilot)
1. Account signup/login, one workspace per client, role-based access.
2. CSV/Excel upload with mapping wizard + data-quality report.
3. Industry template selection (telecom, SaaS/subscription).
4. Live web dashboard: KPI cards, trends, segments, filters.
5. Scheduled churn scoring (daily) with probability, risk band, reasons.
6. High-risk customer list with search, filters, CSV/Excel export.
7. Retention playbooks per segment with estimated revenue saved.
8. Email alerts: high-value customer turns high-risk; churn threshold crossed.
9. Monthly PDF/Excel retention report.
10. Admin settings: users, data refresh schedule, alert thresholds.

### Phase 3 — Growth
CRM/billing connectors (HubSpot, Zoho, Razorpay, Stripe), webhook
event updates (payment failed, cancellation request), WhatsApp alerts,
campaign sending + A/B testing, multi-workspace, white-label,
product billing/subscription, audit logs.

## 7. Real-time definition
- Phase 2: scheduled sync (daily/hourly) + on-demand refresh/rescore.
- Phase 3: webhook events update risk/alerts within minutes.
- True event streaming only when a paying client requires it.
Churn risk changes over days; freshness is sold as "always current
enough to act", not milliseconds.

## 8. MVP scope (Phase 2) and out of scope
In: single-workspace-per-client web app, upload-based data, two
templates, dashboard, scoring, explanations, export, email alerts, report.
Out: native mobile apps, custom CRM replacement, automated discount
issuing, guaranteed-outcome claims, on-premise deployment, true streaming.

## 9. User stories
- As an owner, I see churn %, revenue at risk and trend on login.
- As a retention manager, I filter high-risk customers by value/segment
  and export the list for outreach today.
- As a retention manager, I see *why* a customer is high-risk before calling.
- As an admin, I upload fresh data and see quality issues before they
  corrupt KPIs.
- As a client, my data is isolated, exportable and deletable on request.

## 10. Success metrics
| Metric | Target |
|---|---|
| Time to first dashboard | Under 30 minutes from data upload |
| Scoring coverage | 100% of active customers scored each run |
| Model quality | ROC-AUC + recall/precision reported per client; beats baseline |
| Alert usefulness | Alerts only for defined high-value/threshold events; no spam |
| Pilot success | Agreed metric measured (churn % trend, revenue retained) over pilot |
| Retention of RetainAI clients | Pilot converts to monthly plan |

## 11. Pricing direction (validate with first pilot)
Paid pilot (fixed fee, 2–4 weeks: setup + dashboard + recommendations),
then monthly plan priced by active customer count/data volume.
No free unlimited tier; demo uses sample data only.

## 12. Assumptions
- Clients can export customer data (CSV/Excel at minimum).
- Churn label or a definable inactivity window exists per client.
- Cloud hosting is acceptable to pilot clients; data terms are agreed in writing.

## 13. Risks
| Risk | Mitigation |
|---|---|
| Poor client data quality | Quality report + onboarding check before promises |
| No churn labels | Inactivity-based churn definition per template |
| Overpromising impact | Contract sells visibility/targeting/measurement |
| Data-protection responsibility | Isolation, encryption, deletion/export, written terms |
| Building SaaS before demand | Pilot-first; Phase 3 only after a paying client |
| Support burden | One pilot at a time; documented onboarding |

## 14. Acceptance criteria (Phase 2 MVP)
- [ ] New client can sign up, create workspace, upload data, see dashboard.
- [ ] KPIs match source-data calculations; refresh updates them.
- [ ] All customers scored with probability, band and top reasons.
- [ ] High-risk list filters/exports correctly.
- [ ] Alerts fire on defined events and only those events.
- [ ] Report exports with correct numbers.
- [ ] Client A cannot access Client B data in any test.
- [ ] Demo workspace with sample data works without client data.
