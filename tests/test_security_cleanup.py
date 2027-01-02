import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "production"))
from app.auth import AuthContext  # noqa: E402


def ctx(role):
    return AuthContext(user_id="u", org_id="o", roles=(role,))


def test_viewer_read_only():
    ctx("viewer").require("read")
    for action in ("audit", "train", "manage_org"):
        try:
            ctx("viewer").require(action)
            raise AssertionError(action)
        except PermissionError as exc:
            assert "admin or analyst" in str(exc)


def test_admin_analyst_keep_access():
    for role in ("admin", "analyst", "owner"):
        ctx(role).require("audit")
        ctx(role).require("train")
