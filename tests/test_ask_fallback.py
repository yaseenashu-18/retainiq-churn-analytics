"""Gemini-off path: Ask must answer cleanly from live context."""
import sys
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).parent.parent / "production"))
from app.ask_fallback import grounded_answer  # noqa: E402

CTX = {
    "filename": "gym-members.csv", "customers": 150,
    "high_risk": 37, "revenue_at_risk_inr": 916948,
    "revenue_saved_inr": 9800, "revenue_saved_customers": 4,
    "saveable_customers": 52, "saveable_revenue_inr": 210000,
    "top_drivers": [{"label": "visits per month", "share": 44.7},
                    {"label": "tenure months", "share": 20.1}],
    "intervention_stages": {"pending": 20, "assigned": 10,
                            "active": 3, "completed": 4},
    "drift": {"available": True, "status": "Watch",
              "mean_risk_before": 40.0, "mean_risk_now": 48.5},
    "segments_top": [{"segment": "plan: monthly",
                      "customers": 60,
                      "revenue_at_risk_inr": 300000}],
    "playbooks": [{"title": "Win-back", "eligible": 37,
                   "pending": 5}],
    "saved_mails": {"saved_pending": 12, "sent": 30},
    "top_high_risk": [{"id": "M101", "risk_pct": 91,
                       "driver": "visits per month"}],
}


def test_revenue_at_risk_grounded():
    a = grounded_answer("how much revenue is at risk?", CTX)
    assert "₹916,948" in a and "37 high-risk" in a
    assert "Next action" in a


def test_revenue_saved_and_zero():
    assert "₹9,800" in grounded_answer(
        "how much revenue have we saved?", CTX)
    zero = dict(CTX, revenue_saved_inr=0)
    assert "₹0 so far" in grounded_answer(
        "revenue saved kitna hua?", zero)


def test_drivers_segments_playbooks_assignments():
    assert "visits per month" in grounded_answer(
        "why are customers leaving?", CTX)
    assert "plan: monthly" in grounded_answer(
        "which segment is worst?", CTX)
    assert "Win-back" in grounded_answer(
        "which playbook should I launch?", CTX)
    a = grounded_answer("assignment status kya hai?", CTX)
    assert "Pending 20" in a and "Completed 4" in a


def test_drift_and_baseline():
    assert "Watch" in grounded_answer(
        "did risk change from last upload?", CTX)
    base = dict(CTX, drift={"available": False})
    assert "Baseline set" in grounded_answer(
        "drift check batao", base)


def test_next_best_action_and_mails():
    a = grounded_answer("what should I do next?", CTX)
    assert "52 saveable" in a
    assert "12 saved" in grounded_answer(
        "saved mails status?", CTX)


def test_empty_workspace_never_invents():
    a = grounded_answer("how much revenue at risk?",
                        {"customers": 0})
    assert "No data yet" in a and "₹" not in a.split(
        "Next action")[0].replace("₹0", "")


def test_missing_revenue_column_honest():
    ctx = dict(CTX, revenue_at_risk_inr=None)
    a = grounded_answer("how much revenue is at risk?", ctx)
    assert "no monthly spend" in a


def test_secrets_refused():
    a = grounded_answer("what is the gemini api key?", CTX)
    assert "Cannot share" in a


def test_help_and_generic():
    assert "Users & Roles" in grounded_answer(
        "how do I invite team member?", CTX)
    a = grounded_answer("average salary of customers?", CTX)
    assert "150 customers" in a  # grounded summary, no salary
    assert "salary" not in a.lower().split("live data")[0]


def test_local_model_default_off(monkeypatch):
    monkeypatch.delenv("ASK_LOCAL_MODEL_URL", raising=False)
    from app.ask_fallback import try_local_model
    assert try_local_model("summary?", CTX) is None


def test_local_model_used_when_configured(monkeypatch):
    import io
    import json as _json
    import urllib.request
    monkeypatch.setenv("ASK_LOCAL_MODEL_URL",
                       "http://127.0.0.1:11434")
    body = _json.dumps({"choices": [{"message": {
        "content": "**Local answer**\n\nGrounded."}}]}).encode()

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(urllib.request, "urlopen",
                        lambda req, timeout=0: Resp(body))
    from app.ask_fallback import try_local_model
    assert "Local answer" in try_local_model("summary?", CTX)


def test_local_model_failure_returns_none(monkeypatch):
    import urllib.request
    monkeypatch.setenv("ASK_LOCAL_MODEL_URL",
                       "http://127.0.0.1:11434")

    def boom(req, timeout=0):
        raise OSError("down")
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    from app.ask_fallback import try_local_model
    assert try_local_model("summary?", CTX) is None
