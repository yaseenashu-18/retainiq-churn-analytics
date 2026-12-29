"""Direct outreach: click-to-call / SMS / WhatsApp via Twilio or
Vonage (env-configured), mandatory outcome logging, feedback loop.
"""
import os


class OutreachProvider:
    def __init__(self, http=None):
        self.provider = os.environ.get("OUTREACH_PROVIDER", "")
        self.http = http

    def send_message(self, channel, to, body):
        if channel not in ("sms", "whatsapp", "call"):
            raise ValueError("channel must be sms, whatsapp or call")
        if not self.provider:
            return {"sent": False, "reason": "provider not configured",
                    "channel": channel, "to": to}
        if self.provider in ("whatsapp_oss", "waha", "evolution"):
            return WhatsAppOSSAdapter(self.http).send(to, body)
        if self.provider == "smtp":
            return send_email_smtp(to, "A message from your provider",
                                   body)
        if self.provider == "twilio":
            return self._twilio(channel, to, body)
        if self.provider == "vonage":
            return self._vonage(channel, to, body)
        raise ValueError(f"unknown OUTREACH_PROVIDER {self.provider}")

    def _client(self):
        import httpx
        return self.http or httpx.Client(timeout=15, trust_env=False)

    def _twilio(self, channel, to, body):
        sid = os.environ["TWILIO_ACCOUNT_SID"]
        token = os.environ["TWILIO_AUTH_TOKEN"]
        sender = os.environ["TWILIO_FROM_NUMBER"]
        prefix = "whatsapp:" if channel == "whatsapp" else ""
        resp = self._client().post(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
            auth=(sid, token),
            data={"From": prefix + sender, "To": prefix + to,
                  "Body": body})
        resp.raise_for_status()
        return {"sent": True, "provider": "twilio",
                "id": resp.json().get("sid")}

    def _vonage(self, channel, to, body):
        resp = self._client().post(
            "https://rest.nexmo.com/sms/json",
            json={"api_key": os.environ["VONAGE_API_KEY"],
                  "api_secret": os.environ["VONAGE_API_SECRET"],
                  "from": os.environ.get("VONAGE_FROM", "RetainIQ"),
                  "to": to, "text": body})
        resp.raise_for_status()
        return {"sent": True, "provider": "vonage"}


def log_contact(db, org_id, customer_id, channel, outcome, root_cause,
                actor):
    """Mandatory root-cause note; feedback feeds the analytics engine
    as a feature event + audit entry."""
    if not outcome or not root_cause:
        raise ValueError("outcome and root_cause note are mandatory")
    from .feedback_cluster import tag_note
    theme = tag_note(root_cause)
    db.ingest_records(org_id, [{
        "customerID": customer_id, "last_contact_channel": channel,
        "last_contact_outcome": outcome,
        "churn_root_cause": root_cause,
        "root_cause_theme": theme["theme"]}],
        source="outreach_feedback")
    try:
        intervention = db.create_intervention(
            org_id, customer_id, "outreach", owner=actor,
            notes=root_cause)
        db.update_intervention(org_id, intervention["id"],
                               "responded" if outcome == "responded"
                               else "sent",
                               root_cause_theme=theme["theme"])
    except Exception:
        pass
    db.audit(org_id, actor, "customer_contacted",
             {"customer": customer_id, "channel": channel,
              "outcome": outcome, "root_cause": root_cause})
    return {"logged": True, "customer": customer_id,
            "outcome": outcome, "root_cause_theme": theme}


class WhatsAppOSSAdapter:
    """Self-hosted WhatsApp gateway (WAHA / Evolution API) webhook
    adapter. Config: WHATSAPP_OSS_URL, WHATSAPP_OSS_API_KEY,
    WHATSAPP_OSS_SESSION."""

    def __init__(self, http=None):
        self.url = os.environ.get("WHATSAPP_OSS_URL", "")
        self.api_key = os.environ.get("WHATSAPP_OSS_API_KEY", "")
        self.session = os.environ.get("WHATSAPP_OSS_SESSION", "default")
        self.http = http

    def send(self, to, body):
        if not self.url:
            return {"sent": False, "reason": "WHATSAPP_OSS_URL not set"}
        import httpx
        client = self.http or httpx.Client(timeout=15, trust_env=False)
        headers = {"X-Api-Key": self.api_key} if self.api_key else {}
        resp = client.post(
            self.url, headers=headers,
            json={"session": self.session, "chatId": f"{to}@c.us",
                  "text": body})
        resp.raise_for_status()
        return {"sent": True, "provider": "whatsapp_oss",
                "id": (resp.json() or {}).get("id")}


def send_email_smtp(to, subject, body):
    """Local/self-hosted SMTP driver. Config: SMTP_HOST, SMTP_PORT,
    SMTP_USER, SMTP_PASSWORD, SMTP_FROM, SMTP_TLS."""
    import smtplib
    from email.message import EmailMessage
    host = os.environ.get("SMTP_HOST", "")
    if not host:
        return {"sent": False, "reason": "SMTP_HOST not set"}
    message = EmailMessage()
    message["From"] = os.environ.get("SMTP_FROM", "retainiq@localhost")
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    port = int(os.environ.get("SMTP_PORT", "587"))
    with smtplib.SMTP(host, port, timeout=15) as server:
        if os.environ.get("SMTP_TLS", "1") == "1":
            server.starttls()
        if os.environ.get("SMTP_USER"):
            server.login(os.environ["SMTP_USER"],
                         os.environ.get("SMTP_PASSWORD", ""))
        server.send_message(message)
    return {"sent": True, "provider": "smtp", "to": to}


def action_link(channel, target):
    """Native tel:/mailto:/WhatsApp deep links for rep devices."""
    if channel == "call":
        return f"tel:{target}"
    if channel == "email":
        return f"mailto:{target}"
    if channel == "whatsapp":
        return f"https://wa.me/{''.join(c for c in target if c.isdigit())}"
    raise ValueError("channel must be call, email or whatsapp")
