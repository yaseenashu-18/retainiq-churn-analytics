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
    db.ingest_records(org_id, [{
        "customerID": customer_id, "last_contact_channel": channel,
        "last_contact_outcome": outcome,
        "churn_root_cause": root_cause}], source="outreach_feedback")
    db.audit(org_id, actor, "customer_contacted",
             {"customer": customer_id, "channel": channel,
              "outcome": outcome, "root_cause": root_cause})
    return {"logged": True, "customer": customer_id,
            "outcome": outcome}
