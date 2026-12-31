# SRS — RetainAI: Customer Retention Analytics Platform

**Version:** 2.0 (client product) · **Date:** 29 Dec 2026
Every requirement is testable. Phase tags: [P1] portfolio foundation,
[P2] client MVP, [P3] growth. Untagged = all phases.

## 1. User roles and permissions
| Role | Permissions |
|---|---|
| Super Admin (RetainAI owner) | Platform config, templates, client workspaces support access (logged) |
| Client Admin | Workspace settings, users/roles, data connections, billing, delete/export data |
| Manager | Dashboard, high-risk lists, playbooks, alerts, reports, exports |
| Viewer | Dashboard and reports only; no export, no settings |
| Demo user | Sample-data workspace only; no real client data |

- **AUTH-01 [P2]** Email/password signup with verification; password
  reset via email link. Passwords stored only as secure hashes.
- **AUTH-02 [P2]** Every data query is scoped to the user's workspace;
  cross-workspace access returns not-found/forbidden in tests.
- **AUTH-03 [P2]** Role checks enforced server-side on every endpoint,
  not only hidden in the UI.
- **AUTH-04 [P3]** SSO (Google) and audit log of logins/exports/changes.

## 2. Functional requirements
### Data onboarding
- **FR-01 [P1]** Raw dataset is stored read-only; transforms happen in code.
- **FR-02 [P2]** Client uploads CSV/Excel; system detects columns and
  offers a mapping wizard to the template schema (customer id, signup/
  tenure, plan/contract, charges/revenue, status/churn, key signals).
- **FR-03 [P2]** Upload produces a data-quality report: rows, missing
  per column, duplicates, invalid values, date ranges. Blocking errors
  stop import with a clear message; warnings allow import.
- **FR-04 [P2]** Re-upload/refresh replaces or appends per client choice,
  with row counts before/after shown; previous version retained for rollback.
- **FR-05 [P3]** Connectors sync from CRM/billing/database on schedule;
  webhook events (payment failed, cancellation, ticket) update records
  within minutes.

### KPIs and dashboard
- **FR-06** KPI definitions are fixed per template: total/active
  customers, churned, churn %, monthly revenue, revenue at risk,
  high-risk count. Formula shown in UI tooltip/help.
- **FR-07** Dashboard KPIs equal direct calculation from source data
  (rounding tolerance 2 decimals); verified by automated checks.
- **FR-08 [P2]** Dashboard shows trend over time and segment breakdowns
  (contract/plan, tenure band, value band, template signals) with
  filters that update all visuals consistently.
- **FR-09 [P2]** Every visual has a business-question title and exact
  values on hover/tap.

### Scoring and explainability
- **FR-10** Train/test split before fitting; metrics only from held-out data.
- **FR-11** Baseline model + gradient-boosted trees compared; ROC-AUC,
  precision, recall, F1 and threshold documented per client model.
- **FR-12 [P2]** Scoring run assigns every active customer a churn
  probability (0–1), risk band (Low/Medium/High, cut-offs shown) and
  top contributing reasons.
- **FR-13 [P2]** Scoring runs on schedule (daily default) and on demand;
  last-run time and model version visible in UI.
- **FR-14** A client model is trained only on that client's data;
  no cross-client training without written consent.

### Action layer
- **FR-15 [P2]** High-risk list supports search, segment/value filters,
  sorting by probability or revenue, and CSV/Excel export (Manager+).
- **FR-16 [P2]** Playbooks map segments to recommended actions with
  estimated revenue saved and stated assumptions.
- **FR-17 [P2]** Email alerts fire when: a high-value customer enters
  High risk, or churn % crosses the admin-set threshold. Alert settings
  are per workspace; duplicate alerts for the same event are suppressed.
- **FR-18 [P3]** WhatsApp alerts, campaign sending, A/B test of offers
  with outcome tracking.
- **FR-19 [P2]** Monthly report exports to PDF/Excel with KPIs, trend,
  top segments, high-risk summary and actions taken/recommended.

### Administration
- **FR-20 [P2]** Client Admin manages users/roles, refresh schedule,
  alert thresholds, template selection.
- **FR-21 [P2]** Client can export all their data and request full
  deletion; deletion removes workspace data within a stated period.
- **FR-22 [P3]** Subscription billing, plan limits (customers, users,
  refresh frequency) enforced with clear upgrade messaging.

## 3. Business rules
- **BR-01** Churn rate = churned / total customers in period × 100.
- **BR-02** Revenue at risk = sum of monthly revenue of churned
  (historical) or high-risk (predicted) customers; UI labels which.
- **BR-03** Tenure bands: 0–6, 7–12, 13–24, 25–48, 49+ months
  (template-adjustable).
- **BR-04** Risk-band cut-offs are set before scoring and versioned;
  changes are logged with reason.
- **BR-05** Estimated revenue saved always displays its assumptions
  (retention rate, offer cost) next to the number.

## 4. Data requirements
- Minimum client fields: customer id, start/tenure, plan/contract,
  monthly revenue/charges, status or last-activity date.
- Template fields add industry signals (usage, tickets, payments, etc.).
- All timestamps stored in UTC, displayed in workspace timezone.
- Data retention: while subscription active + agreed grace period.

## 5. Validations and error handling
- File type/size limits enforced; malformed files rejected with reason.
- Required mapped columns missing → import blocked, missing fields named.
- Duplicate customer ids, negative charges, future dates flagged in
  quality report; never silently dropped or altered.
- Unseen categories at scoring time must not crash scoring.
- Failed refresh/scoring keeps last good data visible with a stale-data
  banner and error notice to Admin; never shows silent stale numbers.
- Empty filter results show an explicit empty state, not blank charts.

## 6. Security and privacy
- HTTPS everywhere; encryption at rest; secrets in environment config,
  never in code/repo.
- Workspace isolation tested (AUTH-02); least-privilege roles.
- Daily backups with tested restore; breach/incident contact process.
- Privacy terms, data-processing agreement and deletion/export (FR-21)
  agreed before a paying pilot starts.
- No client data in logs beyond ids needed for debugging.

## 7. Performance and reliability
- Dashboard loads KPI view in under 3 seconds on pilot-scale data
  (up to ~100k customers).
- Scoring 100k customers completes within the scheduled window
  (target under 30 minutes); progress/status visible.
- Upload validation feedback within 1 minute for typical pilot files.
- Uptime target for paid pilot: best-effort with status communication;
  formal SLA only at SaaS stage.

## 8. Acceptance criteria
- [ ] AUTH-01–03 and FR-02–04, FR-06–09, FR-12–13, FR-15–17, FR-19–21
      verified in a demo workspace and one pilot-shaped dataset.
- [ ] Cross-workspace access test passes (no leakage).
- [ ] KPI cross-check (FR-07) passes after upload, refresh and rescore.
- [ ] Alert tests fire exactly on defined events.
- [ ] Export/delete (FR-21) verified end to end.
