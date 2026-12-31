# Development Plan — RetainAI Retention Analytics Platform

**Version:** 2.0 (client product) · **Date:** 29 Dec 2026
Based on: 01-PRD.md, 02-SRS.md, 03-Architecture.md, 04-UI-UX.md,
06-Client-Product-Vision.md.
Strategy: **prove the engine → demoable product → one paid pilot →
repeatable SaaS.** Never build Phase 3 before a client pays.

## 1. Roadmap overview
| Phase | Outcome | Sellable? |
|---|---|---|
| P1 Portfolio/demo (7 days) | Telecom analysis, dashboard, model, report, GitHub | Demo + resume |
| P2 Client MVP (4–6 weeks part-time) | Web app: login, upload, dashboard, scoring, alerts, export, report | Paid pilot |
| P3 Growth (after pilot) | Connectors, webhooks, WhatsApp, campaigns/A-B, billing | Monthly SaaS |

## 2. Phase 1 — Portfolio/demo foundation (Days 1–7)
- M0 Setup + dataset profile · M1 Cleaning + SQL KPIs + cross-check
- M2 Python EDA with insights · M3 Power BI dashboard (3 pages)
- M4 ML model + scoring · M5 SHAP + recommendations report
- M6 GitHub publish, resume bullet with real numbers, LinkedIn post
- **Exit gate:** demo story works end to end; owner can explain every step.

## 3. Phase 2 — Client MVP
### M7 Product setup (Week 1) · P0
- Repo structure (frontend/backend), Next.js + FastAPI + PostgreSQL/
  Supabase, Docker dev environment, CI basics, staging deploy.
- Auth, workspaces, roles, workspace-isolation test harness.
- **Done when:** user signs up, creates workspace, roles enforced server-side.

### M8 Data onboarding (Week 2) · P0 · depends on M7
- CSV/Excel upload, column mapping wizard, validation, quality report,
  cleaned customer storage, refresh/re-upload with rollback.
- Telecom + SaaS template schemas and KPI formulas.
- **Done when:** demo dataset uploads and KPIs match direct calculation.

### M9 Dashboard (Week 3) · P0 · depends on M8
- Overview, Segments, filters, trend snapshots, freshness banner,
  empty/loading/error states per UI/UX doc.
- **Done when:** client-shaped data shows correct KPIs under all filters.

### M10 Scoring engine (Week 4) · P0 · depends on M8
- Port P1 cleaning/model/SHAP code into backend service; train/score
  per workspace; scheduled daily job + on-demand rescore; model
  version + metrics stored and shown.
- High-risk list, customer drawer, export.
- **Done when:** 100% customers scored with probability/band/reasons;
  rerun reproduces metrics.

### M11 Action layer (Week 5) · P0 · depends on M9, M10
- Playbooks with revenue estimates + assumptions; email alerts with
  duplicate suppression; monthly PDF/Excel report; settings screens
  (users, thresholds, export/delete data).
- **Done when:** alert/report/export/delete flows pass SRS acceptance tests.

### M12 Pilot readiness (Week 6) · P0 · depends on M7–M11
- Demo workspace with sample data; onboarding checklist; privacy/data
  terms; backup + restore test; error tracking; pricing/pilot offer page
  or one-pager; sales demo script.
- **Done when:** a pilot client can be onboarded without code changes.

## 4. Phase 3 — Growth (only after paid pilot)
Order by client demand: CRM/billing connectors → webhook event updates
→ WhatsApp alerts → campaign sending + A/B testing → billing/plan
limits → white-label → additional industry templates → audit logs/SSO.

## 5. Priorities and dependencies
- P0 = required to charge a pilot client. P1 = polish (drill-through,
  extra templates). P2 = Phase 3.
- Critical path: M7 → M8 → M10 → M11 → M12. Dashboard (M9) parallels M10.
- Security/isolation work is never deferred past M7.

## 6. Testing
- Unit: KPI formulas, cleaning rules, risk bands, alert rules.
- Integration: upload → quality report → KPIs → score → alert → export.
- Security: cross-workspace access, role enforcement, export permissions.
- Data: KPI cross-check vs direct calculation on every template.
- UAT: demo workspace walkthrough as owner, manager and viewer.
- Bug rule: P0-blocking bugs fixed before next milestone; log all issues.

## 7. Deployment
- Dev local Docker → staging (demo data) → production (HTTPS, backups,
  error tracking, job monitoring).
- Versioned DB migrations; rollback documented; no client data loss on deploy.
- Phase 1 artifacts (GitHub, Power BI) remain the public demo.

## 8. Selling milestones (parallel to build)
1. After P1: demo deck/one-pager; list 20 target businesses; outreach.
2. During P2: book demo calls; sell paid pilot, not free custom work.
3. Pilot: agree success metric + data terms before onboarding.
4. After pilot: convert to monthly plan; testimonial/case study with permission.

## 9. Definition of Done
### Phase 1
- [ ] SQL/Python/Power BI/model/report complete; numbers verified.
- [ ] GitHub README + screenshot; resume updated with real results.
### Phase 2 (client MVP)
- [ ] SRS acceptance criteria pass, including isolation and delete/export.
- [ ] New client reaches dashboard from upload in under 30 minutes.
- [ ] Scoring, alerts, playbooks, report all working on pilot-shaped data.
- [ ] Demo workspace, terms, backups and support process ready.
### Business
- [ ] One paid pilot signed, onboarded and measured against agreed metric.

## 10. Risks to schedule
| Risk | Response |
|---|---|
| Scope creep into full SaaS | Phase gates; P3 only after payment |
| Client data messier than demo | Quality report + onboarding buffer in pilot timeline |
| Solo-builder bandwidth | One pilot at a time; templates over custom features |
| Trust/security concerns | Terms, isolation tests, deletion/export from day one |
