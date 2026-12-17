import pytest
from rest_framework.test import APIClient

from apps.accounts.models import AuthEvent, Role, User

from .conftest import PASSWORD, make_user

pytestmark = pytest.mark.django_db


def login(client, email="user@example.com", password=PASSWORD):
    return client.post("/api/auth/login", {"email": email, "password": password}, format="json")


def test_login_ok_and_me(api, user):
    r = login(api)
    assert r.status_code == 200 and r.data["email"] == "user@example.com"
    assert api.get("/api/auth/me").data["role"] == "viewer"
    assert AuthEvent.objects.filter(success=True, kind="login", user=user).count() == 1


def test_login_email_is_case_insensitive(api, user):
    assert login(api, "USER@Example.COM").status_code == 200


def test_login_wrong_password_is_generic(api, user):
    r = login(api, password="nope")
    assert r.status_code == 400 and r.data["code"] == "invalid_credentials"
    r2 = login(api, "ghost@example.com")  # stessa risposta per utente inesistente
    assert r2.status_code == 400 and r2.data["code"] == "invalid_credentials"


def test_inactive_user_cannot_login(api, user):
    user.is_active = False
    user.save()
    assert login(api).status_code == 400


def test_sso_user_cannot_use_local_login(api, db):
    sso = User.objects.create_user("sso@example.com", password=None, auth_source="entra")
    assert sso.has_usable_password() is False
    assert login(api, "sso@example.com").status_code == 400


def test_lockout_after_repeated_failures(api, user):
    for _ in range(5):
        assert login(api, password="bad").status_code == 400
    r = login(api)  # anche con la password giusta
    assert r.status_code == 429 and r.data["code"] == "too_many_attempts"


def test_success_resets_failure_streak(api, user):
    for _ in range(3):
        login(api, password="bad")
    assert login(api).status_code == 200
    for _ in range(3):
        login(api, password="bad")
    assert login(api).status_code == 200  # 3 < 5: nessun blocco


def test_local_login_can_be_disabled(api, user):
    from apps.accounts.authconfig import load_row

    row = load_row()
    row.local_login_enabled = False
    row.save()
    r = login(api)
    assert r.status_code == 403 and r.data["code"] == "local_login_disabled"


def test_login_requires_csrf(user):
    client = APIClient(enforce_csrf_checks=True)
    r0 = login(client)
    assert r0.status_code == 403 and r0.json()["code"] == "csrf_failed"
    token = client.get("/api/auth/config").data["csrf_token"]
    r = client.post(
        "/api/auth/login",
        {"email": "user@example.com", "password": PASSWORD},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r.status_code == 200


def test_logout(api, user):
    login(api)
    assert api.post("/api/auth/logout").status_code == 204
    assert api.get("/api/auth/me").status_code in (401, 403)


def test_me_requires_auth(api):
    assert api.get("/api/auth/me").status_code in (401, 403)


def test_profile_update_cannot_change_role(auth_client, user):
    r = auth_client.patch("/api/auth/me", {"language": "en", "role": "admin"}, format="json")
    assert r.status_code == 200
    user.refresh_from_db()
    assert user.language == "en" and user.role == Role.VIEWER


def test_password_change(api, user):
    login(api)
    bad = api.post(
        "/api/auth/password",
        {"current_password": "x", "new_password": "A-brand-new-pass-77"},
        format="json",
    )
    assert bad.status_code == 400
    weak = api.post(
        "/api/auth/password", {"current_password": PASSWORD, "new_password": "short"}, format="json"
    )
    assert weak.status_code == 400
    ok = api.post(
        "/api/auth/password",
        {"current_password": PASSWORD, "new_password": "A-brand-new-pass-77"},
        format="json",
    )
    assert ok.status_code == 204
    assert api.get("/api/auth/me").status_code == 200  # la sessione corrente resta valida
    assert login(APIClient(), password="A-brand-new-pass-77").status_code == 200


def test_password_change_forbidden_for_sso(api, db):
    sso = User.objects.create_user("sso@example.com", password=None, auth_source="entra")
    api.force_authenticate(sso)
    r = api.post(
        "/api/auth/password", {"current_password": "a", "new_password": "b"}, format="json"
    )
    assert r.status_code == 403 and r.data["code"] == "password_managed_by_sso"


def test_email_unique_case_insensitive(db):
    make_user("Dup@example.com")
    with pytest.raises(Exception):  # noqa: B017 - IntegrityError
        make_user("dup@EXAMPLE.com")


def test_secure_cookies_follow_public_url_scheme():
    import importlib
    import os

    from config import settings as s

    old = dict(os.environ)
    try:
        os.environ.pop("GRC_SECURE_COOKIES", None)
        os.environ["GRC_PUBLIC_URL"] = "http://10.0.0.5:8080"
        assert importlib.reload(s).SECURE_COOKIES is False
        os.environ["GRC_PUBLIC_URL"] = "https://grc.example.com"
        assert importlib.reload(s).SECURE_COOKIES is True
        os.environ["GRC_SECURE_COOKIES"] = (
            "0"  # residuo di una vecchia prova in HTTP: ignorato con https
        )
        assert importlib.reload(s).SECURE_COOKIES is True
    finally:
        os.environ.clear()
        os.environ.update(old)
        importlib.reload(s)
