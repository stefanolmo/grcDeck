import pytest
from rest_framework.test import APIClient

from apps.accounts.models import AuthEvent, Role, User
from apps.entities.models import Revision

from .conftest import make_user

pytestmark = pytest.mark.django_db
PWD = "Another-long-pass-12"


def client_for(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def adm(admin_user):
    return client_for(admin_user)


def patch(c, user, **body):
    return c.patch(f"/api/users/{user.pk}/", body, format="json")


# --- disattivare / riattivare ---------------------------------------------------------
def test_admin_can_disable_and_reenable_other_user(adm, user):
    assert patch(adm, user, is_active=False).status_code == 200
    user.refresh_from_db()
    assert user.is_active is False
    assert patch(adm, user, is_active=True).data["is_active"] is True


def test_disabled_user_loses_session_and_cannot_login(adm, user):
    c = APIClient()
    assert (
        c.post(
            "/api/auth/login",
            {"email": user.email, "password": "correct-horse-battery-9"},
            format="json",
        ).status_code
        == 200
    )
    assert c.get("/api/auth/me").status_code == 200
    patch(adm, user, is_active=False)
    assert c.get("/api/auth/me").status_code in (401, 403)  # la sessione già aperta decade
    r = APIClient().post(
        "/api/auth/login",
        {"email": user.email, "password": "correct-horse-battery-9"},
        format="json",
    )
    assert r.status_code == 400


def test_admin_cannot_disable_self(adm, admin_user):
    make_user("other-admin@example.com", Role.ADMIN)  # anche con altri admin è vietato
    r = patch(adm, admin_user, is_active=False)
    assert r.status_code == 400 and r.data["code"] == "cannot_disable_self"
    admin_user.refresh_from_db()
    assert admin_user.is_active


def test_cannot_demote_or_disable_last_active_admin(adm, admin_user):
    boss = make_user("boss@example.com", Role.ADMIN)
    boss_client = client_for(boss)
    # due admin: boss può declassare l'altro...
    assert patch(boss_client, admin_user, role="viewer").status_code == 200
    # ...ma ora boss è l'ultimo admin attivo: nessuno (nemmeno lui) può toglierlo
    assert patch(boss_client, boss, role="viewer").data["code"] == "last_admin"
    # un secondo admin disattivato non conta come "altro admin attivo"
    other = make_user("o@example.com", Role.ADMIN)
    patch(boss_client, other, is_active=False)
    assert patch(boss_client, boss, role="viewer").data["code"] == "last_admin"


def test_superuser_counts_as_admin(adm, admin_user):
    su = User.objects.create_superuser("su@example.com", password=PWD)
    assert su.is_admin
    assert patch(client_for(su), admin_user, role="viewer").status_code == 200  # su resta admin


# --- eliminare ------------------------------------------------------------------------
def test_non_admin_cannot_delete(auth_client, user):
    other = make_user("x@example.com")
    assert auth_client.delete(f"/api/users/{other.pk}/").status_code == 403


def test_delete_user_keeps_history_and_cleans_links(adm, admin_user):
    victim = make_user("leaver@example.com", Role.CONTRIBUTOR)
    vc = client_for(victim)
    created = vc.post(
        "/api/inventory/hardware/",
        {"name": "PC", "responsible_users": [str(victim.pk)]},
        format="json",
    )
    assert created.status_code == 201
    aid = created.data["id"]
    assert adm.delete(f"/api/users/{victim.pk}/").status_code == 204
    assert not User.objects.filter(pk=victim.pk).exists()
    asset = adm.get(f"/api/inventory/hardware/{aid}/").data
    assert asset["responsible_users"] == []  # il legame responsabile sparisce, l'asset resta
    rev = Revision.objects.get(entity_id=aid, version=1)
    assert rev.user is None and rev.user_email == "leaver@example.com"  # storico: email conservata
    # l'eliminazione è nel registro, con l'email (l'utente non esiste più)
    assert AuthEvent.objects.filter(
        kind="user_change", email="leaver@example.com", reason="deleted", user=admin_user
    ).exists()


def test_cannot_delete_self(adm, admin_user):
    r = adm.delete(f"/api/users/{admin_user.pk}/")
    assert r.status_code == 400 and r.data["code"] == "cannot_delete_self"
    assert User.objects.filter(pk=admin_user.pk).exists()


def test_delete_two_admins_ok_when_one_remains(adm, admin_user):
    other = make_user("o@example.com", Role.ADMIN)
    assert adm.delete(f"/api/users/{other.pk}/").status_code == 204


# --- audit -------------------------------------------------------------------------------
def test_actions_are_audited(adm, admin_user, user):
    patch(adm, user, is_active=False)
    patch(adm, user, is_active=True)
    patch(adm, user, role="manager")
    adm.delete(f"/api/users/{user.pk}/")
    reasons = list(
        AuthEvent.objects.filter(kind="user_change", user=admin_user, email=user.email)
        .order_by("created_at")
        .values_list("reason", flat=True)
    )
    assert reasons == ["deactivated", "activated", "role:viewer>manager", "deleted"]


def test_create_is_audited(adm, admin_user):
    adm.post(
        "/api/users/", {"email": "n@example.com", "role": "viewer", "password": PWD}, format="json"
    )
    assert AuthEvent.objects.filter(
        kind="user_change", email="n@example.com", reason="created:viewer"
    ).exists()


# --- ricerca ------------------------------------------------------------------------------
def test_search_users(adm):
    make_user("mario.rossi@example.com", first_name="Mario", last_name="Rossi")
    make_user("anna@example.com", first_name="Anna", last_name="Bianchi")
    names = lambda q: [u["email"] for u in adm.get("/api/users/", {"search": q}).data["results"]]  # noqa: E731
    assert names("rossi") == ["mario.rossi@example.com"]
    assert names("ANNA") == ["anna@example.com"]
    assert len(names("")) >= 3
