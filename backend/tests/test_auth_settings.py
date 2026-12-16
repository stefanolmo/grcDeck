import pytest
import requests
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.accounts import crypto, entra
from apps.accounts.authconfig import get_config, load_row
from apps.accounts.models import AuthEvent, AuthSettings, AuthSource, Role, User

from .conftest import make_user

pytestmark = pytest.mark.django_db
URL = "/api/admin/auth-settings"
TENANT = "11111111-1111-1111-1111-111111111111"
CLIENT = "22222222-2222-2222-2222-222222222222"
SECRET = "s3cr3t-value~abc"
GOOD = {"entra_enabled": True, "tenant_id": TENANT, "client_id": CLIENT, "client_secret": SECRET}


@pytest.fixture
def adm(admin_user):
    c = APIClient()
    c.force_authenticate(admin_user)
    return c


def test_admin_only(auth_client):
    assert auth_client.get(URL).status_code == 403
    assert auth_client.patch(URL, {}, format="json").status_code == 403
    assert auth_client.post(URL + "/test", {}, format="json").status_code == 403


def test_initial_state_and_redirect_uri(adm, settings):
    settings.PUBLIC_URL = "https://grc.example.com"
    d = adm.get(URL).data
    assert d["entra_enabled"] is False and d["has_client_secret"] is False
    assert d["local_login_enabled"] is True
    assert d["redirect_uri"] == "https://grc.example.com/api/auth/entra/callback"


def test_save_never_returns_secret_and_encrypts_at_rest(adm):
    r = adm.patch(URL, GOOD, format="json")
    assert r.status_code == 200 and r.data["has_client_secret"] is True
    assert SECRET not in str(r.data) and SECRET not in str(adm.get(URL).data)
    row = AuthSettings.objects.get(pk=1)
    assert SECRET not in row.client_secret_enc and crypto.decrypt(row.client_secret_enc) == SECRET
    assert get_config().entra_ready


def test_secret_kept_when_omitted_and_clearable(adm):
    adm.patch(URL, GOOD, format="json")
    adm.patch(URL, {"auto_provision": True}, format="json")
    assert get_config().client_secret == SECRET
    # non si può lasciare Entra attivo senza secret
    r = adm.patch(URL, {"clear_client_secret": True}, format="json")
    assert r.status_code == 400 and r.data["code"] == "entra_incomplete"
    r = adm.patch(URL, {"entra_enabled": False, "clear_client_secret": True}, format="json")
    assert r.data["has_client_secret"] is False


def test_validation(adm):
    for bad, code in [
        ({"tenant_id": "contoso.onmicrosoft.com"}, "invalid_guid"),
        ({"client_id": "xyz"}, "invalid_guid"),
        ({"entra_enabled": "yes"}, "invalid_value"),
        ({"default_role": "ghost"}, "invalid_role"),
        ({"entra_enabled": True}, "entra_incomplete"),
    ]:
        r = adm.patch(URL, bad, format="json")
        assert r.status_code == 400 and r.data["code"] == code, (bad, r.data)


def test_login_page_config_follows_settings(adm, api):
    assert api.get("/api/auth/config").data["entra_enabled"] is False
    adm.patch(URL, GOOD, format="json")
    assert api.get("/api/auth/config").data["entra_enabled"] is True
    adm.patch(URL, {"entra_enabled": False}, format="json")
    assert api.get("/api/auth/config").data["entra_enabled"] is False


def test_entra_client_rebuilt_when_config_changes(adm, monkeypatch):
    built = []
    monkeypatch.setattr(entra, "_build", lambda cfg: built.append(cfg.client_secret) or object())
    entra._clients.clear()
    adm.patch(URL, GOOD, format="json")
    entra.client()
    entra.client()
    assert built == [SECRET]
    adm.patch(URL, {"client_secret": "another-secret"}, format="json")
    entra.client()
    assert built == [SECRET, "another-secret"]


def test_cannot_lock_out_all_admins(adm):
    adm.patch(URL, GOOD, format="json")
    r = adm.patch(URL, {"local_login_enabled": False}, format="json")
    assert r.status_code == 400 and r.data["code"] == "lockout_risk"  # nessun admin Entra provato
    User.objects.create_user(
        "boss@example.com", password=None, role=Role.ADMIN, auth_source=AuthSource.ENTRA
    )
    r = adm.patch(URL, {"local_login_enabled": False}, format="json")
    assert r.status_code == 400  # senza oid (mai entrato) non basta
    User.objects.filter(email="boss@example.com").update(entra_oid="oid-boss")
    r = adm.patch(URL, {"local_login_enabled": False}, format="json")
    assert r.status_code == 200 and r.data["local_login_enabled"] is False
    c = APIClient()
    assert c.get("/api/auth/config").data["local_enabled"] is False
    r = c.post("/api/auth/login", {"email": "admin@example.com", "password": "x"}, format="json")
    assert r.status_code == 403 and r.data["code"] == "local_login_disabled"


def test_at_least_one_login_method(adm):
    User.objects.create_user(
        "boss@example.com",
        password=None,
        role=Role.ADMIN,
        auth_source=AuthSource.ENTRA,
        entra_oid="oid-boss",
    )
    adm.patch(URL, GOOD, format="json")
    adm.patch(URL, {"local_login_enabled": False}, format="json")
    r = adm.patch(URL, {"entra_enabled": False}, format="json")
    assert r.status_code == 400 and r.data["code"] == "no_login_method"


def test_recovery_command_reenables_local_login(adm):
    row = load_row()
    row.local_login_enabled, row.entra_enabled = False, True
    row.save()
    call_command("enable_local_login", "--disable-entra")
    row.refresh_from_db()
    assert row.local_login_enabled and not row.entra_enabled


def test_change_is_audited_without_secret(adm):
    adm.patch(URL, GOOD, format="json")
    ev = AuthEvent.objects.get(kind="settings_change")
    assert ev.email == "admin@example.com" and SECRET not in ev.reason
    assert "client_secret" not in ev.reason


def test_env_seeds_first_load_only(settings, db):
    AuthSettings.objects.all().delete()
    settings.ENTRA_TENANT_ID, settings.ENTRA_CLIENT_ID = TENANT, CLIENT
    settings.ENTRA_CLIENT_SECRET = SECRET
    cfg = get_config()
    assert cfg.entra_ready and cfg.client_secret == SECRET
    settings.ENTRA_TENANT_ID = "ignored"  # dopo il seed vale il database
    assert get_config().tenant_id == TENANT


def test_crypto_roundtrip_and_tamper():
    token = crypto.encrypt("abc")
    assert token != "abc" and crypto.decrypt(token) == "abc"
    assert crypto.decrypt("garbage") == "" and crypto.encrypt("") == ""


# --- Verifica presso Microsoft (HTTP simulato) ---------------------------------------------
class FakeResp:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body or {}

    def json(self):
        return self._body


def post_test(adm, monkeypatch, resp=None, exc=None, body=None):
    seen = {}

    def fake_post(url, data=None, timeout=None):
        seen.update(url=url, data=data)
        if exc:
            raise exc
        return resp

    monkeypatch.setattr(requests, "post", fake_post)
    r = adm.post(URL + "/test", body if body is not None else GOOD, format="json")
    return r, seen


def test_verify_ok_sends_credentials_to_tenant_endpoint(adm, monkeypatch):
    r, seen = post_test(adm, monkeypatch, FakeResp(200, {"access_token": "x"}))
    assert r.status_code == 200 and r.data == {"ok": True}
    assert seen["url"] == f"https://login.microsoftonline.com/{TENANT}/oauth2/v2.0/token"
    assert seen["data"]["client_id"] == CLIENT and seen["data"]["client_secret"] == SECRET
    assert "access_token" not in str(r.data)


@pytest.mark.parametrize(
    "desc,code",
    [
        ("AADSTS90002: Tenant 'x' not found", "entra_tenant_not_found"),
        ("AADSTS700016: Application not found", "entra_app_not_found"),
        ("AADSTS7000215: Invalid client secret provided", "entra_invalid_secret"),
        ("AADSTS1234: boh\r\nTrace ID: 1", "entra_verify_failed"),
    ],
)
def test_verify_error_mapping(adm, monkeypatch, desc, code):
    r, _ = post_test(adm, monkeypatch, FakeResp(401, {"error_description": desc}))
    assert r.status_code == 400 and r.data["code"] == code


def test_verify_unreachable(adm, monkeypatch):
    r, _ = post_test(adm, monkeypatch, exc=requests.ConnectionError("no route"))
    assert r.status_code == 502 and r.data["code"] == "entra_unreachable"


def test_verify_uses_saved_secret_when_not_supplied(adm, monkeypatch):
    adm.patch(URL, GOOD, format="json")
    r, seen = post_test(adm, monkeypatch, FakeResp(200), body={})
    assert r.status_code == 200 and seen["data"]["client_secret"] == SECRET


def test_verify_requires_secret_and_ids(adm, monkeypatch):
    r, _ = post_test(
        adm, monkeypatch, FakeResp(200), body={"tenant_id": TENANT, "client_id": CLIENT}
    )
    assert r.data["code"] == "secret_required"
    r, _ = post_test(adm, monkeypatch, FakeResp(200), body={})
    assert r.data["code"] == "entra_incomplete"
    r, _ = post_test(adm, monkeypatch, FakeResp(200), body={"tenant_id": "bad"})
    assert r.data["code"] == "invalid_guid"


def test_user_created_with_make_user_helper_unaffected(db):
    assert make_user("x@example.com").auth_source == "local"
