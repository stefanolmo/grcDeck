import uuid

import pytest

from apps.catalogs import queries  # noqa: F401
from apps.core.exceptions import ApiError
from apps.entities import hooks, modelfields, services
from apps.entities.modelfields import FieldSpec
from apps.entities.models import Revision
from apps.entities.registry import get_spec
from tests.conftest import make_user

pytestmark = pytest.mark.django_db
PEOPLE = "/api/inventory/people/"


@pytest.fixture
def adm(api, admin_user):
    api.force_authenticate(admin_user)
    return api


def err(f, v):
    with pytest.raises(ApiError) as e:
        modelfields.clean(f, v)
    return e.value.extra["reason"]


def test_clean_scalar_and_choice_types():
    assert modelfields.clean(FieldSpec("a", "text"), "  x ") == "x"
    assert err(FieldSpec("a", "text", max_length=3), "abcd") == "too_long"
    assert err(FieldSpec("a", "text", required=True), "") == "required"
    assert modelfields.clean(FieldSpec("a", "text"), "") is None
    assert err(FieldSpec("a", "number"), True) == "invalid_type"
    assert modelfields.clean(FieldSpec("a", "date"), "2027-03-04") == "2027-03-04"
    assert err(FieldSpec("a", "date"), "xx") == "invalid_date"
    s = FieldSpec("a", "select", choices=("x", "y"))
    assert modelfields.clean(s, "x") == "x" and err(s, "z") == "invalid_option"
    m = FieldSpec("a", "multi_select", choices=("x", "y"))
    assert modelfields.clean(m, ["x", "x", "y"]) == ["x", "y"] and err(m, ["z"]) == "invalid_option"
    assert modelfields.clean(m, None) == []


def test_catalog_types_read_the_catalog_and_ignore_inactive():
    c = FieldSpec("a", "catalog", catalog="context_factors")
    assert modelfields.clean(c, "privilegi") == "privilegi" and err(c, "boh") == "invalid_option"
    from apps.catalogs.models import CatalogItem

    CatalogItem.objects.filter(catalog="context_factors", code="privilegi").update(is_active=False)
    assert err(c, "privilegi") == "invalid_option"
    mc = FieldSpec("a", "multi_catalog", catalog="operation_types")
    assert modelfields.clean(mc, ["MODIFICA", "CONSULTAZIONE"]) == ["MODIFICA", "CONSULTAZIONE"]
    assert err(mc, ["X"]) == "invalid_option"


def test_user_field_roundtrip_filter_and_history(adm, admin_user):
    u = make_user("mario@example.com")
    r = adm.post(
        PEOPLE,
        {"name": "Mario Rossi", "fields": {"email": "mario@example.com", "user": str(u.pk)}},
        format="json",
    )
    assert r.status_code == 201, r.data
    assert r.data["code"] == "PER-001" and r.data["fields"] == {
        "email": "mario@example.com",
        "user": str(u.pk),
    }
    pid = r.data["id"]
    assert adm.get(PEOPLE, {"f.user": str(u.pk)}).data["count"] == 1
    assert adm.get(PEOPLE, {"f.user": str(uuid.uuid4())}).data["count"] == 0
    assert adm.get(PEOPLE, {"search": "per-1"}).data["count"] == 1
    assert adm.get(PEOPLE, {"f.nope": "x"}).data["code"] == "invalid_filter"
    r = adm.patch(f"{PEOPLE}{pid}/", {"fields": {"user": None}}, format="json")
    assert r.data["fields"]["user"] is None and r.data["version"] == 2
    rev = Revision.objects.get(entity_type="person", entity_id=pid, version=2)
    assert rev.changes == ["fields.user"] and rev.snapshot["fields"]["email"] == "mario@example.com"
    assert (
        adm.post(PEOPLE, {"name": "x", "fields": {"user": str(uuid.uuid4())}}, format="json").data[
            "reason"
        ]
        == "unknown_user"
    )
    assert (
        adm.post(PEOPLE, {"name": "x", "fields": {"ghost": 1}}, format="json").data["code"]
        == "unknown_field"
    )


def test_computed_fields_are_not_writable_but_set_computed_works(monkeypatch):
    spec = get_spec("person")
    ro = FieldSpec("email", "text", editable=False)
    monkeypatch.setattr(
        "apps.entities.registry._REGISTRY",
        {
            **__import__("apps.entities.registry", fromlist=["x"])._REGISTRY,
            "person": type(spec)(**{**spec.__dict__, "fields": (ro, spec.fields[1])}),
        },
    )
    s2 = get_spec("person")
    with pytest.raises(ApiError) as e:
        services.create(s2, None, name="p", fields={"email": "a@b.it"})
    assert e.value.code == "field_readonly"
    p = services.create(s2, None, name="p")
    p = services.set_computed(s2, p, {"email": "calc@x.it"}, note="test")
    assert p.email == "calc@x.it" and p.version == 2
    assert (
        services.set_computed(s2, p, {"email": "calc@x.it"}).version == 2
    )  # invariato: niente nuova versione
    rev = Revision.objects.get(entity_type="person", entity_id=p.pk, version=2)
    assert rev.user is None and rev.user_email == "system:test"


def test_hooks_fire_on_write_and_on_connection(adm):
    events = []

    @hooks.on_write("person")
    def w(spec, obj, user, event):
        events.append(("w", event, obj.name))

    @hooks.on_connection("person-organization")
    def c(name, from_ids, to_ids):
        events.append(("c", len(from_ids), len(to_ids)))

    org = adm.post(
        "/api/inventory/organizations/",
        {"name": "O", "custom_fields": {"kind": "department"}},
        format="json",
    )
    pid = adm.post(
        PEOPLE,
        {"name": "P", "connections": {"person-organization": [org.data["id"]]}},
        format="json",
    ).data["id"]
    adm.patch(f"{PEOPLE}{pid}/", {"name": "P2"}, format="json")
    adm.delete(f"{PEOPLE}{pid}/")
    assert (
        ("w", "create", "P") in events
        and ("w", "update", "P2") in events
        and ("w", "delete", "P2") in events
    )
    assert events.count(("c", 1, 1)) >= 2  # collegamento creato e poi rimosso alla cancellazione
    hooks._WRITE["person"].remove(w)
    hooks._CONN["person-organization"].remove(c)
