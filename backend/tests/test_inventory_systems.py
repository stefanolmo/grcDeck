import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.catalogs import queries
from apps.entities.models import ConnectionDefinition, Revision
from apps.inventory.calculations import compute_system_criticality as calc
from tests.conftest import make_user
from tests.supply_helpers import QUAL_DETAILS

pytestmark = pytest.mark.django_db
SYS = "/api/inventory/systems/"
PRC = "/api/inventory/processes/"
PEOPLE = "/api/inventory/people/"
ORG = "/api/inventory/organizations/"
ORDER = ["BASSO", "MEDIO_BASSO", "MEDIO", "MEDIO_ALTO", "ALTO"]


@pytest.fixture
def adm(api, admin_user):
    api.force_authenticate(admin_user)
    return api


def system(adm, name="Portale", **fields):
    body = {"name": name, "fields": {"system_type": "SOFTWARE", **fields}}
    r = adm.post(SYS, body, format="json")
    assert r.status_code == 201, r.data
    return r.data


def process(adm, name="Processo", level=None):
    f = {"bia_criticality": level} if level else {}
    return adm.post(PRC, {"name": name, "fields": f}, format="json").data


def link(adm, sid, pids):
    r = adm.patch(f"{SYS}{sid}/", {"connections": {"system-process": pids}}, format="json")
    assert r.status_code == 200, r.data
    return r.data


def get(adm, sid):
    return adm.get(f"{SYS}{sid}/").data


# --- calcolo puro (§4.3) ------------------------------------------------------------------
def test_calc_takes_the_maximum_by_scale_order_not_alphabetically():
    assert calc(["BASSO", "ALTO", "MEDIO"], ORDER, None) == ("ALTO", "computed")
    assert calc(["MEDIO_BASSO", "MEDIO"], ORDER, "ALTO") == (
        "MEDIO",
        "computed",
    )  # il manuale non prevale


def test_calc_ignores_empty_and_unknown_levels_then_falls_back_to_manual():
    assert calc([None, "", "FUORI_SCALA"], ORDER, "MEDIO") == ("MEDIO", "manual")
    assert calc([], ORDER, "MEDIO_ALTO") == ("MEDIO_ALTO", "manual")
    assert calc([None], ORDER, None) == (None, None) and calc([], ORDER, "") == (None, None)
    assert calc(["MEDIO", None], ORDER, None) == ("MEDIO", "computed")


def test_calc_respects_a_custom_scale_order():
    assert calc(["B", "C", "A"], ["C", "A", "B"], None) == ("B", "computed")


# --- scheda Sistemi ----------------------------------------------------------------------
def test_system_card_code_defaults_and_validation(adm):
    s = system(adm)
    assert s["code"] == "SYS-001" and s["fields"]["status"] == "in_esercizio"
    assert s["fields"]["bia_criticality"] is None and s["fields"]["regulatory_qualifications"] == []
    assert (
        adm.post(SYS, {"name": "x"}, format="json").data["field"] == "system_type"
    )  # obbligatorio
    bad = adm.post(SYS, {"name": "x", "fields": {"system_type": "BOH"}}, format="json")
    assert bad.data["code"] == "invalid_field" and bad.data["reason"] == "invalid_option"
    ok = system(
        adm,
        "Cloud",
        regulatory_qualifications=["BENE_ICT"],
        qualification_details=QUAL_DETAILS,
        context_factors=["terze_parti", "privilegi"],
        operation_types=["MODIFICA"],
        status="in_dismissione",
        notes="n",
    )
    assert ok["code"] == "SYS-002" and ok["fields"]["context_factors"] == [
        "terze_parti",
        "privilegi",
    ]
    assert (
        adm.post(
            SYS,
            {"name": "y", "fields": {"system_type": "SOFTWARE", "context_factors": ["boh"]}},
            format="json",
        ).status_code
        == 400
    )
    assert (
        adm.post(
            SYS,
            {"name": "y", "fields": {"system_type": "SOFTWARE", "status": "boh"}},
            format="json",
        ).status_code
        == 400
    )
    assert adm.get(SYS, {"f.regulatory_qualifications": "BENE_ICT"}).data["count"] == 1
    assert adm.get(SYS, {"f.system_type": "SOFTWARE"}).data["count"] == 2


def test_system_is_first_inventory_tab_with_list_and_filter_fields(adm):
    inv = [e for e in adm.get("/api/meta").data["entities"] if e["module"] == "inventory"]
    assert inv[0]["key"] == "system" and inv[0]["path"] == "/inventory/systems"
    assert inv[0]["list_fields"] == [
        "system_type",
        "bia_criticality",
        "regulatory_qualifications",
        "status",
    ]
    assert {c["key"] for c in inv[0]["connections"]} >= {
        "system-process",
        "system-hardware",
        "system-software",
        "system-network",
        "system-data",
        "system-organization",
        "contract-system",
    }


def test_system_links_are_protected_system_definitions(adm):
    names = set(ConnectionDefinition.objects.filter(is_system=True).values_list("name", flat=True))
    assert {
        "system-process",
        "system-hardware",
        "system-software",
        "system-network",
        "system-data",
        "system-organization",
        "contract-system",
    } <= names
    d = ConnectionDefinition.objects.get(name="system-process")
    assert adm.delete(f"/api/connection-definitions/{d.pk}/").status_code == 403


def test_bia_scale_seed_is_provisional_and_nis_catalog_is_empty():
    assert queries.codes("bia_scale") == ORDER
    assert queries.items("nis_categorization") == []


# --- criticità calcolata -------------------------------------------------------------------
def test_computed_criticality_follows_linked_processes(adm):
    s = system(adm)
    p1, p2 = process(adm, "P1", "MEDIO"), process(adm, "P2", "MEDIO_ALTO")
    assert link(adm, s["id"], [p1["id"]])["fields"]["bia_criticality"] == "MEDIO"
    d = link(adm, s["id"], [p1["id"], p2["id"]])
    assert (
        d["fields"]["bia_criticality"] == "MEDIO_ALTO"
        and d["fields"]["bia_criticality_source"] == "computed"
    )
    # il processo cambia criticità → il sistema segue
    adm.patch(f"{PRC}{p2['id']}/", {"fields": {"bia_criticality": "BASSO"}}, format="json")
    assert get(adm, s["id"])["fields"]["bia_criticality"] == "MEDIO"
    # collegamento rimosso dal lato del processo
    adm.patch(f"{PRC}{p1['id']}/", {"connections": {"system-process": []}}, format="json")
    assert get(adm, s["id"])["fields"]["bia_criticality"] == "BASSO"
    # processo cancellato
    adm.delete(f"{PRC}{p2['id']}/")
    assert get(adm, s["id"])["fields"]["bia_criticality"] is None


def test_processes_without_criticality_leave_the_manual_value(adm):
    s = system(adm, bia_criticality_manual="MEDIO_ALTO")
    d = get(adm, s["id"])
    assert (
        d["fields"]["bia_criticality"] == "MEDIO_ALTO"
        and d["fields"]["bia_criticality_source"] == "manual"
    )
    p = process(adm, "senza BIA")
    assert link(adm, s["id"], [p["id"]])["fields"]["bia_criticality_source"] == "manual"
    adm.patch(f"{PRC}{p['id']}/", {"fields": {"bia_criticality": "ALTO"}}, format="json")
    d = get(adm, s["id"])
    assert (
        d["fields"]["bia_criticality"] == "ALTO"
        and d["fields"]["bia_criticality_source"] == "computed"
    )
    assert d["fields"]["bia_criticality_manual"] == "MEDIO_ALTO"  # il manuale non si perde
    adm.patch(f"{PRC}{p['id']}/", {"fields": {"bia_criticality": None}}, format="json")
    assert get(adm, s["id"])["fields"]["bia_criticality"] == "MEDIO_ALTO"  # torna al manuale


def test_editing_the_manual_value_recomputes_and_computed_field_is_readonly(adm):
    s = system(adm)
    assert get(adm, s["id"])["fields"]["bia_criticality"] is None
    adm.patch(f"{PRC}x/", {}, format="json")
    r = adm.patch(
        f"{SYS}{s['id']}/", {"fields": {"bia_criticality_manual": "MEDIO"}}, format="json"
    )
    assert (
        r.data["fields"]["bia_criticality"] == "MEDIO"
        and r.data["fields"]["bia_criticality_source"] == "manual"
    )
    bad = adm.patch(f"{SYS}{s['id']}/", {"fields": {"bia_criticality": "ALTO"}}, format="json")
    assert bad.data["code"] == "field_readonly"


def test_recalculation_is_audited_as_system_and_bumps_version(adm):
    s = system(adm)
    p = process(adm, "P", "ALTO")
    link(adm, s["id"], [p["id"]])
    revs = list(
        Revision.objects.filter(entity_type="system", entity_id=s["id"]).order_by("version")
    )
    assert revs[-1].user is None and revs[-1].user_email == "system:bia"
    assert "fields.bia_criticality" in revs[-1].changes
    assert get(adm, s["id"])["version"] == revs[-1].version
    # nessun cambio reale → nessuna nuova versione
    v = get(adm, s["id"])["version"]
    adm.patch(f"{PRC}{p['id']}/", {"name": "P rinominato"}, format="json")
    assert get(adm, s["id"])["version"] == v


def test_scale_change_recomputes_all_systems(adm):
    s = system(adm)
    a, b = process(adm, "A", "BASSO"), process(adm, "B", "ALTO")
    link(adm, s["id"], [a["id"], b["id"]])
    assert get(adm, s["id"])["fields"]["bia_criticality"] == "ALTO"
    from apps.catalogs.models import CatalogItem

    # l'admin riordina la scala: ALTO diventa il livello più basso
    for i, code in enumerate(["ALTO", "MEDIO_ALTO", "MEDIO", "MEDIO_BASSO", "BASSO"], start=1):
        o = CatalogItem.objects.get(catalog="bia_scale", code=code)
        adm.patch(
            f"/api/catalogs/bia_scale/{o.pk}/", {"order": i, "version": o.version}, format="json"
        )
    assert get(adm, s["id"])["fields"]["bia_criticality"] == "BASSO"


def test_computed_value_survives_deactivating_the_scale_level(adm):
    s = system(adm)
    p = process(adm, "P", "ALTO")
    link(adm, s["id"], [p["id"]])
    from apps.catalogs.models import CatalogItem

    o = CatalogItem.objects.get(catalog="bia_scale", code="ALTO")
    adm.patch(f"/api/catalogs/bia_scale/{o.pk}/", {"is_active": False}, format="json")
    assert (
        get(adm, s["id"])["fields"]["bia_criticality"] == "ALTO"
    )  # nessun errore sul valore calcolato
    assert (
        adm.patch(
            f"{PRC}{p['id']}/", {"fields": {"bia_criticality": "ALTO"}}, format="json"
        ).status_code
        == 200
    )  # invariato
    r = adm.post(PRC, {"name": "nuovo", "fields": {"bia_criticality": "ALTO"}}, format="json")
    assert r.status_code == 400  # ma non si può più scegliere un livello disattivato


def test_process_fields_and_nis_categorization_without_catalog_values(adm):
    p = process(adm, "P", "MEDIO")
    f = p["fields"]
    assert (f["bia_criticality"], f["nis_categorization"], f["status"]) == ("MEDIO", None, "attiva")
    assert f["level"] == 1 and f["is_leaf"] is True and f["rto_reference"] is None
    r = adm.patch(f"{PRC}{p['id']}/", {"fields": {"nis_categorization": "X"}}, format="json")
    assert r.data["code"] == "invalid_field"  # il catalogo è vuoto finché non lo si definisce


# --- Persona ↔ utente ------------------------------------------------------------------------
def test_person_is_matched_to_user_by_email_on_create_case_insensitive(adm):
    u = make_user("mario.rossi@example.com")
    r = adm.post(
        PEOPLE, {"name": "Mario", "fields": {"email": "Mario.Rossi@Example.com"}}, format="json"
    )
    assert r.data["fields"]["user"] == str(u.pk)
    rev = (
        Revision.objects.filter(entity_type="person", entity_id=r.data["id"])
        .order_by("-version")
        .first()
    )
    assert rev.user_email == "system:email-match"


def test_person_matched_when_email_is_added_or_changed_but_not_after_manual_unlink(adm):
    u = make_user("lui@example.com")
    p = adm.post(PEOPLE, {"name": "Lui"}, format="json").data
    assert p["fields"]["user"] is None
    d = adm.patch(
        f"{PEOPLE}{p['id']}/", {"fields": {"email": "lui@example.com"}}, format="json"
    ).data
    assert d["fields"]["user"] == str(u.pk)
    d = adm.patch(f"{PEOPLE}{p['id']}/", {"fields": {"user": None}}, format="json").data
    assert d["fields"]["user"] is None  # scollegamento manuale rispettato
    d = adm.patch(f"{PEOPLE}{p['id']}/", {"name": "Lui B"}, format="json").data
    assert d["fields"]["user"] is None


def test_person_created_before_the_user_is_matched_when_user_is_created(adm):
    p = adm.post(
        PEOPLE, {"name": "Futuro", "fields": {"email": "futuro@example.com"}}, format="json"
    ).data
    assert p["fields"]["user"] is None
    u = make_user("futuro@example.com")
    assert adm.get(f"{PEOPLE}{p['id']}/").data["fields"]["user"] == str(u.pk)
    u.save()  # salvataggi successivi (es. ultimo accesso) non ri-abbinano
    adm.patch(f"{PEOPLE}{p['id']}/", {"fields": {"user": None}}, format="json")
    u.save()
    assert adm.get(f"{PEOPLE}{p['id']}/").data["fields"]["user"] is None


def test_inactive_user_is_not_matched(adm):
    make_user("off@example.com", is_active=False)
    p = adm.post(
        PEOPLE, {"name": "Off", "fields": {"email": "off@example.com"}}, format="json"
    ).data
    assert p["fields"]["user"] is None


# --- ambito dati sui sistemi -------------------------------------------------------------------
def test_unit_scope_on_systems_uses_system_organization(adm):
    org = adm.post(ORG, {"name": "IT", "custom_fields": {"kind": "department"}}, format="json").data
    other = adm.post(
        ORG, {"name": "HR", "custom_fields": {"kind": "department"}}, format="json"
    ).data
    me = make_user("it@example.com", "contributor")
    adm.post(
        PEOPLE,
        {
            "name": "Io",
            "fields": {"user": str(me.pk)},
            "connections": {"person-organization": [org["id"]]},
        },
        format="json",
    )
    a, b = system(adm, "Mio"), system(adm, "Altrui")
    adm.patch(
        f"{SYS}{a['id']}/", {"connections": {"system-organization": [org["id"]]}}, format="json"
    )
    adm.patch(
        f"{SYS}{b['id']}/", {"connections": {"system-organization": [other["id"]]}}, format="json"
    )
    adm.put(
        "/api/roles/contributor/permissions/",
        {"permissions": {"system": ["view"]}, "scopes": {"system": {"view": "unit"}}},
        format="json",
    )
    c = APIClient()
    c.force_authenticate(type(me).objects.get(pk=me.pk))
    assert [x["name"] for x in c.get(SYS).data["results"]] == ["Mio"]
    assert "system" in adm.get("/api/roles/").data["unit_resources"]


# --- import/export ---------------------------------------------------------------------------------
def test_system_import_export_roundtrip_with_links_and_lists(adm):
    p = process(adm, "Processo A", "ALTO")
    text = (
        "nome,campo:system_type,campo:regulatory_qualifications,campo:context_factors,campo:status,link:system-process\n"
        f"Portale XYZ,SOFTWARE,SIGNIFICATIVO;BENE_ICT,terze_parti;privilegi,in_esercizio,{p['code']}\n"
        "Altro,RETE,,,,\n"
    )
    f = SimpleUploadedFile("s.csv", text.encode())
    r = adm.post("/api/importexport/entity:system/preview/", {"file": f}, format="multipart")
    assert r.data["summary"]["created"] == 2, r.data["results"]
    adm.post(f"/api/importexport/jobs/{r.data['id']}/confirm/", {}, format="json")
    d = adm.get(SYS, {"search": "XYZ"}).data["results"][0]
    assert d["fields"]["regulatory_qualifications"] == ["SIGNIFICATIVO", "BENE_ICT"]
    assert d["fields"]["bia_criticality"] == "ALTO"  # calcolata dal processo collegato via import
    exp = adm.get("/api/importexport/entity:system/export/", {"fmt": "xlsx"})
    r2 = adm.post(
        "/api/importexport/entity:system/preview/",
        {"file": SimpleUploadedFile("e.xlsx", exp.content)},
        format="multipart",
    )
    assert r2.data["summary"]["unchanged"] == 2 and r2.data["summary"]["error"] == 0
    assert io.BytesIO(exp.content).read(2) == b"PK"
