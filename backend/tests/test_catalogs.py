import pytest
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.catalogs import queries
from apps.catalogs.models import CatalogItem
from apps.catalogs.registry import all_catalogs
from apps.entities.models import Revision
from tests.conftest import make_user

pytestmark = pytest.mark.django_db
U = "/api/catalogs/"


@pytest.fixture
def adm(api, admin_user):
    api.force_authenticate(admin_user)
    return api


def test_seed_loaded_with_expected_values():
    assert queries.codes("probability_scale") == [
        "RARO",
        "IMPROBABILE",
        "MODERATO",
        "POSSIBILE",
        "PROBABILE",
    ]
    assert [i.data["value"] for i in queries.items("impact_scale")] == [2, 4, 6, 8, 10]
    assert queries.get("acceptance_threshold", "threshold").data["score"] == 24
    assert len(queries.items("policy_areas")) == 16
    g = {i.code: i.data for i in queries.items("homogeneous_groups")}
    assert g["G4"]["rule_factor"] is None and g["G1"]["rule_factor"] == "esposizione_esterna"
    assert queries.get("requirement_status_weights", "non_applicabile").data["weight"] is None
    assert {c.key for c in all_catalogs()} >= {"risk_bands", "document_types", "assessment_types"}


def test_seed_is_idempotent_and_does_not_overwrite_admin_edits():
    n = CatalogItem.objects.count()
    o = queries.get("impact_scale", "BASSO")
    o.labels = {"it": "Minimo"}
    o.save()
    call_command("load_initial_grc_data")
    assert CatalogItem.objects.count() == n
    assert queries.get("impact_scale", "BASSO").labels["it"] == "Minimo"
    call_command("load_initial_grc_data", "--update")
    assert queries.get("impact_scale", "BASSO").labels["it"] == "Basso"


def test_read_for_authenticated_write_only_admin(adm, api):
    assert adm.get(U).status_code == 200
    r = adm.get(f"{U}impact_scale/")
    assert (
        r.status_code == 200
        and len(r.data["items"]) == 5
        and r.data["fields"][0]["name"] == "value"
    )
    assert adm.get(f"{U}nope/").status_code == 404
    other = APIClient()
    other.force_authenticate(make_user("v@example.com"))
    assert other.get(f"{U}impact_scale/").status_code == 200
    r = other.post(f"{U}system_types/", {"code": "X", "labels": {"it": "x"}}, format="json")
    assert r.status_code == 403
    assert APIClient().get(U).status_code in (401, 403)


def test_crud_deactivate_history_and_conflict(adm):
    r = adm.post(f"{U}system_types/", {"code": "OT", "labels": {"it": "OT/SCADA"}}, format="json")
    assert r.status_code == 201
    iid = r.data["id"]
    assert (
        adm.post(
            f"{U}system_types/", {"code": "OT", "labels": {"it": "x"}}, format="json"
        ).status_code
        == 409
    )
    assert (
        adm.post(
            f"{U}system_types/", {"code": "bad code", "labels": {"it": "x"}}, format="json"
        ).data["code"]
        == "catalog_code_invalid"
    )
    assert (
        adm.post(f"{U}system_types/", {"code": "Z", "labels": {}}, format="json").data["code"]
        == "labels_required"
    )
    r = adm.patch(f"{U}system_types/{iid}/", {"is_active": False, "version": 1}, format="json")
    assert r.status_code == 200 and r.data["version"] == 2 and not r.data["is_active"]
    assert (
        adm.patch(f"{U}system_types/{iid}/", {"order": 9, "version": 1}, format="json").data["code"]
        == "edit_conflict"
    )
    assert (
        adm.patch(f"{U}system_types/{iid}/", {"code": "OTHER"}, format="json").data["code"]
        == "catalog_code_immutable"
    )
    assert not queries.get("system_types", "OT").is_active
    assert "OT" not in queries.codes("system_types") and "OT" in queries.codes(
        "system_types", active_only=False
    )
    assert Revision.objects.filter(entity_type="catalog:system_types", entity_id=iid).count() == 2
    assert adm.get(f"{U}system_types/", {"active": "1"}).data["items"][-1]["code"] != "OT"


def test_schema_validation_of_data_fields(adm):
    def post(cat, code, data):
        return adm.post(
            f"{U}{cat}/", {"code": code, "labels": {"it": code}, "data": data}, format="json"
        )

    assert (
        post("document_types", "X", {"approver": "boh", "review_months": 12, "prefix": "X"}).data[
            "code"
        ]
        == "catalog_field_invalid"
    )
    assert (
        post("document_types", "X", {"approver": "organi", "prefix": "X"}).data["code"]
        == "catalog_field_required"
    )
    assert (
        post(
            "document_types", "X", {"approver": "organi", "review_months": "12", "prefix": "X"}
        ).data["code"]
        == "catalog_field_invalid"
    )
    assert (
        post(
            "document_types",
            "X",
            {"approver": "organi", "review_months": 6, "prefix": "X", "zz": 1},
        ).data["code"]
        == "catalog_unknown_field"
    )
    assert (
        post(
            "document_types", "X", {"approver": "organi", "review_months": 6, "prefix": "X"}
        ).status_code
        == 201
    )


def test_cross_catalog_reference_and_group_rules(adm):
    def post(code, data):
        return adm.post(
            f"{U}homogeneous_groups/",
            {"code": code, "labels": {"it": code}, "data": data},
            format="json",
        )

    assert (
        post("G9", {"rule_factor": "inesistente", "rule_priority": 9}).data["code"]
        == "catalog_field_invalid"
    )
    assert (
        post("G9", {"rule_factor": "privilegi", "rule_priority": 1}).data["code"]
        == "catalog_duplicate_value"
    )
    assert (
        post("G9", {"rule_factor": None, "rule_priority": 9}).data["code"]
        == "catalog_single_residual"
    )
    assert post("G9", {"rule_factor": "privilegi", "rule_priority": 9}).status_code == 201


def test_bands_must_not_overlap_and_scale_values_unique(adm):
    def band(code, lo, hi):
        return adm.post(
            f"{U}risk_bands/",
            {"code": code, "labels": {"it": code}, "data": {"min": lo, "max": hi, "tone": "info"}},
            format="json",
        )

    assert band("X", 20, 30).data["code"] == "catalog_band_overlap"
    assert band("X", 30, 20).data["code"] == "catalog_band_range"
    assert band("X", 101, 120).status_code == 201
    r = adm.post(
        f"{U}probability_scale/",
        {"code": "DUP", "labels": {"it": "d"}, "data": {"value": 6}},
        format="json",
    )
    assert r.data["code"] == "catalog_duplicate_value"


def test_single_catalog_cannot_grow_or_be_deactivated(adm):
    assert (
        adm.post(
            f"{U}acceptance_threshold/",
            {"code": "t2", "labels": {"it": "x"}, "data": {"score": 1}},
            format="json",
        ).data["code"]
        == "catalog_single"
    )
    o = queries.get("acceptance_threshold", "threshold")
    assert (
        adm.patch(f"{U}acceptance_threshold/{o.pk}/", {"is_active": False}, format="json").data[
            "code"
        ]
        == "catalog_single"
    )
    r = adm.patch(f"{U}acceptance_threshold/{o.pk}/", {"data": {"score": 30}}, format="json")
    assert (
        r.status_code == 200
        and queries.get("acceptance_threshold", "threshold").data["score"] == 30
    )
