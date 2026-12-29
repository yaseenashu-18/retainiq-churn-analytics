"""Dynamic metadata & semantic layer.

Maps any industry's columns to enterprise primitives:
recency, frequency, monetary, engagement, tenure, churn label.
Validates schema drift and normalizes currency/units (INR ₹, commas,
lakh/crore suffixes) before processing.
"""
import re

SYNONYMS = {
    "recency": ["recency", "recency_days", "days_since_last_order",
                "days_since_visit", "last_active_days", "visit_gap",
                "days_since_login", "last_order_days"],
    "frequency": ["frequency", "total_orders", "order_count", "visits",
                  "sessions", "logins", "basket_frequency", "purchases",
                  "classes_attended", "usage_count"],
    "monetary": ["monetary", "mrr", "arr", "monthly_charges",
                 "monthlycharges", "basket_size", "total_spend",
                 "revenue", "amount", "spend", "fees", "plan_price"],
    "engagement": ["engagement", "feature_adoption_rate", "active_seats",
                   "watch_time", "attendance", "support_tickets",
                   "app_opens", "course_progress"],
    "tenure": ["tenure", "months_active", "subscription_months",
               "customer_age_months", "enrolled_months"],
    "churn": ["churn", "churn_flag", "is_churned", "target", "dropped",
              "cancelled", "attrited"],
    "customer_id": ["customer_id", "customerid", "id", "user_id",
                    "account_id", "student_id", "subscriber_id"],
}


def _norm(header):
    return re.sub(r"[^a-z0-9]+", "_", str(header).strip().lower()).strip("_")


def auto_map(headers):
    mapping, unmapped = {}, []
    normalized = {_norm(h): h for h in headers}
    for primitive, synonyms in SYNONYMS.items():
        for synonym in synonyms:
            if synonym in normalized:
                mapping[primitive] = normalized[synonym]
                break
    mapped_headers = set(mapping.values())
    unmapped = [h for h in headers if h not in mapped_headers]
    return {"mapping": mapping, "unmapped": unmapped,
            "confidence": round(len(mapping) / len(SYNONYMS), 2)}


def normalize_money(value):
    """₹1,23,456 / 1.5 lakh / 2 crore / $99 -> float."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().lower().replace(",", "")
    text = text.replace("₹", "").replace("rs.", "").replace("inr", "")
    text = text.replace("$", "").strip()
    multiplier = 1.0
    if text.endswith("crore") or text.endswith("cr"):
        multiplier, text = 1e7, re.sub(r"(crore|cr)$", "", text).strip()
    elif text.endswith("lakh") or text.endswith("lac"):
        multiplier, text = 1e5, re.sub(r"(lakh|lac)$", "", text).strip()
    elif text.endswith("k"):
        multiplier, text = 1e3, text[:-1].strip()
    try:
        return float(text) * multiplier
    except ValueError:
        return None


def validate_schema(headers, expected=None):
    """Schema-drift check against previously confirmed mapping."""
    result = auto_map(headers)
    issues = []
    if "customer_id" not in result["mapping"]:
        issues.append("missing customer identifier column")
    if expected:
        for primitive, header in expected.items():
            if result["mapping"].get(primitive) != header:
                issues.append(
                    f"schema drift: {primitive} was '{header}', "
                    f"now '{result['mapping'].get(primitive)}'")
    return {**result, "issues": issues, "valid": not issues}
