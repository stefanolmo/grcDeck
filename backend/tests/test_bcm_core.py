"""4.2a — Attività e servizi, criticità dei sistemi dalla BIA, qualificazioni, rilevanza e livelli di mitigazione (§12)."""

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from apps.bcm import calculations as calc
from apps.bcm import derived, services
from apps.catalogs import services as catalog_services
from apps.catalogs.models import CatalogItem
from apps.catalogs.registry import get_catalog
from apps.entities import services as entity_services
from apps.entities.connections import REV
from apps.entities.registry import get_spec
from tests.conftest import make_user
from tests.supply_helpers import QUAL_DETAILS, client

pytestmark = pytest.mark.django_db
SYS = "/api/inventory/systems/"
ACT = "/api/inventory/activities/"
PRC = "/api/inventory/processes/"  # alias storico
ORG = "/api/inventory/organizations/"
ORDER = ["BASSO", "MEDIO_BASSO", "MEDIO", "MEDIO_ALTO", "ALTO"]
BANDS = [
    {"code": "F1", "from": 0, "to": 45},
    {"code": "F2", "from": 46, "to": 90},
    {"code": "F3", "from": 91, "to": 150},
    {"code": "F4", "from": 151, "to": 1440},
    {"code": "F5", "from": 1441, "to": None},
]
T1 = {"F1": "ALTO", "F2": "MEDIO_ALTO", "F3": "MEDIO", "F4": "MEDIO_BASSO", "F5": "BASSO"}


@pytest.fixture
def adm(admin_user):
    return client(admin_user)


# --- calcoli puri ----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "minutes,band",
    [
        (0, "F1"),
        (45, "F1"),
        (46, "F2"),
        (90, "F2"),
        (91, "F3"),
        (150, "F3"),
        (151, "F4"),
        (1440, "F4"),
        (1441, "F5"),
        (10**6, "F5"),
    ],
)
def test_band_boundaries_are_inclusive_on_the_upper_limit(minutes, band):
    assert calc.band_for(minutes, BANDS) == band


def test_table1_and_none():
    assert calc.criticality_from_rto(30, BANDS, T1) == "ALTO"
    assert calc.criticality_from_rto(240, BANDS, T1) == "MEDIO_BASSO"
    assert calc.criticality_from_rto(5000, BANDS, T1) == "BASSO"
    assert calc.criticality_from_rto(None, BANDS, T1) is None


def act(code, rto, regs=False):
    return {"id": code, "code": code, "name": code, "rto_reference": rto, "has_regulations": regs}


@pytest.mark.parametrize(
    "acts,final",
    [
        ([act("A", 240)], "MEDIO_BASSO"),  # base
        ([act("A", 240), act("B", 5000)], "MEDIO"),  # +1 più attività; l'RTO minimo è 240
        ([act("A", 240, True)], "MEDIO"),  # +1 normative
        ([act("A", 240, True), act("B", 5000)], "MEDIO_ALTO"),  # +1 +1
        ([act("A", 60), act("B", 60, True)], "ALTO"),  # MEDIO_ALTO +2 → massimo ALTO
        ([act("A", 30), act("B", 30, True)], "ALTO"),  # già ALTO: non supera
        ([act("A", 5000)], "BASSO"),
    ],
)
def test_system_criticality_combinations(acts, final):
    d = calc.system_criticality(acts, BANDS, T1, ORDER)
    assert d["final"] == final
    assert d["rto_min"] == min(a["rto_reference"] for a in acts)


def test_system_criticality_details_and_missing_rto():
    d = calc.system_criticality([act("A", 240), act("B", 90)], BANDS, T1, ORDER)
    assert d["determined_by"]["code"] == "B" and d["base"] == "MEDIO_ALTO"
    assert d["plus_activities"] and not d["plus_regulations"] and d["served"] == 2
    assert calc.system_criticality([act("A", None)], BANDS, T1, ORDER) is None
    assert calc.system_criticality([], BANDS, T1, ORDER) is None
    # le attività senza RTO contano per «più di una» ma non per l'RTO minimo
    d = calc.system_criticality([act("A", 240), act("B", None)], BANDS, T1, ORDER)
    assert d["rto_min"] == 240 and d["final"] == "MEDIO"


def test_relevance_levels_and_requirement_applicability():
    rank = {"MINIMO": 0, "BASSO": 1, "MEDIO": 2, "ALTO": 3}
    e = [
        {"activity": "A", "macro_area": "M1", "category": "BASSO"},
        {"activity": "B", "macro_area": "M2", "category": "MEDIO"},
        {"activity": "C", "macro_area": "M3", "category": None},
        {"activity": "D", "macro_area": "M4", "category": "BOH"},
    ]
    r = calc.max_relevance(e, rank)
    assert r["category"] == "MEDIO" and [x["activity"] for x in r["determined_by"]] == ["B"]
    assert calc.max_relevance([], rank) is None
    order = ["L1", "L2", "L3", "L4"]
    assert calc.cumulative_levels("L3", order) == ["L1", "L2", "L3"]
    assert calc.cumulative_levels(None, order) == []
    assert calc.max_level("L1", "L3", order) == "L3"
    assert calc.requirement_applies("L2", "L3", order) and not calc.requirement_applies(
        "L4", "L3", order
    )
    assert calc.requirement_applies(None, None, order) and not calc.requirement_applies(
        "L1", None, order
    )


# --- attività e servizi: gerarchia, alias, articolazione ---------------------------------------------------------------
def mk_act(adm, name, parent=None, **fields):
    body = {"name": name, "fields": fields}
    if parent:
        body["connections"] = {f"process-children{REV}": [parent]}
    r = adm.post(ACT, body, format="json")
    assert r.status_code == 201, r.data
    return r.data


def fields(adm, pid):
    f = dict(adm.get(f"{ACT}{pid}/").data["fields"])
    if isinstance(f.get("parent"), dict):  # i riferimenti sono {id, name}
        f["parent"] = f["parent"]["id"]
    return f


def test_alias_serves_the_same_api_and_meta_lists_it(adm):
    a = mk_act(adm, "Pagamenti")
    assert a["code"].startswith("PRC-") and adm.get(f"{PRC}{a['id']}/").data["id"] == a["id"]
    meta = {e["key"]: e for e in adm.get("/api/meta").data["entities"]}
    assert meta["process"]["aliases"] == ["processes"] and meta["process"]["path"].endswith(
        "/activities"
    )


def test_hierarchy_levels_leaf_and_parent_are_computed(adm):
    a = mk_act(adm, "I")
    b = mk_act(adm, "II", a["id"])
    c = mk_act(adm, "III", b["id"])
    fa, fb, fc = (fields(adm, x["id"]) for x in (a, b, c))
    assert (fa["level"], fa["is_leaf"], fa["parent"]) == (1, False, None)
    assert (fb["level"], fb["is_leaf"], fb["parent"]) == (2, False, a["id"])
    assert (fc["level"], fc["is_leaf"], fc["parent"]) == (3, True, b["id"])
    # sciogliere il collegamento riporta il nodo a foglia radice
    adm.patch(f"{ACT}{c['id']}/", {"connections": {f"process-children{REV}": []}}, format="json")
    assert (fields(adm, c["id"])["level"], fields(adm, b["id"])["is_leaf"]) == (1, True)


def test_depth_and_single_parent_are_enforced_on_changes(adm):
    a = mk_act(adm, "I")
    b = mk_act(adm, "II", a["id"])
    c = mk_act(adm, "III", b["id"])
    d = adm.post(
        ACT, {"name": "IV", "connections": {f"process-children{REV}": [c["id"]]}}, format="json"
    )
    assert d.status_code == 400 and d.data["code"] == "activity_max_depth"
    other = mk_act(adm, "Altro")
    r = adm.patch(
        f"{ACT}{c['id']}/",
        {"connections": {f"process-children{REV}": [b["id"], other["id"]]}},
        format="json",
    )
    assert r.status_code == 400 and r.data["code"] == "activity_single_parent"
    assert fields(adm, c["id"])["parent"] == b["id"]  # la scrittura rifiutata non ha cambiato nulla
    # spostare un sottoalbero sotto un nodo di livello 2 supera la profondità
    r = adm.patch(
        f"{ACT}{b['id']}/",
        {"connections": {f"process-children{REV}": [other["id"]], "process-children": [c["id"]]}},
        format="json",
    )
    assert r.status_code == 200 and fields(adm, c["id"])["level"] == 3


def test_owner_unit_feeds_the_unit_connection_and_default_owner(adm):
    org = adm.post(
        ORG,
        {
            "name": "Direzione IT",
            "custom_fields": {"kind": "department"},
            "responsible_users": [str(make_user("resp@example.com", "manager").pk)],
        },
        format="json",
    ).data
    a = mk_act(adm, "Backup", owner_unit=org["id"])
    d = adm.get(f"{ACT}{a['id']}/").data
    assert org["id"] in d["connections"]["process-organization"]
    assert d["fields"]["owner"] is not None  # primo responsabile dell'articolazione
    org2 = adm.post(
        ORG,
        {"name": "Direzione Operations", "custom_fields": {"kind": "department"}},
        format="json",
    ).data
    adm.patch(f"{ACT}{a['id']}/", {"fields": {"owner_unit": org2["id"]}}, format="json")
    d = adm.get(f"{ACT}{a['id']}/").data
    assert d["connections"]["process-organization"] == [org2["id"]]


def test_owner_unit_cannot_be_a_supplier(adm):
    sup = adm.post(
        ORG, {"name": "Fornitore", "custom_fields": {"kind": "supplier"}}, format="json"
    ).data
    r = adm.post(ACT, {"name": "X", "fields": {"owner_unit": sup["id"]}}, format="json")
    assert r.status_code == 400 and r.data["code"] == "owner_unit_not_internal"


def test_bia_values_are_read_only_through_the_api(adm):
    a = mk_act(adm, "X")
    r = adm.patch(f"{ACT}{a['id']}/", {"fields": {"rto_single": 60}}, format="json")
    assert r.status_code == 400 and r.data["code"] == "field_readonly"


# --- aggregati dei nodi non foglia ---------------------------------------------------------------------------------------
def set_bia(pid, **values):
    spec = get_spec("process")
    p = spec.model.objects.get(pk=pid)
    entity_services.set_computed(spec, p, values, note="test")
    derived.recompute_nodes()


def test_non_leaf_aggregates_and_own_criticality(adm):
    catalog_services.create_item(
        get_catalog("specific_regulations"), None, code="REG1", labels={"it": "Norma"}
    )
    root = mk_act(adm, "Radice")
    f1 = mk_act(adm, "F1", root["id"])
    f2 = mk_act(adm, "F2", root["id"])
    set_bia(
        f1["id"],
        rto_reference=240,
        rpo=60,
        impact_table={"F1": "MEDIO_BASSO", "F4": "ALTO"},
        nis_macro_areas=[{"macro_area": "M1", "category": "BASSO"}],
        specific_regulations=["REG1"],
    )
    set_bia(
        f2["id"],
        rto_reference=60,
        rpo=15,
        impact_table={"F1": "ALTO", "F4": "ALTO"},
        nis_macro_areas=[
            {"macro_area": "M1", "category": "BASSO"},
            {"macro_area": "M2", "category": "ALTO"},
        ],
    )
    r = fields(adm, root["id"])
    assert r["rto_reference"] == 60 and r["rpo"] == 15  # minimo dei figli
    assert r["impact_table"] == {"F1": "ALTO", "F4": "ALTO"}  # massimo per fascia
    assert len(r["nis_macro_areas"]) == 2  # unione senza duplicati
    assert r["own_criticality"] == "MEDIO_ALTO"  # Tabella 1 su 60 min
    assert fields(adm, f1["id"])["own_criticality"] == "MEDIO_BASSO"  # foglia: sulla propria RTO


# --- sistemi: criticità ufficiale, anteprima, provvisoria --------------------------------------------------------------
def mk_system(adm, name="Portale", **f):
    r = adm.post(SYS, {"name": name, "fields": {"system_type": "SOFTWARE", **f}}, format="json")
    assert r.status_code == 201, r.data
    return r.data


def link_system(adm, sid, pids):
    r = adm.patch(f"{SYS}{sid}/", {"connections": {"system-process": pids}}, format="json")
    assert r.status_code == 200, r.data


def test_provisional_rule_until_an_official_campaign_then_bia_rule(adm):
    a = mk_act(adm, "A", bia_criticality="ALTO")
    s = mk_system(adm, bia_criticality_manual="BASSO")
    link_system(adm, s["id"], [a["id"]])
    f = adm.get(f"{SYS}{s['id']}/").data["fields"]
    assert (f["bia_criticality"], f["bia_criticality_source"]) == (
        "ALTO",
        "computed",
    )  # provvisoria
    # la campagna chiusa scrive i valori BIA sulle attività: da lì vale la regola dell'RTO
    set_bia(a["id"], rto_reference=120, rpo=30, bia_source={"campaign": "x", "code": "BIA-2027"})
    sys_obj = get_spec("system").model.objects.get(pk=s["id"])
    assert services.system_preview(sys_obj)["final"] == "MEDIO"
    assert services.apply_official([sys_obj.pk], {"code": "BIA-2027"}) == 1
    f = adm.get(f"{SYS}{s['id']}/").data["fields"]
    assert (f["bia_criticality"], f["bia_criticality_source"]) == ("MEDIO", "bia")
    assert f["bia_detail"]["base"] == "MEDIO" and f["bia_detail"]["campaign"] == {
        "code": "BIA-2027"
    }
    # cambiare i collegamenti non tocca il valore ufficiale (solo l'anteprima cambia)
    b = mk_act(adm, "B")
    set_bia(b["id"], rto_reference=30, rpo=5)
    link_system(adm, s["id"], [a["id"], b["id"]])
    assert adm.get(f"{SYS}{s['id']}/").data["fields"]["bia_criticality"] == "MEDIO"
    pv = adm.get(f"/api/bcm/systems/{s['id']}/bia/").data
    assert (
        pv["official"]["criticality"] == "MEDIO"
        and pv["preview"]["final"] == "ALTO"
        and len(pv["served"]) == 2
    )
    # senza attività con RTO il valore resta manuale
    s2 = mk_system(adm, "Senza", bia_criticality_manual="MEDIO_ALTO")
    services.apply_official([s2["id"]])
    f2 = adm.get(f"{SYS}{s2['id']}/").data["fields"]
    assert (f2["bia_criticality"], f2["bia_criticality_source"]) == ("MEDIO_ALTO", "manual")


def test_system_bia_endpoint_respects_permissions(adm):
    s = mk_system(adm)
    assert (
        client(make_user("v@example.com", "viewer"))
        .get(f"/api/bcm/systems/{s['id']}/bia/")
        .status_code
        == 200
    )
    assert (
        client(make_user("x@example.com", "boh"))
        .get(f"/api/bcm/systems/{s['id']}/bia/")
        .status_code
        == 403
    )


# --- rilevanza e livelli di mitigazione ----------------------------------------------------------------------------------
def mk_macro(code, category):
    spec = get_catalog("nis_macro_areas")
    return catalog_services.create_item(
        spec, None, code=code, labels={"it": code}, data={"relevance_category": category}
    )


def test_relevance_category_mitigation_levels_and_raise_only(adm):
    mk_macro("ENERGIA", "BASSO")
    mk_macro("ACQUA", "ALTO")
    a = mk_act(adm, "A")
    b = mk_act(adm, "B")
    set_bia(
        a["id"], nis_macro_areas=[{"macro_area": "ENERGIA", "category": None}]
    )  # categoria di default dalla macro-area
    set_bia(
        b["id"], nis_macro_areas=[{"macro_area": "ACQUA", "category": "MEDIO"}]
    )  # modificata sull'associazione
    s = mk_system(adm)
    link_system(adm, s["id"], [a["id"]])
    f = adm.get(f"{SYS}{s['id']}/").data["fields"]
    assert (f["relevance_category"], f["mitigation_level_min"], f["mitigation_level_applied"]) == (
        "BASSO",
        "L2",
        "L2",
    )
    link_system(adm, s["id"], [a["id"], b["id"]])
    f = adm.get(f"{SYS}{s['id']}/").data["fields"]
    assert (f["relevance_category"], f["mitigation_level_min"]) == (
        "MEDIO",
        "L3",
    )  # la più elevata, anche su macro-aree diverse
    assert f["relevance_detail"]["determined_by"][0]["macro_area"] == "ACQUA"
    # solo in aumento, con motivazione
    r = adm.patch(f"{SYS}{s['id']}/", {"fields": {"mitigation_level_applied": "L2"}}, format="json")
    assert r.status_code == 400 and r.data["code"] == "mitigation_level_below_minimum"
    r = adm.patch(f"{SYS}{s['id']}/", {"fields": {"mitigation_level_applied": "L4"}}, format="json")
    assert r.data["code"] == "mitigation_rationale_required"
    r = adm.patch(
        f"{SYS}{s['id']}/",
        {
            "fields": {
                "mitigation_level_applied": "L4",
                "mitigation_rationale": "esito della valutazione",
            }
        },
        format="json",
    )
    assert r.status_code == 200
    bia = adm.get(f"/api/bcm/systems/{s['id']}/bia/").data
    assert (
        bia["mitigation"]["levels"] == ["L1", "L2", "L3", "L4"] and bia["mitigation"]["min"] == "L3"
    )
    # se il minimo sale sopra l'applicato, l'applicato lo segue
    set_bia(a["id"], nis_macro_areas=[{"macro_area": "ENERGIA", "category": "ALTO"}])
    assert adm.get(f"{SYS}{s['id']}/").data["fields"]["mitigation_level_applied"] == "L4"


def test_catalog_change_recomputes_systems(adm):
    mk_macro("ENERGIA", "BASSO")
    a = mk_act(adm, "A")
    set_bia(a["id"], nis_macro_areas=[{"macro_area": "ENERGIA", "category": None}])
    s = mk_system(adm)
    link_system(adm, s["id"], [a["id"]])
    item = CatalogItem.objects.get(catalog="nis_macro_areas", code="ENERGIA")
    catalog_services.update_item(
        get_catalog("nis_macro_areas"), item, None, data={"relevance_category": "ALTO"}
    )
    f = adm.get(f"{SYS}{s['id']}/").data["fields"]
    assert (f["relevance_category"], f["mitigation_level_min"]) == ("ALTO", "L4")


# --- qualificazioni regolamentari -------------------------------------------------------------------------------------------
def test_qualification_criteria_rule_rationale_and_legacy(adm):
    q = {"system_type": "SOFTWARE", "regulatory_qualifications": ["BENE_ICT"]}
    r = adm.post(SYS, {"name": "S", "fields": q}, format="json")
    assert (
        r.status_code == 400
        and r.data["code"] == "qualification_criteria_unmet"
        and r.data["qualification"] == "BENE_ICT"
    )
    partial = {"BENE_ICT": {"criteria": ["BENE_ICT_A"], "rationale": "x"}}
    assert (
        adm.post(
            SYS, {"name": "S", "fields": {**q, "qualification_details": partial}}, format="json"
        ).data["code"]
        == "qualification_criteria_unmet"
    )
    no_rat = {"BENE_ICT": {"criteria": ["BENE_ICT_A", "BENE_ICT_B"], "rationale": " "}}
    assert (
        adm.post(
            SYS, {"name": "S", "fields": {**q, "qualification_details": no_rat}}, format="json"
        ).data["code"]
        == "qualification_rationale_required"
    )
    ok = adm.post(
        SYS,
        {
            "name": "S",
            "fields": {
                **q,
                "qualification_details": {
                    "BENE_ICT": {
                        **QUAL_DETAILS["BENE_ICT"],
                        "ict_asset_model_ref": "MBI-12",
                        "ict_asset_model_date": "2027-01-15",
                    }
                },
            },
        },
        format="json",
    )
    assert (
        ok.status_code == 201
        and ok.data["fields"]["qualification_details"]["BENE_ICT"]["ict_asset_model_ref"]
        == "MBI-12"
    )
    bad_date = {"BENE_ICT": {**QUAL_DETAILS["BENE_ICT"], "ict_asset_model_date": "boh"}}
    assert (
        adm.patch(
            f"{SYS}{ok.data['id']}/", {"fields": {"qualification_details": bad_date}}, format="json"
        ).status_code
        == 400
    )
    # la regola «almeno uno» è configurabile
    item = CatalogItem.objects.get(catalog="regulatory_qualifications", code="BENE_ICT")
    catalog_services.update_item(
        get_catalog("regulatory_qualifications"),
        item,
        None,
        data={"framework": "PSNC", "rule": "any", "asset_model": True},
    )
    assert (
        adm.post(
            SYS, {"name": "S2", "fields": {**q, "qualification_details": partial}}, format="json"
        ).status_code
        == 201
    )
    # dati storici senza dettagli: non bloccano altre modifiche, ma il «come è calcolata» li segnala
    spec = get_spec("system")
    legacy = spec.model.objects.create(
        incremental_id=99,
        name="Legacy",
        system_type="SOFTWARE",
        regulatory_qualifications=["SIGNIFICATIVO"],
    )
    assert (
        adm.patch(f"{SYS}{legacy.pk}/", {"fields": {"notes": "ok"}}, format="json").status_code
        == 200
    )
    assert adm.get(f"/api/bcm/systems/{legacy.pk}/bia/").data["qualifications"]["undeclared"] == [
        "SIGNIFICATIVO"
    ]


# --- requisiti con livello e matrice ------------------------------------------------------------------------------------------
def test_requirement_levels_matrix_and_applicable_list(adm):
    from apps.compliance.models import Framework, Requirement

    fw = Framework.objects.create(incremental_id=1, name="NIS-R", active=True)
    reqs = {}
    for i, lv in enumerate(["L1", "L2", "L3", "L4", ""], start=1):
        reqs[lv or "none"] = Requirement.objects.create(
            incremental_id=i, name=f"R{i}", framework=fw, mitigation_level=lv, scope="organization"
        )
    mk_macro("ENERGIA", "MEDIO")
    a = mk_act(adm, "A")
    set_bia(a["id"], nis_macro_areas=[{"macro_area": "ENERGIA", "category": None}])
    s = mk_system(adm)
    link_system(adm, s["id"], [a["id"]])
    m = adm.get("/api/compliance/mitigation/").data
    assert m["levels"] == ["L1", "L2", "L3", "L4"] and m["requirements_with_level"] == 4
    row = next(x for x in m["systems"] if x["id"] == s["id"])
    assert row["applied"] == "L3"
    assert [row["counts"][lv]["applicable"] for lv in m["levels"]] == [1, 1, 1, 0]
    assert all(
        row["counts"][lv]["not_implemented"] == row["counts"][lv]["applicable"]
        for lv in m["levels"]
    )  # nessuno stato = non attuato
    lst = adm.get(f"/api/compliance/mitigation/{s['id']}/").data
    assert [x["level"] for x in lst["results"]] == ["L1", "L2", "L3"] and lst["applied"] == "L3"


# --- cataloghi, report di gerarchia, migrazione dei dati ------------------------------------------------------------------
def test_seed_catalogs_for_bia():
    codes = lambda c: [i.code for i in CatalogItem.objects.filter(catalog=c).order_by("order")]  # noqa: E731
    assert codes("unavailability_bands") == ["F1", "F2", "F3", "F4", "F5"]
    assert (
        CatalogItem.objects.get(catalog="rto_criticality", code="F2").data["criticality"]
        == "MEDIO_ALTO"
    )
    assert codes("relevance_categories") == ["MINIMO", "BASSO", "MEDIO", "ALTO"]
    assert (
        CatalogItem.objects.get(catalog="relevance_categories", code="ALTO").data[
            "mitigation_level"
        ]
        == "L4"
    )
    assert codes("mitigation_levels") == ["L1", "L2", "L3", "L4"]
    assert (
        len(codes("nis_macro_areas")) == 8
        and "PRODUZIONE_ENERGIA" in codes("nis_macro_areas")
        and codes("specific_regulations") == ["NIS2", "PSNC"]
    )  # da importare (§20.1)
    assert len(codes("regulatory_qualification_criteria")) == 4 and "rimedio_test" in codes(
        "action_types"
    )
    assert (
        CatalogItem.objects.get(catalog="regulatory_qualifications", code="BENE_ICT").data["rule"]
        == "all"
    )
    assert (
        "irrilevante"
        in CatalogItem.objects.get(catalog="bia_scale", code="BASSO").description.lower()
    )


def test_bands_validation_rejects_overlaps(adm):
    r = adm.post(
        "/api/catalogs/unavailability_bands/",
        {"code": "X", "labels": {"it": "x"}, "data": {"from": 40, "to": 50}},
        format="json",
    )
    assert r.status_code == 400 and r.data["code"] == "catalog_band_overlap"


def test_hierarchy_report_lists_anomalies(adm):
    a = mk_act(adm, "Foglia senza area")
    rep = adm.get("/api/bcm/activities/hierarchy-report/").data["results"]
    assert {"id": a["id"], "issue": "leaf_without_unit"}.items() <= next(
        x for x in rep if x["id"] == a["id"]
    ).items()


@pytest.mark.django_db(transaction=True)
def test_data_migration_keeps_existing_processes_and_links():
    ex = MigrationExecutor(connection)
    old = [("inventory", "0005_contract_next_review_date_contract_offboarding_notes_and_more")]
    ex.migrate(old)
    apps = ex.loader.project_state(old).apps
    Process = apps.get_model("inventory", "Process")
    Org = apps.get_model("inventory", "Organization")
    Def = apps.get_model("entities", "ConnectionDefinition")
    Conn = apps.get_model("entities", "Connection")
    root = Process.objects.create(incremental_id=1, name="Radice", bia_criticality="ALTO")
    mid = Process.objects.create(incremental_id=2, name="Mezzo")
    leaf = Process.objects.create(incremental_id=3, name="Foglia", nis_categorization="")
    org = Org.objects.create(incremental_id=1, name="IT")
    d_ch = Def.objects.get(name="process-children")
    d_org = Def.objects.get(name="process-organization")
    for parent, child in ((root, mid), (mid, leaf)):
        Conn.objects.create(
            definition=d_ch,
            from_type="process",
            from_id=parent.pk,
            to_type="process",
            to_id=child.pk,
        )
    Conn.objects.create(
        definition=d_org, from_type="process", from_id=leaf.pk, to_type="organization", to_id=org.pk
    )
    ex = MigrationExecutor(connection)
    ex.loader.build_graph()
    ex.migrate(ex.loader.graph.leaf_nodes())
    new = ex.loader.project_state(ex.loader.graph.leaf_nodes()).apps.get_model(
        "inventory", "Process"
    )
    r, m, f = (new.objects.get(pk=p.pk) for p in (root, mid, leaf))
    assert (r.status, r.level, r.is_leaf, r.parent_id, r.bia_criticality) == (
        "attiva",
        1,
        False,
        None,
        "ALTO",
    )
    assert (m.level, m.is_leaf, m.parent_id) == (2, False, root.pk)
    assert (f.level, f.is_leaf, f.parent_id, f.owner_unit_id) == (3, True, mid.pk, org.pk)
    assert (
        Conn.objects.filter(definition=d_ch).count() == 2
        and Conn.objects.filter(definition=d_org).count() == 1
    )
