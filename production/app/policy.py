"""OPA-style policy decision point (sidecar-ready).

Default deny. Allow only if ReBAC/RBAC passes AND context rules
pass: MFA step-up for exports, cooling-off for large deletions.
If OPA sidecar configured (OPA_URL) it is consulted and failure
fails closed; otherwise local Rego-equivalent rules evaluate.
"""
import os

ROLE_PERMISSIONS = {
    "owner": {"read", "score", "export", "delete", "manage_org",
              "webhook", "audit"},
    "admin": {"read", "score", "export", "delete", "manage_org",
              "webhook", "audit"},
    "analyst": {"read", "score", "export"},
    "viewer": {"read"},
    "crm_system": {"webhook"},
}


def evaluate(subject_roles, action, context=None, rebac_ok=True):
    context = context or {}
    if os.environ.get("OPA_URL"):
        return _opa_evaluate(subject_roles, action, context)
    if not rebac_ok:
        return {"allow": False, "reason": "rebac_denied"}
    allowed = any(action in ROLE_PERMISSIONS.get(role, set())
                  for role in subject_roles)
    if not allowed:
        return {"allow": False, "reason": "default_deny"}
    if action == "export" and not context.get("mfa"):
        return {"allow": False, "reason": "mfa_step_up_required"}
    if action == "delete" and context.get("customers", 0) > 10000 \
            and not context.get("cooling_off_elapsed"):
        return {"allow": False, "reason": "cooling_off_required"}
    return {"allow": True, "reason": "policy_allow"}


def _opa_evaluate(roles, action, context):
    import httpx
    try:
        resp = httpx.post(
            os.environ["OPA_URL"].rstrip("/") + "/v1/data/retainiq/allow",
            json={"input": {"roles": list(roles), "action": action,
                            "context": context}},
            timeout=3, trust_env=False)
        resp.raise_for_status()
        allow = bool(resp.json().get("result"))
        return {"allow": allow,
                "reason": "opa_allow" if allow else "opa_deny"}
    except Exception:
        return {"allow": False, "reason": "opa_unavailable_fail_closed"}
