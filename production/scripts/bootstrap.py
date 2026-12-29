"""Bootstrap first org + admin identity (strict mode safe).

Usage inside the api container:
  python scripts/bootstrap.py --org-name "Acme" \
      --admin-sub <keycloak-user-uuid> --admin-email admin@acme.com
Prints the org UUID. Run once; refuses to create a duplicate org name.
"""
import argparse
import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import select, text

from app.db import Database, orgs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--org-name", required=True)
    parser.add_argument("--admin-sub", required=True,
                        help="Keycloak user ID (sub claim)")
    parser.add_argument("--admin-email", required=True)
    args = parser.parse_args()

    owner_url = os.environ.get("OWNER_DATABASE_URL") or os.environ[
        "DATABASE_URL"]
    db = Database(owner_url)
    org_id = str(uuid.uuid4())
    with db.session() as s:
        existing = s.execute(select(orgs).where(
            orgs.c.name == args.org_name)).first()
        if existing:
            raise SystemExit(f"org '{args.org_name}' already exists")
        s.execute(orgs.insert(), {"id": org_id, "name": args.org_name,
                                  "plan": "pilot", "status": "active"})
        s.commit()
    user_id = str(uuid.uuid4())
    db.provision_identity(args.admin_sub, org_id, user_id,
                          args.admin_email, ["admin"])
    db.audit(org_id, user_id, "bootstrap_org",
             {"org_name": args.org_name, "admin_email": args.admin_email})
    print(f"org_id={org_id}")
    print(f"admin_user_id={user_id}")


if __name__ == "__main__":
    main()
