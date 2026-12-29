"""Org secrets encrypted at rest.

Default: Fernet (AES-128-CBC + HMAC) with env-supplied key
SECRETS_ENCRYPTION_KEY (urlsafe base64 32 bytes). Interface matches
an OpenBao/Vault KV backend so swapping later changes only this file:
get_org_secret / set_org_secret.
"""
import os

from cryptography.fernet import Fernet


class SecretsStore:
    def __init__(self, db, key=None):
        self.db = db
        key = key or os.environ.get("SECRETS_ENCRYPTION_KEY")
        if not key:
            raise RuntimeError("SECRETS_ENCRYPTION_KEY is required")
        self.fernet = Fernet(key.encode() if isinstance(key, str) else key)

    def set_org_secret(self, org_id, plaintext):
        ciphertext = self.fernet.encrypt(plaintext.encode()).decode()
        self.db.set_org_secret(org_id, f"fernet:{ciphertext}")

    def get_org_secret(self, org_id):
        stored = self.db.org_secret(org_id)
        if not stored:
            return None
        if stored.startswith("fernet:"):
            return self.fernet.decrypt(
                stored[len("fernet:"):].encode()).decode()
        return stored  # legacy plaintext, migrate on next write


class OpenBaoSecretsStore:
    """OpenBao/Vault KV v2 backend (same interface). Activated when
    OPENBAO_ADDR + OPENBAO_TOKEN are set; secrets never touch the DB."""

    def __init__(self, addr=None, token=None, mount="secret", http=None):
        import httpx
        self.addr = (addr or os.environ["OPENBAO_ADDR"]).rstrip("/")
        self.token = token or os.environ["OPENBAO_TOKEN"]
        self.mount = mount
        self.http = http or httpx.Client(timeout=10, trust_env=False)

    def _path(self, org_id):
        return f"{self.addr}/v1/{self.mount}/data/retainiq/orgs/{org_id}"

    def set_org_secret(self, org_id, plaintext):
        resp = self.http.post(
            self._path(org_id),
            headers={"X-Vault-Token": self.token},
            json={"data": {"crm_webhook_secret": plaintext}})
        resp.raise_for_status()

    def get_org_secret(self, org_id):
        resp = self.http.get(self._path(org_id),
                             headers={"X-Vault-Token": self.token})
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.json()["data"]["data"]["crm_webhook_secret"]


def make_secrets_store(db):
    if os.environ.get("OPENBAO_ADDR"):
        return OpenBaoSecretsStore()
    return SecretsStore(db)
