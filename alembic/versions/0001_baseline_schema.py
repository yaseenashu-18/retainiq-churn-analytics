"""Baseline schema from production/db/schema.sql + interventions."""
from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    schema = (Path(__file__).resolve().parents[2]
              / "production" / "db" / "schema.sql").read_text()
    for statement in schema.split(";\n"):
        statement = statement.strip()
        if statement and not statement.startswith("--"):
            op.execute(statement)


def downgrade():
    for table in ("alerts_sent", "interventions", "audit_log",
                  "identities", "user_roles", "webhook_nonces",
                  "org_secrets", "model_artifacts", "model_versions",
                  "jobs", "scores", "feature_events", "users",
                  "orgs"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
