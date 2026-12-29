# UI/UX Document — RetainIQ Retention Analytics Platform

**Version:** 2.0 (client product) · **Date:** 29 Dec 2026
Goal: a client manager understands churn risk and the next action in
under a minute, with no training. Simple, modern, implementation-ready.
Phase 1 Power BI dashboard follows the same layout language so the demo
and product feel like one product.

## 1. Design principles
1. **Answer first:** churn %, revenue at risk, high-risk count visible
   immediately after login.
2. **Action over charts:** every insight links to a list, playbook or export.
3. **Consistent meaning:** red = churn/high risk, teal = retained/healthy,
   amber = medium risk, grey = context. Colour always paired with text.
4. **Trust through transparency:** formulas, refresh time, model version
   and estimate assumptions are one click away, never hidden.
5. **No dead ends:** empty/error states always say what to do next.

## 2. User journey
1. **Sign up → create workspace → pick industry template.**
2. **Connect data:** upload CSV/Excel → map columns → quality report →
   fix or accept warnings → first dashboard.
3. **Daily use:** overview KPIs → segment exploration → high-risk list
   → customer reasons → playbook/export → alert follow-up.
4. **Monthly:** report review with owner; actions and outcomes recorded.

## 3. Navigation
Left sidebar (collapsible): **Overview · Segments · High-Risk Customers ·
Playbooks · Reports · Data · Alerts · Settings**.
Top bar: workspace switcher, data freshness ("Updated 2h ago"),
search, user menu. Demo workspace clearly badged "Sample data".

## 4. Screens
### Onboarding
- Template picker cards (Telecom, SaaS/Subscription; others "coming soon").
- Upload dropzone (CSV/Excel), column-mapping table with sample values,
  quality report with blocking errors vs warnings, import button.
- Progress steps: Template → Upload → Map → Quality → Dashboard.

### Overview
- KPI cards: Active Customers · Churn % · Monthly Revenue ·
  Revenue at Risk · High-Risk Customers (each with trend vs last period).
- Churn/revenue trend chart; churn by top segment; top 3 insights panel
  with links to the relevant list/playbook.

### Segments
- Churn by contract/plan, tenure band, value band, template signals.
- Filter bar (segment, tenure, value, risk) updating all visuals;
  clear-filters control; exact values on hover/tap.

### High-Risk Customers
- Summary strip: counts + revenue per risk band.
- Table: customer, plan, tenure, monthly revenue, churn probability,
  risk band, top reason; sort by probability/revenue; search; export.
- Row click → customer drawer: profile, risk history, all top reasons,
  suggested playbook action.

### Playbooks
- Cards per segment: who, why they churn, recommended action,
  estimated revenue saved with assumptions, export list button.

### Reports
- Report list, generate monthly report, download PDF/Excel,
  schedule settings.

### Data
- Sources list with last refresh/status, upload new file, mapping edit,
  quality report history, refresh/rescore buttons with status.

### Alerts
- Rules: high-value → High risk; churn % threshold. Channel (email;
  WhatsApp in P3), recipients, recent alert history.

### Settings
- Workspace profile, timezone, template, users/roles (Admin),
  risk-band cut-offs (view/versioned), data export, delete workspace data.

## 5. Components
KPI card (label, value, delta, formula tooltip) · trend/bar charts ·
filter bar · data table with risk badges · customer drawer · insight
card · playbook card · upload dropzone · mapping table · quality
report list · alert rule form · toast notifications · confirmation
modals for destructive actions (delete data, remove user).

## 6. Interactions and forms
- Filters apply instantly; URL reflects filters so views are shareable.
- Forms validate inline; errors name the field and fix, not just "invalid".
- Long jobs (import, scoring, report) show progress/status and notify
  on completion; user can keep browsing.
- Destructive actions require typed/checkbox confirmation.
- Exports respect role permissions; Viewer sees no export controls.

## 7. States
- **Loading:** skeleton cards/tables; never a blank page.
- **Empty:** no data yet → onboarding CTA; no filter matches → message
  + clear-filters button; no high-risk customers → positive empty state.
- **Error:** failed refresh/score → stale-data banner with last good
  time + retry; failed upload → quality report with exact problems.
- **Demo:** sample-data badge on every screen of the demo workspace.

## 8. Responsive behaviour
- Desktop-first dashboard (managers at desks); sidebar collapses to
  icons, then to top menu on small screens.
- KPI cards wrap 5 → 2 → 1 per row; tables scroll horizontally with
  sticky first column; customer drawer becomes full-screen sheet.
- Touch targets ≥ 40px; charts remain legible at tablet width.

## 9. Accessibility
- Text labels with every colour signal; contrast-checked palette.
- Keyboard navigation for menus, filters, table and drawer; visible focus.
- Chart titles describe the question; data table alternative for key charts.
- Form labels and error messages associated with fields for screen readers.

## 10. Typography, colour, spacing
- Font: Inter (web) / Segoe UI (Power BI demo). Page title 24px semibold,
  KPI values 28–32px bold, body 14px, labels 12px.
- Palette: background #F7F9FB, surface white, text #1A2B3C,
  high risk #D64545, medium #E8A13A, healthy/primary #0E7C7B,
  accent #2F6FED, muted #8A97A5, border #E2E8F0.
- Spacing: 8px grid; 24px page padding; 16px card gaps; cards with
  12px radius and subtle shadow. No decorative gradients.

## 11. Acceptance check
- [ ] New user reaches first dashboard from upload without help text
      beyond the onboarding steps.
- [ ] Overview answers churn/revenue/high-risk in under 10 seconds.
- [ ] Filters, export, drawer, alerts and report flows work per role.
- [ ] Empty, loading, error and demo states all implemented.
- [ ] Keyboard + contrast checks pass on main screens.
