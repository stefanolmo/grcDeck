import pytest

from apps.accounts import crypto, entra
from apps.accounts.models import AuthEvent, AuthSettings, AuthSource, Role, User
from apps.core.exceptions import ApiError

from .conftest import make_user

pytestmark = pytest.mark.django_db
TENANT = "11111111-1111-1111-1111-111111111111"

PUBLIC = "https://grc.example.com"


@pytest.fixture(autouse=True)
def _entra_cfg(request, settings):
    """Configura Entra come farebbe l'admin da interfaccia. Override: @pytest.mark.entra(...)."""
    opts = {"enabled": True, "auto": False, "role": "viewer"}
    marker = request.node.get_closest_marker("entra")
    if marker:
        opts.update(marker.kwargs)
    settings.PUBLIC_URL = PUBLIC
    AuthSettings.objects.update_or_create(
        pk=1,
        defaults=dict(
            entra_enabled=opts["enabled"],
            tenant_id=TENANT,
            client_id="cid",
            client_secret_enc=crypto.encrypt("sec"),
            auto_provision=opts["auto"],
            default_role=opts["role"],
            local_login_enabled=True,
        ),
    )


def claims(**kw):
    base = {
        "tid": TENANT,
        "oid": "oid-1",
        "email": "Mario.Rossi@Example.com",
        "given_name": "Mario",
        "family_name": "Rossi",
    }
    return {**base, **kw}


class TestResolveUser:
    def test_links_existing_user_by_email_on_first_login(self):
        u = make_user("mario.rossi@example.com", Role.MANAGER)
        got = entra.resolve_user(claims())
        assert got.pk == u.pk and got.entra_oid == "oid-1"
        assert got.auth_source == AuthSource.ENTRA and not got.has_usable_password()
        assert got.role == Role.MANAGER  # il ruolo non viene toccato

    def test_matches_by_oid_even_if_email_changed(self):
        u = make_user("old@example.com")
        entra.resolve_user(claims(email="old@example.com"))
        got = entra.resolve_user(claims(email="new@example.com"))
        assert got.pk == u.pk

    def test_unknown_user_rejected_without_auto_provision(self):
        with pytest.raises(ApiError) as e:
            entra.resolve_user(claims())
        assert e.value.code == "entra_user_not_provisioned"
        assert User.objects.count() == 0

    def test_wrong_tenant_rejected(self):
        with pytest.raises(ApiError) as e:
            entra.resolve_user(claims(tid="22222222-2222-2222-2222-222222222222"))
        assert e.value.code == "entra_wrong_tenant"

    def test_missing_claims_rejected(self):
        with pytest.raises(ApiError):
            entra.resolve_user({"tid": TENANT})

    def test_email_bound_to_other_oid_is_a_conflict(self):
        u = make_user("mario.rossi@example.com")
        u.entra_oid = "someone-else"
        u.save()
        with pytest.raises(ApiError) as e:
            entra.resolve_user(claims())
        assert e.value.code == "entra_identity_conflict"

    def test_disabled_account_rejected(self):
        u = make_user("mario.rossi@example.com")
        u.is_active = False
        u.save()
        with pytest.raises(ApiError) as e:
            entra.resolve_user(claims())
        assert e.value.code == "account_disabled"


@pytest.mark.entra(auto=True, role="contributor")
def test_auto_provision_creates_user_with_default_role():
    u = entra.resolve_user(claims())
    assert u.email == "mario.rossi@example.com" and u.role == Role.CONTRIBUTOR
    assert u.first_name == "Mario" and u.auth_source == AuthSource.ENTRA


@pytest.mark.entra(auto=True, role="admin-typo")
def test_auto_provision_never_grants_unknown_role():
    assert entra.resolve_user(claims()).role == Role.VIEWER


@pytest.mark.entra(enabled=False)
def test_entra_endpoints_404_when_disabled(api):
    assert api.get("/api/auth/entra/login").status_code == 404


def test_callback_success_logs_in_and_redirects(api, monkeypatch):
    make_user("mario.rossi@example.com")

    class FakeClient:
        def authorize_access_token(self, request):
            request.session["post_login_next"] = "/risk"
            return {"userinfo": claims()}

    monkeypatch.setattr(entra, "client", lambda: FakeClient())
    r = api.get("/api/auth/entra/callback")
    assert r.status_code == 302 and r["Location"] == "https://grc.example.com/risk"
    assert api.get("/api/auth/me").data["email"] == "mario.rossi@example.com"
    assert AuthEvent.objects.filter(method="entra", success=True).exists()


def test_callback_unprovisioned_redirects_with_error(api, monkeypatch):
    class FakeClient:
        def authorize_access_token(self, request):
            return {"userinfo": claims()}

    monkeypatch.setattr(entra, "client", lambda: FakeClient())
    r = api.get("/api/auth/entra/callback")
    assert r["Location"] == "https://grc.example.com/login?error=entra_user_not_provisioned"
    assert api.get("/api/auth/me").status_code in (401, 403)


def test_callback_bad_token_redirects_with_error(api, monkeypatch):
    class FakeClient:
        def authorize_access_token(self, request):
            raise ValueError("mismatching_state")

    monkeypatch.setattr(entra, "client", lambda: FakeClient())
    r = api.get("/api/auth/entra/callback")
    assert r["Location"].endswith("/login?error=entra_failed")


def test_login_redirect_rejects_open_redirect(api, monkeypatch):
    seen = {}

    class FakeClient:
        def authorize_redirect(self, request, uri):
            seen["next"] = request.session["post_login_next"]
            seen["uri"] = uri
            from django.http import HttpResponseRedirect

            return HttpResponseRedirect("https://login.microsoftonline.com/x")

    monkeypatch.setattr(entra, "client", lambda: FakeClient())
    api.get("/api/auth/entra/login", {"next": "//evil.com/x"})
    assert seen["next"] == "/"
    assert seen["uri"] == "https://grc.example.com/api/auth/entra/callback"
    api.get("/api/auth/entra/login", {"next": "/risk?tab=1"})
    assert seen["next"] == "/risk?tab=1"
