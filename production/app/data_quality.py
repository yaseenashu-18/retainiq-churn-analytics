"""FR-02/03 onboarding mapping + data quality report.

Blocking errors vs warnings: missing required columns, negative
charges and future dates block ingestion; missing optional fields
and duplicates warn.
"""
import datetime

from .semantic import auto_map

REQUIRED_PRIMITIVES = ("customer_id", "monetary")
DATE_HINTS = ("date", "signup", "joined", "created", "renewal")
CHARGE_HINTS = ("charge", "amount", "price", "mrr", "spend", "fee")


def mapping_wizard(headers, sample_rows):
    """Auto-mapping with sample-value previews for confirmation UI."""
    result = auto_map(headers)
    previews = {}
    for primitive, header in result["mapping"].items():
        previews[primitive] = {
            "column": header,
            "samples": [str(row.get(header, ""))[:40]
                        for row in sample_rows[:3]],
        }
    return {"mapping": result["mapping"], "previews": previews,
            "unmapped": result["unmapped"],
            "confidence": result["confidence"],
            "requires_confirmation": result["confidence"] < 0.8}


def quality_report(headers, rows, today=None):
    today = today or datetime.date.today()
    mapping = auto_map(headers)["mapping"]
    errors, warnings = [], []
    for primitive in REQUIRED_PRIMITIVES:
        if primitive not in mapping:
            errors.append(f"missing required column: {primitive}")
    seen_ids = set()
    duplicates = negative = future = missing_values = 0
    id_column = mapping.get("customer_id")
    for row in rows:
        if id_column:
            value = row.get(id_column)
            if value in seen_ids:
                duplicates += 1
            seen_ids.add(value)
        for header in headers:
            value = row.get(header)
            if value in (None, ""):
                missing_values += 1
                continue
            lowered = header.lower()
            if any(hint in lowered for hint in CHARGE_HINTS):
                try:
                    if float(str(value).replace(",", "")
                             .replace("₹", "")) < 0:
                        negative += 1
                except ValueError:
                    pass
            if any(hint in lowered for hint in DATE_HINTS):
                try:
                    parsed = datetime.date.fromisoformat(
                        str(value)[:10])
                    if parsed > today:
                        future += 1
                except ValueError:
                    pass
    if negative:
        errors.append(f"{negative} negative charge values")
    if future:
        errors.append(f"{future} future dates")
    if duplicates:
        warnings.append(f"{duplicates} duplicate customer rows")
    if missing_values:
        warnings.append(f"{missing_values} missing values will be "
                        "aligned/filled")
    return {"valid": not errors, "blocking_errors": errors,
            "warnings": warnings, "rows_checked": len(rows),
            "mapping": mapping}
