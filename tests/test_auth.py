"""Authentication, RBAC, and page-route protection tests."""

from tests.conftest import login_as


def test_unauthenticated_api_returns_401(client):
    r = client.get("/api/v1/patients")
    assert r.status_code == 401


def test_unauthenticated_page_redirects_to_login(client):
    r = client.get("/dashboard")
    assert r.status_code == 302
    assert "/login" in r.headers["Location"]


def test_login_logout_flow(client):
    r = login_as(client, "admin", "AdminPass123!")
    assert r.status_code == 200
    assert r.get_json()["ok"] is True

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.get_json()["data"]["role"] == "admin"

    out = client.post("/api/v1/auth/logout")
    assert out.status_code == 200

    assert client.get("/api/v1/auth/me").status_code == 401


def test_invalid_and_inactive_login_rejected(client):
    r1 = login_as(client, "admin", "WrongPassword")
    assert r1.status_code == 401

    r2 = login_as(client, "disabled", "DisabledPass123!")
    assert r2.status_code == 403


def test_rbac_blocks_non_admin_user_management_and_audit(client):
    login_as(client, "researcher", "ResearchPass123!")
    assert client.get("/api/v1/users").status_code == 403
    assert client.get("/api/v1/audit-logs").status_code == 403
    assert client.get("/users").status_code == 403
    assert client.get("/audit-logs").status_code == 403
    assert client.put("/api/v1/settings", json={"app_name": "HACKED"}).status_code == 403


def test_all_primary_pages_render_offline_for_admin(client):
    login_as(client, "admin", "AdminPass123!")
    for path in (
        "/dashboard",
        "/patients",
        "/patients/register",
        "/abr",
        "/oae",
        "/sessions",
        "/results",
        "/analysis",
        "/history",
        "/reports",
        "/hardware",
        "/users",
        "/audit-logs",
        "/settings",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"Failed on {path}: {resp.status_code}"
        html = resp.data.decode("utf-8")
        # Ensure zero external CDN dependencies at runtime
        assert "https://cdn." not in html
        assert "https://fonts.googleapis.com" not in html

