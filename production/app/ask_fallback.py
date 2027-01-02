"""Deterministic grounded fallback for Ask RetainAI.

Used when Gemini is unavailable (key missing/removed, quota or
API failure) and, later, when a fine-tuned model is not hosted.
Answers ONLY from the live workspace context dict produced by
``db.ask_context``. Never invents values: missing data is stated
plainly with where to upload/connect it.
"""
import re


def _inr(n):
    try:
        return f"₹{int(round(float(n))):,}"
    except (TypeError, ValueError):
        return "₹0"


def _has(ctx, key):
    return ctx.get(key) is not None


HELP = [
    (("upload", "csv", "file"),
     "**Upload data**\n\nGo to Data & Upload and upload your "
     "customer CSV. Columns are detected automatically and "
     "every page fills from that file.\n\n**Next action:** "
     "Data & Upload → upload CSV."),
    (("invite", "team member", "add user"),
     "**Invite team**\n\nAdmins invite from Users & Roles with "
     "name, email and role (Analyst or Viewer). They set their "
     "own password on first login.\n\n**Next action:** open "
     "Users & Roles → Invite."),
    (("role", "analyst", "viewer", "admin"),
     "**Roles**\n\nAdmin: full access inside the organisation. "
     "Analyst: data, customers and outreach, no user/role "
     "management. Viewer: read-only. The platform Owner is "
     "separate.\n\n**Next action:** manage roles in Users & "
     "Roles (admin only)."),
    (("gmail", "connect mail", "app password"),
     "**Gmail outreach**\n\nConnect organisation Gmail in "
     "Integrations with an App Password. Saved mails then send "
     "from your own Gmail; the address is never shown.\n\n"
     "**Next action:** open Integrations."),
    (("restore", "resume", "old upload", "previous upload"),
     "**Restore & Resume**\n\nUpload History in Data & Upload "
     "brings a previous run back with its assignments and "
     "outcomes. History is never deleted.\n\n**Next action:** "
     "Data & Upload → Upload History."),
    (("mark", "pipeline complete", "complete pipeline"),
     "**Mark Pipeline Complete**\n\nArchives the current run "
     "exactly as it is and gives a clean workspace for a new "
     "CSV. Restore & Resume can bring it back anytime.\n\n"
     "**Next action:** complete only when this run is done."),
    (("announcement",),
     "**Announcements**\n\nOwner-only: message admins or all "
     "users, targeted by organisation and plan, with live "
     "preview and sent history.\n\n**Next action:** compose in "
     "Announcements (owner only)."),
    (("owner console", "suspend", "change plan",
      "organisation plan"),
     "**Owner Console**\n\nOwner-only: organisations, admins, "
     "users, new logins, plan/status, suspend/activate and "
     "plan changes applied on the spot.\n\n**Next action:** "
     "owner actions live in Owner Console."),
    (("audit",),
     "**Audit Log**\n\nEvery important workspace action in "
     "order — uploads, assignments, resolutions, mail "
     "launches — with who did it.\n\n**Next action:** open "
     "Audit Log."),
    (("password", "forgot", "reset"),
     "**Forgot password**\n\nUse Forgot password on the "
     "sign-in page; a short-lived reset link is sent if the "
     "account exists.\n\n**Next action:** request a fresh "
     "reset link."),
    (("notification",),
     "**Notifications**\n\nStrictly personal: you see only "
     "your own, never another user's.\n\n**Next action:** "
     "check the bell icon."),
    (("saveability", "saveable", "uplift"),
     "**Saveability**\n\nNot only who may leave, but who can "
     "still be saved. It peaks for mid-high risk where acting "
     "now can change the outcome. A practical focus score, "
     "not a guarantee.\n\n**Next action:** start with "
     "Next-Best-Action Focus on Overview."),
    (("what is retainai", "retainai kya", "about retainai"),
     "**RetainAI — AI retention copilot**\n\nUpload your "
     "customer CSV and RetainAI shows who may leave, why, "
     "revenue at risk, who is most saveable and what to do "
     "next — then your team acts here.\n\n**Next action:** "
     "upload your CSV in Data & Upload."),
]

SECRET_Q = ("api key", "gemini key", "password dikhao",
            "show password", "gmail address", "connected gmail "
            "address", "secret")


def grounded_answer(question, ctx):
    """Return a clean grounded answer string, or None only if
    question is empty. Always answers something honest."""
    q = (question or "").lower().strip()
    ctx = ctx or {}
    if not q:
        return None
    if any(s in q for s in SECRET_Q):
        return ("**Cannot share that**\n\nAPI keys, passwords "
                "and connected account addresses are never shown "
                "in the workspace, for security.\n\n**Next "
                "action:** check connection status in "
                "Integrations.")
    customers = ctx.get("customers") or 0
    high = ctx.get("high_risk") or 0
    # Platform how-to first when clearly a help question
    helpish = any(w in q for w in ("how", "kaise", "where",
                                   "help", "what is", "kya hai"))
    if helpish:
        for keys, ans in HELP:
            if any(k in q for k in keys):
                return ans
    if not customers:
        return ("**No data yet**\n\nYour workspace is empty — "
                "nothing is pre-filled, so I have no numbers to "
                "answer from. Upload a customer CSV and I will "
                "answer from your real data.\n\n**Next action:** "
                "Data & Upload → upload CSV.")
    rev = ctx.get("revenue_at_risk_inr")
    saved = ctx.get("revenue_saved_inr")
    saveable = ctx.get("saveable_customers")
    saveable_rev = ctx.get("saveable_revenue_inr")
    drivers = ctx.get("top_drivers") or []
    stages = ctx.get("intervention_stages") or {}
    filename = ctx.get("filename") or "your current file"

    def driver_line():
        if drivers:
            d = drivers[0]
            return (f" Top driver: {d.get('label')} "
                    f"({d.get('share')}%).")
        return ""

    if any(w in q for w in ("revenue saved", "saved kitna",
                            "how much saved", "retained so far",
                            "revenue have we saved")):
        if saved:
            return (f"**Revenue saved**\n\n{_inr(saved)}/month "
                    f"from {ctx.get('revenue_saved_customers') or 0} "
                    f"confirmed renewals. Counted only from real "
                    f"outcomes your team recorded.\n\n**Next "
                    f"action:** keep resolving assigned cases "
                    f"with outcomes.")
        return ("**Revenue saved**\n\n₹0 so far — no Renewal "
                "Confirmed outcomes recorded yet.\n\n**Next "
                "action:** assign saveable customers and record "
                "outcomes with notes.")
    if ("revenue" in q and "risk" in q) or any(
            w in q for w in ("at risk amount",
                             "money can we lose", "exposed",
                             "kitna risk")):
        if rev is None:
            return ("**Revenue not available**\n\nYour file has "
                    "no monthly spend/revenue column I can use, "
                    "so revenue at risk cannot be calculated "
                    "without inventing values.\n\n**Next "
                    "action:** add a monthly spend column and "
                    "re-upload.")
        return (f"**Revenue at risk**\n\n{_inr(rev)}/month is "
                f"exposed across {high} high-risk customers, "
                f"out of {customers} in {filename}."
                f"{driver_line()}\n\n**Next action:** start "
                f"with the {saveable or 0} saveable customers.")
    if any(w in q for w in ("why", "driver", "reason",
                            "churn reason", "leaving")):
        if not drivers:
            return ("**Drivers not available**\n\nNo driver "
                    "signal in the current file yet.\n\n**Next "
                    "action:** upload a file with behaviour "
                    "columns (visits, tenure, spend).")
        lines = ["**Top drivers**", ""]
        for i, d in enumerate(drivers[:3], 1):
            lines.append(f"{i}. {d.get('label')} — "
                         f"{d.get('share')}%")
        lines += ["", "Association from your file, not proof "
                      "of cause.", "", "**Next action:** check "
                  "Segments for where this concentrates."]
        return "\n".join(lines)
    if any(w in q for w in ("segment", "group", "worst area",
                            "kahan hai")):
        segs = ctx.get("segments_top") or []
        if not segs:
            return ("**Segments not available**\n\nNo segment "
                    "split in the current data yet.\n\n**Next "
                    "action:** open Segments after uploading a "
                    "file with plan/area/tenure fields.")
        s = segs[0]
        label = (s.get("segment") or s.get("label")
                 or s.get("name") or "Top segment")
        srev = s.get("revenue_at_risk_inr",
                     s.get("revenue_at_risk"))
        return (f"**Segment to watch**\n\n{label} — "
                f"{s.get('customers', '?')} customers"
                + (f", {_inr(srev)}/month at risk"
                   if srev is not None else "")
                + ".\n\n**Next action:** open Segments for the "
                  "full split.")
    if "playbook" in q:
        books = ctx.get("playbooks") or []
        if not books:
            return ("**No playbooks yet**\n\nPlaybooks are "
                    "built from your uploaded file "
                    "automatically.\n\n**Next action:** upload "
                    "customer data first.")
        lines = ["**Playbooks**", ""]
        for b in books[:5]:
            lines.append(
                f"• {b.get('title')} — "
                f"{b.get('eligible', b.get('pending', 0))} "
                f"eligible/pending")
        lines += ["", "**Next action:** say 'launch playbook' "
                      "for the best one."]
        return "\n".join(lines)
    if any(w in q for w in ("assign", "pending", "workload",
                            "intervention", "team status",
                            "completed")):
        if stages:
            return (f"**Intervention status**\n\nPending "
                    f"{stages.get('pending', 0)} · Assigned "
                    f"{stages.get('assigned', 0)} · Active "
                    f"{stages.get('active', 0)} · Completed "
                    f"{stages.get('completed', 0)}.\n\n**Next "
                    f"action:** clear Pending by assigning "
                    f"saveable customers.")
        return (f"**Assignments**\n\n{high} high-risk customers "
                f"in the current file. Say 'assign top 20' and "
                f"I will queue the highest-risk unassigned to "
                f"you.\n\n**Next action:** Team & Outreach.")
    if any(w in q for w in ("drift", "shift", "previous file",
                            "last upload", "changed")):
        drift = ctx.get("drift") or {}
        if drift.get("available"):
            return (f"**Risk shift: {drift.get('status')}**\n\n"
                    f"Average risk moved "
                    f"{drift.get('mean_risk_before')}% → "
                    f"{drift.get('mean_risk_now')}% versus the "
                    f"previous upload.\n\n**Next action:** if "
                    f"Shifted, check what changed in the new "
                    f"file.")
        return ("**Risk shift check**\n\nBaseline set from the "
                "current file — no previous upload to compare "
                "yet, so no drift number is shown.\n\n**Next "
                "action:** upload the next file to see the "
                "shift.")
    if "saved mail" in q or "mails pending" in q:
        mails = ctx.get("saved_mails") or {}
        return (f"**Saved mails**\n\n"
                f"{mails.get('saved_pending', 0)} saved and "
                f"ready · {mails.get('sent', 0)} already sent."
                f"\n\n**Next action:** say 'launch all saved "
                f"mails' to send the waiting ones.")
    if any(w in q for w in ("contact first", "pehle",
                            "priority", "next best", "next step",
                            "what should i do", "kya karu",
                            "kya karna")):
        return (f"**Next best action**\n\nWork the "
                f"{saveable or 0} saveable customers first"
                + (f" ({_inr(saveable_rev)}/month focus)"
                   if saveable_rev is not None else "")
                + f", then the remaining {high} high-risk."
                + driver_line()
                + "\n\n**Next action:** say 'assign top 20' "
                  "and contact them today.")
    if any(w in q for w in ("high risk", "high-risk",
                            "danger", "may leave", "kitne")):
        pct = round(high / customers * 100) if customers else 0
        return (f"**High-risk customers**\n\n{high} of "
                f"{customers} ({pct}%) are high-risk in "
                f"{filename}.\n\n**Next action:** open "
                f"High-Risk, or say 'assign top 20'.")
    top_match = re.search(r"top\s*(\d+)", q)
    if top_match or "list" in q:
        n = min(int(top_match.group(1)) if top_match else 5, 20)
        top = (ctx.get("top_high_risk") or [])[:n]
        if top:
            lines = [f"**Top {len(top)} high-risk customers**",
                     ""]
            for i, c in enumerate(top, 1):
                lines.append(
                    f"{i}. **#{c.get('id')}** — "
                    f"{c.get('risk_pct')}% risk"
                    + (f" · driver: {c['driver']}"
                       if c.get("driver") else ""))
            lines += ["", "**Next action:** assign these "
                          "first from High-Risk."]
            return "\n".join(lines)
    # Generic grounded summary — never invent, always useful
    return (f"**From your live data**\n\n{customers} customers "
            f"in {filename}, {high} high-risk"
            + (f", {_inr(rev)}/month at risk"
               if rev is not None else "")
            + (f", {saveable} saveable"
               if saveable is not None else "")
            + (f", {_inr(saved)}/month saved"
               if saved is not None else "")
            + "." + driver_line()
            + "\n\nI answer from this live data only — if you "
              "asked for a column not in your file, add it and "
              "re-upload.\n\n**Next action:** ask about "
              "revenue, drivers, segments, playbooks or say "
              "'assign top 20'.")


def try_local_model(question, ctx, timeout=20):
    """Optional local fine-tuned model (Qwen2.5-0.5B GGUF via
    llama.cpp/Ollama-style HTTP). Default OFF: only runs when
    ASK_LOCAL_MODEL_URL is set, which happens after trained
    weights exist and memory on the host is measured.
    Returns answer text or None (caller then uses the
    deterministic grounded fallback)."""
    import json
    import os
    import urllib.request
    url = os.environ.get("ASK_LOCAL_MODEL_URL", "").strip()
    if not url:
        return None
    prompt = (
        "You are Ask RetainAI. Answer ONLY from this live "
        "workspace data. Never invent customers, numbers or "
        "columns. Money is ₹. Never reveal Gmail addresses, "
        "keys or passwords. Under 150 words, one bold heading, "
        "end with '**Next action:** ...'. If data is missing, "
        "say so plainly.\n\nData: "
        + json.dumps(ctx or {})
        + "\n\nQuestion: " + str(question))
    payload = json.dumps({
        "model": os.environ.get("ASK_LOCAL_MODEL_NAME",
                                "ask-retainai-0.5b"),
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2, "max_tokens": 350}).encode()
    req = urllib.request.Request(
        url.rstrip("/") + "/v1/chat/completions",
        data=payload,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read())
        text = (data["choices"][0]["message"]["content"]
                or "").strip()
        if not text:
            return None
        # Grounding guard: v1 can invent ₹ amounts when data
        # is missing. Reject any answer whose ₹ amounts do
        # not appear in live context; caller then uses the
        # deterministic grounded fallback.
        import re
        ctx_nums = set()
        def _collect(v):
            if isinstance(v, (int, float)):
                ctx_nums.add(round(float(v)))
            elif isinstance(v, dict):
                for x in v.values():
                    _collect(x)
            elif isinstance(v, (list, tuple)):
                for x in v:
                    _collect(x)
        _collect(ctx or {})
        for amt in re.findall(r"₹\s*([\d,]+(?:\.\d+)?)", text):
            val = round(float(amt.replace(",", "")))
            if val and val not in ctx_nums:
                return None
        return text
    except Exception:
        return None
