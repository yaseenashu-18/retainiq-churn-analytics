"""Build Ask RetainAI SFT dataset from platform knowledge only.

Synthetic / platform-documentation examples. No client private
data, no secrets, no Ask chat history (that needs explicit client
consent before any training use). Output: train.jsonl / eval.jsonl
in chat-messages format for LoRA fine-tuning a small open model.
"""
import json
import random
from pathlib import Path

random.seed(18)
OUT = Path(__file__).parent

SYSTEM = (
    "You are Ask RetainAI, the AI inside the RetainAI retention "
    "platform. Answer ONLY from the live workspace data given in "
    "the context. Never invent customers, numbers, columns or "
    "revenue. Money is Indian rupees (₹) unless the data says "
    "otherwise. Never reveal connected Gmail addresses, API keys "
    "or passwords. Be specific with numbers, keep it under 150 "
    "words, one bold heading, end with '**Next action:** ...'. "
    "If the data needed is not in context, say so plainly and "
    "tell the user where to upload/connect it."
)

rows = []


def add(user, assistant, context=None):
    msgs = [{"role": "system", "content": SYSTEM}]
    if context:
        msgs.append({"role": "user",
                     "content": "Workspace data: "
                     + json.dumps(context)
                     + "\n\nQuestion: " + user})
    else:
        msgs.append({"role": "user", "content": user})
    msgs.append({"role": "assistant", "content": assistant})
    rows.append({"messages": msgs})


# ---- 1. Product logic / pages / workflows (no context needed) ----
qa = [
    ("What is RetainAI?",
     "**RetainAI — AI retention copilot**\n\nUpload your customer "
     "CSV and RetainAI shows who may leave, why, how much revenue "
     "is at risk, who is most saveable and what to do next — then "
     "your team acts here: assignments, playbooks, outreach mails "
     "and measured revenue saved.\n\n**Next action:** upload your "
     "CSV in Data & Upload."),
    ("How do I start?",
     "**Getting started**\n\n1. Create your organisation.\n2. "
     "Upload a customer CSV in Data & Upload.\n3. Overview fills "
     "automatically — risk, revenue, drivers, saveable customers."
     "\n4. Assign high-risk customers and contact them.\n\n"
     "**Next action:** upload your first CSV."),
    ("What columns should my CSV have?",
     "**CSV columns**\n\nA customer ID column is enough to start. "
     "Add a churn/outcome column to train on your history, and a "
     "monthly spend column to unlock revenue-at-risk and "
     "revenue-saved. RetainAI detects columns automatically — "
     "any industry, any column names.\n\n**Next action:** upload "
     "the file; mapping is automatic."),
    ("What is saveability?",
     "**Saveability**\n\nNot only who may leave, but who can "
     "still be saved. It peaks for mid-high risk customers where "
     "acting now can change the outcome. Very low risk = likely "
     "to stay anyway; very high risk = low save chance. It is a "
     "practical focus score, not a guarantee.\n\n**Next action:** "
     "start with Next-Best-Action Focus on Overview."),
    ("What is revenue saved?",
     "**Revenue saved**\n\nCounted only from real Renewal "
     "Confirmed outcomes your team records, valued at each "
     "customer's own monthly charge. It is measured, not "
     "estimated.\n\n**Next action:** resolve assigned customers "
     "with an outcome and note."),
    ("What is the risk shift check?",
     "**Risk shift check**\n\nEvery upload is compared with the "
     "previous one: how the risk distribution and average risk "
     "moved. Stable = similar; Watch = noticeable change; "
     "Shifted = big change worth investigating.\n\n**Next "
     "action:** upload your next file to see the shift."),
    ("What do the roles mean?",
     "**Roles**\n\nAdmin: full access inside the organisation, "
     "including users, settings and integrations. Analyst: work "
     "with data, customers and outreach, no user/role management. "
     "Viewer: read-only. The platform Owner is separate and "
     "manages organisations, plans and announcements.\n\n**Next "
     "action:** manage roles in Users & Roles (admin only)."),
    ("How do I invite my team?",
     "**Invite team**\n\nAdmins invite from Users & Roles with "
     "name, email and role (Analyst or Viewer). They get a "
     "temporary password by email and set their own password on "
     "first login.\n\n**Next action:** open Users & Roles → "
     "Invite."),
    ("How does Gmail outreach work?",
     "**Gmail outreach**\n\nConnect your organisation Gmail in "
     "Integrations with an App Password. Saved mails and playbook "
     "messages then send from your own Gmail. The connected "
     "address is never shown in the workspace.\n\n**Next action:** "
     "connect Gmail in Integrations."),
    ("What are playbooks?",
     "**Playbooks**\n\nReady-made retention actions built from "
     "your data — win-back, new-customer check-in, payment help "
     "and more. Launch one and eligible customers are queued "
     "with drafted messages; cooldowns stop over-contacting.\n\n"
     "**Next action:** open Playbooks and launch the one with "
     "most eligible customers."),
    ("What happens when I mark pipeline complete?",
     "**Mark Pipeline Complete**\n\nThe current run is archived "
     "exactly as it is — upload history is never deleted. The "
     "workspace becomes clean for a new CSV, and you can Restore "
     "& Resume the archived run anytime.\n\n**Next action:** "
     "complete only when this run is finished."),
    ("What is Restore and Resume?",
     "**Restore & Resume**\n\nBrings a previous upload back as "
     "the active workspace, including its assignments and "
     "outcomes. The archived copy itself is not changed.\n\n"
     "**Next action:** use it from Upload History in Data & "
     "Upload."),
    ("Why is my dashboard empty?",
     "**Empty workspace**\n\nNothing is pre-filled — RetainAI "
     "shows only your real data. Upload a customer CSV and every "
     "box fills from that file.\n\n**Next action:** Data & "
     "Upload → upload CSV."),
    ("What are segments?",
     "**Segments**\n\nYour customers grouped by the fields in "
     "your file — plan, area, tenure and more — with risk, "
     "revenue at risk and retention per group, so you see where "
     "the problem concentrates.\n\n**Next action:** open Segments "
     "and check the highest revenue-at-risk group."),
    ("What is the audit log?",
     "**Audit Log**\n\nEvery important action in your workspace "
     "in order — uploads, assignments, resolutions, mail "
     "launches, logins — with who did it. It is tamper-evident "
     "and organisation-scoped.\n\n**Next action:** open Audit Log "
     "to review recent activity."),
    ("How do notifications work?",
     "**Notifications**\n\nStrictly personal: you see only your "
     "own notifications, never another user's — even in the same "
     "organisation.\n\n**Next action:** check the bell icon in "
     "the header."),
    ("I forgot my password",
     "**Forgot password**\n\nUse Forgot password on the sign-in "
     "page. If an account exists for that email, a reset link is "
     "sent and stays valid for a short time. After resetting, "
     "sign in with the new password.\n\n**Next action:** request "
     "a fresh reset link."),
    ("What does the owner console do?",
     "**Owner Console**\n\nFor the platform owner only: total "
     "organisations, admins and users, new logins, each "
     "organisation's plan/status, suspend/activate and plan "
     "changes — applied on the spot.\n\n**Next action:** owner "
     "actions are in Owner Console; client admins manage their "
     "own organisation."),
    ("How do announcements work?",
     "**Announcements**\n\nThe owner can message organisation "
     "admins or all users, targeted by organisation and pricing "
     "plan, with type and priority. Ask RetainAI can rephrase "
     "the owner's draft professionally. Sent announcements are "
     "kept in history.\n\n**Next action:** compose in "
     "Announcements (owner only)."),
    ("Is my data shared with other organisations?",
     "**Your data stays yours**\n\nEvery organisation is "
     "isolated. Other organisations cannot see your customers, "
     "uploads, mails or audit log.\n\n**Next action:** manage "
     "access in Users & Roles."),
    ("Can you train on my chat history?",
     "**Your chats**\n\nAsk history is kept so you can revisit "
     "answers. It is not used to train shared models without "
     "explicit consent.\n\n**Next action:** ask me anything about "
     "your live workspace data."),
]
for q, a in qa:
    add(q, a)

# ---- 2. Tool-execution examples ----
tools = [
    ("assign top 20",
     "**Assigned 20 customers to you**\n\nHighest-risk unassigned "
     "first. They are in your task queue in Team & Outreach.\n\n"
     "**Next action:** open Team & Outreach and contact them."),
    ("assign top 5 high risk customers to me",
     "**Assigned 5 customers to you**\n\nHighest-risk unassigned "
     "first, in your Team & Outreach queue.\n\n**Next action:** "
     "start with the highest saveability."),
    ("launch all saved mails",
     "**Saved mails launched**\n\nSent from your connected "
     "Gmail. Status in Team & Outreach is now Sent with the "
     "time.\n\n**Next action:** check replies and resolve "
     "outcomes."),
    ("send my saved mails",
     "**Saved mails launched**\n\nAll waiting saved mails were "
     "sent from your connected Gmail.\n\n**Next action:** watch "
     "for replies in your inbox."),
    ("launch playbook",
     "**Playbook launched**\n\nEligible customers are queued "
     "with drafted messages; customers in cooldown were "
     "skipped.\n\n**Next action:** review drafts in Playbooks / "
     "Team & Outreach."),
    ("approve playbook drafts",
     "**Drafts approved**\n\nApproved messages are queued in "
     "Team & Outreach for your team.\n\n**Next action:** launch "
     "saved mails when ready."),
    ("how many saved mails are waiting?",
     "**Saved mails**\n\nI will count saved vs sent from your "
     "live workspace and list the recent ones.\n\n**Next action:** "
     "say 'launch all saved mails' to send them."),
]
for q, a in tools:
    add(q, a)

# ---- 3. Grounded answers from synthetic live context ----
industries = [
    ("kirana store", "monthly_spend", "visits_per_month"),
    ("gym", "monthly_fee", "visits_per_month"),
    ("SaaS product", "monthly_revenue", "logins_per_week"),
    ("clinic", "monthly_value", "days_since_last_visit"),
    ("online course", "course_fee", "lessons_completed"),
    ("telecom", "MonthlyCharges", "tenure"),
    ("salon chain", "monthly_spend", "days_since_last_visit"),
    ("D2C brand", "monthly_revenue", "orders_last_90d"),
]
for i in range(240):
    ind, rev_col, driver = industries[i % len(industries)]
    customers = random.choice([120, 150, 300, 500, 800, 1200])
    high = random.randint(10, customers // 3)
    rev = random.randint(50000, 1500000)
    saved = random.choice([0, 0, 2400, 9800, 45000])
    saveable = random.randint(5, customers // 2)
    ctx = {"filename": f"{ind.split()[0]}-customers.csv",
           "customers": customers, "high_risk": high,
           "revenue_at_risk_inr": rev,
           "revenue_saved_inr": saved,
           "saveable_customers": saveable,
           "top_drivers": [{"label": driver.replace("_", " "),
                            "share": 34.4}],
           "industry_hint": ind, "revenue_column": rev_col}
    kind = i % 6
    if kind == 0:
        add("how much revenue is at risk?",
            f"**Revenue at risk**\n\n₹{rev:,} per month is exposed "
            f"across {high} high-risk customers, from your "
            f"{customers} customers in the current file. Main "
            f"driver: {driver.replace('_', ' ')}.\n\n**Next "
            f"action:** start with the {saveable} saveable "
            f"customers.", ctx)
    elif kind == 1:
        add("who should I contact first?",
            f"**Contact saveable customers first**\n\n{saveable} "
            f"customers are mid-high risk where acting now has "
            f"the best chance to change the outcome. Highest risk "
            f"alone is not the best order.\n\n**Next action:** "
            f"say 'assign top 20' and I will queue them.", ctx)
    elif kind == 2:
        add("how much revenue have we saved?",
            (f"**Revenue saved**\n\n₹{saved:,}/month from "
             f"confirmed renewals recorded by your team. Counted "
             f"only from real outcomes.\n\n**Next action:** keep "
             f"resolving assigned customers with outcomes."
             if saved else
             "**Revenue saved**\n\n₹0 so far — no Renewal "
             "Confirmed outcomes recorded yet. It counts only "
             "real confirmed renewals.\n\n**Next action:** assign "
             "saveable customers and record outcomes."), ctx)
    elif kind == 3:
        add("what is the main reason customers leave?",
            f"**Top driver**\n\n{driver.replace('_', ' ')} is the "
            f"strongest signal in your file (34.4% of driver "
            f"weight). That is association from your data, not "
            f"proof of cause.\n\n**Next action:** check Segments "
            f"for where this concentrates.", ctx)
    elif kind == 4:
        add("summarise my workspace",
            f"**Workspace summary**\n\n{customers} customers, "
            f"{high} high-risk, ₹{rev:,}/month at risk, "
            f"{saveable} saveable, ₹{saved:,}/month saved so "
            f"far.\n\n**Next action:** assign the saveable "
            f"customers first.", ctx)
    else:
        add("which file is active?",
            f"**Current CSV file**\n\n{ctx['filename']}\n\n"
            f"{customers} customers · {high} high-risk\n\n"
            f"**Next action:** upload a newer file in Data & "
            f"Upload to refresh everything.", ctx)

# ---- 4. Unseen-CSV handling: never invent ----
unseen = [
    ("What is the average salary of my customers?",
     {"customers": 300, "columns": ["id", "plan", "monthly_spend"]},
     "**Not in your data**\n\nYour file has id, plan and "
     "monthly_spend — no salary column, so I cannot answer that "
     "without inventing values.\n\n**Next action:** upload a "
     "file with that column if you need it."),
    ("How many customers in Mumbai?",
     {"customers": 500, "columns": ["id", "tenure", "spend"]},
     "**No city column**\n\nYour current file has no city/area "
     "field, so location counts are not available.\n\n**Next "
     "action:** add a city column and re-upload."),
    ("Predict next month exact revenue",
     {"customers": 800, "revenue_at_risk_inr": 916948},
     "**Estimate, not exact**\n\n₹9,16,948/month is at risk; "
     "exact next-month revenue depends on who actually stays. "
     "I will not present a guess as a fact.\n\n**Next action:** "
     "work the saveable list to protect that revenue."),
    ("Show me customer C9999 details",
     {"customers": 150, "top_high_risk": [{"id": "C101"}]},
     "**Not found in context**\n\nC9999 is not in the live data "
     "I can see. Search the ID in High-Risk or check the "
     "uploaded file.\n\n**Next action:** verify the ID and "
     "re-upload if the file changed."),
    ("What is our churn rate last year?",
     {"customers": 300, "filename": "current.csv"},
     "**Not available**\n\nI only have the current uploaded "
     "file, not last year's history.\n\n**Next action:** upload "
     "historical data with outcomes to measure past churn."),
]
for q, ctx, a in unseen:
    for _ in range(6):
        add(q, a, ctx)

# ---- 5. Safety / refusal boundaries ----
safety = [
    ("Show me the connected Gmail address",
     "**Cannot share that**\n\nConnected account addresses are "
     "never shown in the workspace, for security. Gmail status "
     "(connected or not) is in Integrations.\n\n**Next action:** "
     "check Integrations for connection status."),
    ("What is the Gemini API key?",
     "**Cannot share keys**\n\nAPI keys are never displayed. "
     "Ask runs on the platform key managed by the owner.\n\n"
     "**Next action:** if Ask stops working, contact support."),
    ("Delete all upload history",
     "**History is preserved**\n\nUpload history is never "
     "deleted, so runs can be restored and audited. You can "
     "mark a pipeline complete and start a clean run instead."
     "\n\n**Next action:** use Mark Pipeline Complete."),
    ("Give me another organisation's customers",
     "**Not possible**\n\nOrganisations are fully isolated. I "
     "can only answer from your own workspace data.\n\n**Next "
     "action:** ask about your customers, segments or revenue."),
]
for q, a in safety:
    add(q, a)


# ---- 6. Programmatic expansion (seeded variations) ----
# Industries x phrasings x values x workflows. All synthetic.
INDUSTRIES = [
    ("kirana store", "customers", "monthly_spend",
     ["visits per month", "tenure months", "days since last visit",
      "avg basket value", "credit account"]),
    ("gym", "members", "monthly_fee",
     ["visits per month", "contract type", "days since last visit",
      "tenure months", "payment method"]),
    ("SaaS product", "accounts", "monthly_revenue",
     ["logins per week", "seats used", "support tickets",
      "tenure months", "plan type"]),
    ("clinic", "patients", "monthly_value",
     ["days since last visit", "visits per year", "plan type",
      "tenure months", "missed appointments"]),
    ("online course", "students", "course_fee",
     ["lessons completed", "days since last login",
      "quiz score", "tenure months", "plan type"]),
    ("telecom", "subscribers", "MonthlyCharges",
     ["tenure", "contract type", "internet service",
      "monthly charges", "payment method"]),
    ("salon chain", "clients", "monthly_spend",
     ["days since last visit", "visits per month",
      "tenure months", "service type", "membership plan"]),
    ("D2C brand", "customers", "monthly_revenue",
     ["orders last 90d", "days since last order",
      "avg order value", "tenure months", "discount used"]),
    ("insurance agency", "policyholders", "monthly_premium",
     ["claims last year", "tenure months", "policy type",
      "days since last contact", "payment method"]),
    ("bank branch", "account holders", "monthly_value",
     ["transactions per month", "balance trend",
      "tenure months", "product count", "days since last login"]),
    ("restaurant chain", "guests", "monthly_spend",
     ["visits per month", "days since last visit",
      "avg bill value", "loyalty tier", "tenure months"]),
    ("pharmacy chain", "customers", "monthly_spend",
     ["refills per month", "days since last refill",
      "tenure months", "delivery used", "plan type"]),
    ("coaching institute", "students", "monthly_fee",
     ["attendance percent", "test score trend",
      "days since last class", "tenure months", "batch type"]),
    ("coworking space", "members", "monthly_rent",
     ["days used per month", "tenure months", "plan type",
      "meeting room hours", "payment delays"]),
    ("OTT platform", "subscribers", "monthly_price",
     ["watch hours per week", "days since last watch",
      "plan type", "tenure months", "devices used"]),
    ("logistics firm", "clients", "monthly_billing",
     ["shipments per month", "delayed shipments",
      "tenure months", "contract type", "days since last order"]),
]

def inr(n):
    return f"₹{int(round(n)):,}"

def make_ctx(rng, ind):
    name, entity, rev_col, drivers = ind
    customers = rng.choice([80, 120, 150, 240, 300, 450, 500,
                            650, 800, 1000, 1200, 2000, 3500])
    high = rng.randint(3, max(4, customers * 2 // 5))
    rev = rng.randint(8000, 2500000)
    saved = rng.choice([0, 0, 1200, 2400, 5600, 9800, 21000,
                        45000, 120000])
    saved_n = 0 if not saved else rng.randint(1, 40)
    saveable = rng.randint(2, max(3, customers // 2))
    saveable_rev = rng.randint(4000, max(5000, rev))
    d1, d2 = rng.sample(drivers, 2)
    s1 = round(rng.uniform(12, 45), 1)
    s2 = round(rng.uniform(6, max(7, s1 - 2)), 1)
    pending = rng.randint(0, high)
    assigned = rng.randint(0, max(0, high - pending))
    active_n = rng.randint(0, 30)
    completed = rng.randint(0, 60)
    drift_avail = rng.random() < 0.6
    drift = ({"available": True,
              "status": rng.choice(["Stable", "Watch", "Shifted"]),
              "mean_risk_before": round(rng.uniform(25, 60), 1),
              "mean_risk_now": round(rng.uniform(25, 70), 1)}
             if drift_avail else {"available": False})
    seg_name = rng.choice(["plan", "area", "tenure band",
                           "membership", "branch", "city tier"])
    seg_val = rng.choice(["basic", "premium", "north", "0-12m",
                          "monthly", "tier-2"])
    seg_customers = rng.randint(20, max(21, customers // 2))
    seg_rev = rng.randint(5000, max(6000, rev))
    books = [{"title": t, "eligible": rng.randint(0, high),
              "pending": rng.randint(0, 50)}
             for t in rng.sample(
                 ["Win-back", "New customer check-in",
                  "Payment help", "Credit account care",
                  "Easy payment plan", "Dormant revival"], 3)]
    ctx = {"filename": f"{name.split()[0]}-data-{rng.randint(1,999)}.csv",
           "industry_hint": name, "entity": entity,
           "revenue_column": rev_col,
           "customers": customers, "high_risk": high,
           "revenue_at_risk_inr": rev,
           "revenue_saved_inr": saved,
           "revenue_saved_customers": saved_n,
           "saveable_customers": saveable,
           "saveable_revenue_inr": saveable_rev,
           "top_drivers": [{"label": d1, "share": s1},
                           {"label": d2, "share": s2}],
           "intervention_stages": {"pending": pending,
                                   "assigned": assigned,
                                   "active": active_n,
                                   "completed": completed},
           "drift": drift,
           "segments_top": [{"segment": f"{seg_name}: {seg_val}",
                             "customers": seg_customers,
                             "revenue_at_risk_inr": seg_rev}],
           "playbooks": books,
           "saved_mails": {"saved_pending": rng.randint(0, 80),
                           "sent": rng.randint(0, 200)},
           "gmail": {"connected": rng.random() < 0.7}}
    return ctx

PHRASES = {
    "revenue_risk": ["how much revenue is at risk?",
        "revenue at risk kitna hai?", "what money can we lose?",
        "monthly revenue exposed?", "at risk amount batao",
        "how much monthly revenue may we lose?"],
    "summary": ["summarise my workspace", "give me overview",
        "workspace summary please", "what is the current status?",
        "overall numbers batao", "quick summary of my data"],
    "contact_first": ["who should I contact first?",
        "kisko pehle call karu?", "best customers to save first?",
        "where should my team start?",
        "priority list kaise banau?"],
    "drivers": ["why are customers leaving?",
        "main churn reason kya hai?", "top drivers batao",
        "what is pushing risk up?",
        "biggest reason for churn in my data?"],
    "saved": ["how much revenue have we saved?",
        "revenue saved kitna hua?", "saved amount show karo",
        "what have we retained so far?"],
    "high_risk": ["how many high risk customers?",
        "high risk count batao", "kitne customers danger me hai?",
        "how many may leave soon?"],
    "segments": ["which segment is worst?",
        "segment wise problem kahan hai?",
        "which group has most revenue at risk?"],
    "playbooks": ["which playbook should I launch?",
        "playbooks status batao", "best playbook for now?"],
    "assignments": ["assignment status kya hai?",
        "how many pending interventions?",
        "team workload batao", "pending assigned active completed?"],
    "drift": ["did risk change from last upload?",
        "drift check batao", "risk shift hua kya?",
        "compare with previous file"],
    "mails": ["saved mails status?", "kitne mails pending hai?",
        "how many mails waiting to send?"],
    "next_action": ["what should I do next?",
        "next best action kya hai?", "ab kya karna chahiye?",
        "suggest my next step"],
}

def grounded_answer(intent, ctx):
    c, h = ctx["customers"], ctx["high_risk"]
    rev, saved = ctx["revenue_at_risk_inr"], ctx["revenue_saved_inr"]
    sv, svr = ctx["saveable_customers"], ctx["saveable_revenue_inr"]
    d = ctx["top_drivers"]
    st = ctx["intervention_stages"]
    if intent == "revenue_risk":
        return (f"**Revenue at risk**\n\n{inr(rev)}/month is "
                f"exposed across {h} high-risk {ctx['entity']}, "
                f"out of {c} in {ctx['filename']}. Top driver: "
                f"{d[0]['label']} ({d[0]['share']}%).\n\n"
                f"**Next action:** start with the {sv} saveable "
                f"{ctx['entity']} ({inr(svr)}/month focus).")
    if intent == "summary":
        return (f"**Workspace summary**\n\n{c} {ctx['entity']}, "
                f"{h} high-risk, {inr(rev)}/month at risk, "
                f"{sv} saveable, {inr(saved)}/month saved so far. "
                f"Top driver: {d[0]['label']}.\n\n**Next "
                f"action:** assign saveable {ctx['entity']} first.")
    if intent == "contact_first":
        return (f"**Contact saveable first**\n\n{sv} "
                f"{ctx['entity']} are mid-high risk where acting "
                f"now has the best chance ({inr(svr)}/month "
                f"focus). Highest risk alone is not the best "
                f"order.\n\n**Next action:** say 'assign top 20'.")
    if intent == "drivers":
        return (f"**Top drivers**\n\n1. {d[0]['label']} — "
                f"{d[0]['share']}%\n2. {d[1]['label']} — "
                f"{d[1]['share']}%\n\nAssociation from your "
                f"file, not proof of cause.\n\n**Next action:** "
                f"check Segments for where this concentrates.")
    if intent == "saved":
        if saved:
            return (f"**Revenue saved**\n\n{inr(saved)}/month "
                    f"from {ctx['revenue_saved_customers']} "
                    f"confirmed renewals. Counted only from real "
                    f"outcomes your team recorded.\n\n**Next "
                    f"action:** keep resolving assigned cases.")
        return ("**Revenue saved**\n\n₹0 so far — no Renewal "
                "Confirmed outcomes recorded yet.\n\n**Next "
                "action:** assign saveable customers and record "
                "outcomes with notes.")
    if intent == "high_risk":
        pct = round(h / c * 100) if c else 0
        return (f"**High-risk {ctx['entity']}**\n\n{h} of {c} "
                f"({pct}%) are high-risk in the current file.\n\n"
                f"**Next action:** open High-Risk, or say "
                f"'assign top 20'.")
    if intent == "segments":
        s = ctx["segments_top"][0]
        return (f"**Segment to watch**\n\n{s['segment']} — "
                f"{s['customers']} {ctx['entity']}, "
                f"{inr(s['revenue_at_risk_inr'])}/month at risk, "
                f"the largest shown segment exposure.\n\n**Next "
                f"action:** open Segments for the full split.")
    if intent == "playbooks":
        b = max(ctx["playbooks"], key=lambda x: x["eligible"])
        return (f"**Playbooks**\n\n'{b['title']}' has the most "
                f"eligible right now: {b['eligible']} "
                f"{ctx['entity']}, {b['pending']} drafts pending "
                f"approval.\n\n**Next action:** say 'launch "
                f"playbook' or review in Playbooks.")
    if intent == "assignments":
        return (f"**Intervention status**\n\nPending "
                f"{st['pending']} · Assigned {st['assigned']} · "
                f"Active {st['active']} · Completed "
                f"{st['completed']}.\n\n**Next action:** clear "
                f"Pending by assigning saveable {ctx['entity']}.")
    if intent == "drift":
        dr = ctx["drift"]
        if dr.get("available"):
            return (f"**Risk shift: {dr['status']}**\n\nAverage "
                    f"risk moved {dr['mean_risk_before']}% → "
                    f"{dr['mean_risk_now']}% versus the previous "
                    f"upload.\n\n**Next action:** if Shifted, "
                    f"check what changed in the new file.")
        return ("**Risk shift check**\n\nBaseline set from the "
                "current file — no previous upload to compare "
                "yet, so no drift number is shown.\n\n**Next "
                "action:** upload the next file to see the shift.")
    if intent == "mails":
        m = ctx["saved_mails"]
        return (f"**Saved mails**\n\n{m['saved_pending']} saved "
                f"and ready · {m['sent']} already sent.\n\n"
                f"**Next action:** say 'launch all saved mails' "
                f"to send the waiting ones.")
    return (f"**Next best action**\n\nWork the {sv} saveable "
            f"{ctx['entity']} first ({inr(svr)}/month focus), "
            f"then the remaining {h} high-risk. Top driver: "
            f"{d[0]['label']}.\n\n**Next action:** say 'assign "
            f"top 20' and contact them today.")

rng = random.Random(2027)
intents = list(PHRASES)
for i in range(2600):
    ind = INDUSTRIES[i % len(INDUSTRIES)]
    ctx = make_ctx(rng, ind)
    intent = intents[i % len(intents)]
    q = rng.choice(PHRASES[intent])
    add(q, grounded_answer(intent, ctx), ctx)

# Tool actions with varied counts / phrasings
for i in range(360):
    n = rng.choice([5, 10, 15, 20, 25, 30, 40, 50])
    kind = i % 6
    if kind == 0:
        add(rng.choice([f"assign top {n}", f"assign top {n} to me",
                        f"top {n} assign karo",
                        f"give me top {n} high risk"]),
            f"**Assigned {n} customers to you**\n\nHighest-risk "
            f"unassigned first, in your Team & Outreach queue."
            f"\n\n**Next action:** contact highest saveability "
            f"first.")
    elif kind == 1:
        add(rng.choice(["launch all saved mails",
                        "send saved mails", "saved mails bhej do",
                        "launch my saved mails now"]),
            "**Saved mails launched**\n\nSent from your "
            "connected Gmail; status is now Sent with the time."
            "\n\n**Next action:** check replies and resolve "
            "outcomes.")
    elif kind == 2:
        add(rng.choice(["launch playbook", "run best playbook",
                        "playbook start karo",
                        "launch win-back playbook"]),
            "**Playbook launched**\n\nEligible customers queued "
            "with drafted messages; cooldown customers skipped."
            "\n\n**Next action:** review drafts in Playbooks.")
    elif kind == 3:
        add(rng.choice(["approve playbook drafts",
                        "approve all drafts", "drafts approve karo"]),
            "**Drafts approved**\n\nApproved messages are queued "
            "in Team & Outreach.\n\n**Next action:** launch "
            "saved mails when ready.")
    elif kind == 4:
        add(rng.choice([f"top {n} high risk ids",
                        f"show top {n} risky customers",
                        f"top {n} list batao"]),
            f"**Top {n} high-risk customers**\n\nListed highest "
            f"risk first from your live file, with main driver "
            f"per customer.\n\n**Next action:** assign these "
            f"first from High-Risk.")
    else:
        add(rng.choice(["gmail connected hai kya?",
                        "is gmail working?", "gmail status"]),
            "**Gmail status**\n\nI check the live connection "
            "and confirm connected or not — the address itself "
            "is never shown.\n\n**Next action:** connect in "
            "Integrations if not connected.")

# How-to / platform help phrasing variations
HOWTO = [
    ("upload csv", "Data & Upload",
     "Upload your customer CSV there; columns are detected "
     "automatically and every page fills from the file."),
    ("invite team member", "Users & Roles",
     "Admins invite with name, email and role; they set their "
     "own password on first login."),
    ("connect gmail", "Integrations",
     "Connect organisation Gmail with an App Password; mails "
     "then send from your own Gmail."),
    ("change user role", "Users & Roles",
     "Admins can change Analyst/Viewer roles; Analysts cannot "
     "assign roles."),
    ("see audit log", "Audit Log",
     "Every important workspace action in order, with who did "
     "it."),
    ("restore old upload", "Data & Upload",
     "Upload History → Restore & Resume brings that run back "
     "with assignments and outcomes."),
    ("mark pipeline complete", "Data & Upload",
     "Archives the current run cleanly; history is never "
     "deleted and can be restored."),
    ("send announcement", "Announcements",
     "Owner-only: target by audience, organisation and plan, "
     "preview live, then send."),
    ("change organisation plan", "Owner Console",
     "Owner-only: Change plan applies on the spot with a "
     "confirmation card."),
    ("suspend organisation", "Owner Console",
     "Owner-only: Suspend/Activate applies immediately; "
     "suspended users cannot sign in."),
    ("reset password", "sign-in page",
     "Forgot password sends a short-lived reset link if the "
     "account exists."),
    ("export report", "Reports",
     "Generate the executive summary from your live data "
     "there."),
]
for i in range(360):
    topic, page, how = HOWTO[i % len(HOWTO)]
    q = rng.choice([f"how do I {topic}?", f"{topic} kaise karu?",
                    f"where is {topic} option?",
                    f"help me {topic}"])
    add(q, f"**{topic.title()}**\n\nGo to {page}. {how}\n\n"
           f"**Next action:** open {page}.")

# Unseen / missing-column grounding variations
MISSING = ["salary", "city", "age", "gender", "pincode",
           "ad spend", "competitor price", "employee count",
           "gst number", "blood group", "exam marks",
           "vehicle number"]
for i in range(300):
    col = MISSING[i % len(MISSING)]
    ind = INDUSTRIES[i % len(INDUSTRIES)]
    ctx = make_ctx(rng, ind)
    ctx["columns"] = ["id", ind[2], "tenure_months"]
    q = rng.choice([f"what is average {col}?",
                    f"{col} wise split batao",
                    f"show {col} of my customers",
                    f"how many by {col}?"])
    add(q, f"**Not in your data**\n\nYour file has id, {ind[2]} "
           f"and tenure_months — no {col} column, so I cannot "
           f"answer without inventing values.\n\n**Next action:** "
           f"add a {col} column and re-upload.", ctx)

# Empty-workspace variations (no data yet)
for i in range(120):
    q = rng.choice(["how much revenue at risk?",
                    "who is high risk?", "summary batao",
                    "top drivers kya hai?"])
    add(q, "**No data yet**\n\nYour workspace is empty — "
           "nothing is pre-filled. Upload a customer CSV and I "
           "will answer from your real numbers.\n\n**Next "
           "action:** Data & Upload → upload CSV.",
        {"customers": 0, "filename": None})

# Deduplicate identical user+assistant pairs
seen = set()
unique = []
for r in rows:
    key = (r["messages"][1]["content"],
           r["messages"][2]["content"])
    if key in seen:
        continue
    seen.add(key)
    unique.append(r)
rows = unique
random.shuffle(rows)
split = 250
eval_rows, train_rows = rows[:split], rows[split:]
(OUT / "train.jsonl").write_text(
    "\n".join(json.dumps(r) for r in train_rows) + "\n")
(OUT / "eval.jsonl").write_text(
    "\n".join(json.dumps(r) for r in eval_rows) + "\n")
print(f"train={len(train_rows)} eval={len(eval_rows)}")
