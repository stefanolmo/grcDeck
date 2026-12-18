import pytest
from rest_framework.test import APIClient

from apps.core.statemachine import Machine, Transition, register_machine
from apps.entities.models import Revision
from tests.conftest import make_user
from tests.testapp.models import EFFECTS

pytestmark = pytest.mark.django_db
W = "/api/testmod/widgets/"


@pytest.fixture
def adm(api, admin_user):
    api.force_authenticate(admin_user)
    return api


def new(adm, **fields):
    r = adm.post(W, {"name": "w", "fields": fields}, format="json")
    assert r.status_code == 201, r.data
    return r.data


def go(adm, wid, to, note=""):
    return adm.post(f"{W}{wid}/transition/", {"to": to, "note": note}, format="json")


def test_initial_state_and_status_not_writable_by_patch(adm):
    w = new(adm)
    assert w["fields"]["status"] == "draft" and w["code"] == "WID-0001"
    r = adm.patch(f"{W}{w['id']}/", {"fields": {"status": "approved"}}, format="json")
    assert r.status_code == 400 and r.data["code"] == "field_readonly"
    assert (
        adm.post(W, {"name": "x", "fields": {"status": "approved"}}, format="json").data["code"]
        == "field_readonly"
    )


def test_transitions_listing_and_execution_with_history_note(adm):
    w = new(adm)
    t = adm.get(f"{W}{w['id']}/transitions/").data
    assert t["state"] == "draft" and {x["to"] for x in t["transitions"]} == {"review", "void"}
    r = go(adm, w["id"], "review", "pronto")
    assert (
        r.status_code == 200 and r.data["fields"]["status"] == "review" and r.data["version"] == 2
    )
    rev = Revision.objects.get(entity_type="widget", entity_id=w["id"], version=2)
    assert rev.action == "transition" and rev.note == "pronto" and rev.changes == ["fields.status"]
    assert adm.get(f"{W}{w['id']}/history/").data[0]["note"] == "pronto"


def test_invalid_transitions_guards_notes_and_effects(adm):
    w = new(adm)
    assert go(adm, w["id"], "approved").data["code"] == "transition_not_allowed"  # non da draft
    assert go(adm, w["id"], "nope").status_code == 409
    assert (
        adm.post(f"{W}{w['id']}/transition/", {}, format="json").data["code"]
        == "invalid_transition"
    )
    assert go(adm, w["id"], "void").data["code"] == "transition_note_required"
    go(adm, w["id"], "review")
    assert go(adm, w["id"], "approved").data["code"] == "guard_score_missing"  # guard
    assert adm.get(f"{W}{w['id']}/").data["fields"]["status"] == "review"  # nessun cambio parziale
    adm.patch(f"{W}{w['id']}/", {"fields": {"score": 3}}, format="json")
    EFFECTS.clear()
    assert go(adm, w["id"], "approved", "ok").status_code == 200
    assert EFFECTS == [(__import__("uuid").UUID(w["id"]), "ok")]
    assert go(adm, w["id"], "draft").data["code"] == "transition_not_allowed"  # stato finale


def test_permission_required_for_transition(adm):
    w = new(adm)
    viewer = APIClient()
    viewer.force_authenticate(make_user("v@example.com"))
    assert viewer.get(f"{W}{w['id']}/transitions/").data["transitions"] == []
    assert go(viewer, w["id"], "review").status_code == 403


def test_machine_definition_is_validated():
    with pytest.raises(ValueError):
        register_machine(Machine("zzz", "a", ("a",), (Transition(("a",), "b"),)))
    with pytest.raises(ValueError):
        register_machine(Machine("zzz", "x", ("a",), ()))


def test_widget_typed_fields_catalogs_dates_and_filters(adm):
    w = new(
        adm,
        factor="privilegi",
        factors=["terze_parti", "privilegi"],
        due="2027-01-31",
        score=2.5,
        flag=True,
    )
    assert (
        w["fields"]["factors"] == ["terze_parti", "privilegi"]
        and w["fields"]["due"] == "2027-01-31"
    )
    new(adm)
    assert adm.get(W, {"f.factors": "terze_parti"}).data["count"] == 1
    assert adm.get(W, {"f.flag": "true"}).data["count"] == 1
    assert adm.get(W, {"f.factor": "privilegi"}).data["count"] == 1
    bad = adm.post(W, {"name": "b", "fields": {"factor": "boh"}}, format="json")
    assert bad.data["code"] == "invalid_field" and bad.data["field"] == "factor"
    assert adm.get("/api/meta").data["entities"]
