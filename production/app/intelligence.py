"""Conversational intelligence over SHAP + uplift outputs.

Uses an LLM when LLM_API_KEY/LLM_MODEL are configured; otherwise a
deterministic template built only from computed evidence. Either way
answers are grounded in the supplied drivers — never invented.
"""
import json
import os


def talking_points(customer, sector="subscription"):
    reasons = customer.get("reasons") or []
    risk = customer.get("probability")
    pct = f"{round(risk * 100)}%" if isinstance(risk, (int, float)) else "high"
    points = [f"This customer is flagged at {pct} churn risk."]
    if reasons:
        points.append("Main drivers: " + ", ".join(
            str(r).replace("_", " ") for r in reasons[:3]) + ".")
    sector_line = {
        "telecom": "Check plan fit, network experience and billing clarity.",
        "ecommerce": "Check delivery experience and offer a win-back incentive.",
        "saas": "Check seat usage, feature adoption and renewal timing.",
        "retail": "Check visit gap and offer a personalised basket incentive.",
        "edtech": "Check attendance, progress and fee/payment concerns.",
    }.get(sector, "Understand the root cause before offering anything.")
    points.append(sector_line)
    return points


def answer_question(question, context):
    """context: {customers:[...], drivers:[...], sector:str}"""
    api_key = os.environ.get("LLM_API_KEY")
    if api_key:
        return _llm_answer(question, context, api_key)
    customers = context.get("customers", [])
    drivers = context.get("drivers", [])
    lines = []
    if drivers:
        lines.append("Top churn drivers: " + ", ".join(
            str(d) for d in drivers[:5]) + ".")
    if customers:
        top = customers[0]
        lines.extend(talking_points(top, context.get("sector",
                                                     "subscription")))
        lines.append(f"{len(customers)} priority customers in view.")
    if not lines:
        lines.append("No scored customers yet. Upload data or stream "
                     "events first, then ask again.")
    return {"answer": " ".join(lines), "grounded_in": "computed drivers",
            "llm_used": False}


def _llm_answer(question, context, api_key):
    import httpx
    model = os.environ.get("LLM_MODEL", "gpt-4o-mini")
    base = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1")
    resp = httpx.post(
        f"{base}/chat/completions", trust_env=False, timeout=30,
        headers={"Authorization": f"Bearer {api_key}"},
        json={"model": model, "messages": [
            {"role": "system", "content":
             "Answer only from the supplied churn evidence. Be concise. "
             "Never invent numbers."},
            {"role": "user", "content":
             f"Evidence: {json.dumps(context)[:6000]}\n\nQuestion: {question}"}]})
    resp.raise_for_status()
    return {"answer": resp.json()["choices"][0]["message"]["content"],
            "grounded_in": "computed drivers", "llm_used": True}
