import pytest

from apps.accounts.models import Role

from .conftest import make_user

pytestmark = pytest.mark.django_db


def keys(client):
    return [m["key"] for m in client.get("/api/modules").data]


def test_modules_require_auth(api):
    assert api.get("/api/modules").status_code in (401, 403)


def test_viewer_does_not_see_workflows_or_admin(auth_client):
    k = keys(auth_client)
    assert "risk" in k and "workflows" not in k and "administration" not in k


def test_manager_sees_workflows_not_admin(api):
    api.force_authenticate(make_user("m@example.com", Role.MANAGER))
    k = keys(api)
    assert "workflows" in k and "administration" not in k


def test_admin_sees_everything(api, admin_user):
    api.force_authenticate(admin_user)
    k = keys(api)
    assert "administration" in k and len(k) == 13


def test_disabled_module_is_hidden(api, admin_user, settings):
    settings.DISABLED_MODULES = {"bcm"}
    api.force_authenticate(admin_user)
    assert "bcm" not in keys(api)


def test_user_admin_forbidden_for_non_admin(auth_client):
    assert auth_client.get("/api/users/").status_code == 403


def test_user_admin_create_update_no_delete(api, admin_user):
    api.force_authenticate(admin_user)
    r = api.post(
        "/api/users/",
        {"email": "New@Example.com", "role": "manager", "password": "Another-long-pass-12"},
        format="json",
    )
    assert r.status_code == 201 and r.data["email"] == "new@example.com"
    assert "password" not in r.data
    uid = r.data["id"]
    assert api.patch(f"/api/users/{uid}/", {"is_active": False}, format="json").status_code == 200
    assert api.delete(f"/api/users/{uid}/").status_code == 405


def test_user_admin_local_user_needs_password(api, admin_user):
    api.force_authenticate(admin_user)
    r = api.post("/api/users/", {"email": "x@example.com", "role": "viewer"}, format="json")
    assert r.status_code == 400


def test_user_admin_sso_user_without_password(api, admin_user):
    api.force_authenticate(admin_user)
    r = api.post(
        "/api/users/",
        {"email": "s@example.com", "role": "viewer", "auth_source": "entra"},
        format="json",
    )
    assert r.status_code == 201


def test_health(client, db):
    assert client.get("/health").json() == {"status": "ok"}
