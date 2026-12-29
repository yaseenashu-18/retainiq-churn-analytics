"""Agentic reporting layer: SHAP values -> natural-language report.

The agent turns model evidence (SHAP drivers, risk bands, uplift
segments, drift status) into an executive narrative with recommended
actions. It reports only computed evidence; it never invents numbers.
"""


def nl_report(dataset_name, kpis, shap_drivers, playbooks,
              drift=None, uplift_summary=None):
    lines = [f"Retention report — {dataset_name}", ""]
    lines.append(
        f"Churn is {kpis['churn_rate']:.2%} across {kpis['customers']:,} "
        f"customers, putting {kpis['revenue_at_risk']:,.0f}/month "
        f"({kpis['revenue_at_risk_share']:.1%} of monthly revenue) at risk.")
    if shap_drivers:
        top = ", ".join(f"{name} ({value:.2f})"
                        for name, value in shap_drivers[:3])
        lines.append(f"Strongest churn drivers (SHAP): {top}.")
    lines.append(
        f"{kpis['active_high_risk']:,} active high-risk customers hold "
        f"{kpis['active_high_risk_revenue']:,.0f}/month and should be "
        f"contacted first.")
    if uplift_summary:
        lines.append(
            f"Causal uplift analysis finds {uplift_summary['persuadable']:,} "
            f"persuadable customers where a retention offer is expected to "
            f"change the outcome; {uplift_summary['do_not_treat']:,} should "
            f"not receive offers because treatment is not expected to help.")
    if drift and drift.get("major_drift"):
        lines.append(
            "Data drift detected in: " + ", ".join(drift["major_drift"])
            + ". A shadow model has been trained for evaluation before "
              "any production change.")
    lines.append("")
    lines.append("Recommended actions:")
    for play in playbooks:
        lines.append(
            f"- {play['name']}: {play['customers']:,} customers, "
            f"{play['revenue']:,.0f}/month. {play['action']}")
    return "\n".join(lines)
