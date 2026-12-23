import csv
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.compliance import calculations as calc
from apps.compliance import seed
from apps.compliance.models import Requirement, RiskRequirementLink
from apps.entities.models import Revision
from apps.entities.registry import get_spec
from apps.notifications.models import Notification
from apps.risk.models import RiskScenario
from tests.conftest import make_user
from tests.supply_helpers import QUAL_DETAILS

pytestmark = pytest.mark.django_db
FW = "/api/compliance/frameworks/"
RQ = "/api/compliance/requirements/"
ST = "/api/compliance/requirement-statuses/"
SC = "/api/risk/scenarios/"
W = {"attuato": 1, "parzialmente_attuato": 0.5, "non_attuato": 0, "non_applicabile": None}


@pytest.fixture
def seeded(db):
    """Carica il seed di Controlli/Rischi nella transazione del test (si annulla a fine test)."""
    return seed.load_all()


@pytest.fixture
def adm(api, admin_user):
    api.force_authenticate(admin_user)
    return api


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def fw(adm, name="NIS", **fields):
    r = adm.post(FW, {"name": name, "fields": fields}, format="json")
    assert r.status_code == 201, r.data
    return r.data


def req(adm, fw_id, code, **fields):
    r = adm.post(
        RQ,
        {"name": code, "description": "testo", "fields": {"framework": fw_id, **fields}},
        format="json",
    )
    assert r.status_code == 201, r.data
    return r.data


def status(adm, req_id, state, **fields):
    r = adm.post(ST, {"fields": {"requirement": req_id, "state": state, **fields}}, format="json")
    assert r.status_code == 201, r.data
    return r.data


# --- calcoli puri -----------------------------------------------------------------------------------
def test_parse_code_nis_and_psnc_formats_and_rejections():
    assert calc.parse_code("PR.AA-03.3") == {
        "function": "PR",
        "category": "PR.AA",
        "measure": "PR.AA-03",
        "point": "3",
    }
    assert calc.parse_code("PR.AC-1.1") == {
        "function": "PR",
        "category": "PR.AC",
        "measure": "PR.AC-1",
        "point": "1",
    }
    assert calc.parse_code(" GV.PO-01.12 ")["point"] == "12"
    for bad in (
        "",
        "PR.AA-03",
        "pr.aa-03.3",
        "PR.AAA-03.3",
        "PR-03.3",
        "PR.AA-x.3",
        "PR.AA-03.3.1",
    ):
        assert calc.parse_code(bad) is None


def test_classify_from_link_types():
    assert (
        calc.classify(["direct"]) == "direct" and calc.classify(["support", "support"]) == "support"
    )
    assert calc.classify(["direct", "support"]) == "direct_support" and calc.classify([]) is None


def test_weighted_summary_excludes_na_and_not_assessed_from_percentage():
    s = calc.weighted_summary(
        ["attuato", "parzialmente_attuato", "non_attuato", "non_applicabile", None, None], W
    )
    assert s["total"] == 6 and s["assessed"] == 3 and s["excluded"] == 1 and s["not_assessed"] == 2
    assert s["percentage"] == 50.0 and s["counts"]["attuato"] == 1
    assert (
        calc.weighted_summary([None, "non_applicabile"], W)["percentage"] is None
    )  # niente da valutare
    assert calc.weighted_summary([], W)["percentage"] is None
    assert calc.weighted_summary(["attuato"] * 3, W)["percentage"] == 100.0


def test_build_tree_aggregates_every_level():
    rows = [
        {
            "id": "1",
            "name": "PR.AA-01.1",
            "function": "PR",
            "category": "PR.AA",
            "measure": "PR.AA-01",
            "point": "1",
            "state": "attuato",
        },
        {
            "id": "2",
            "name": "PR.AA-01.2",
            "function": "PR",
            "category": "PR.AA",
            "measure": "PR.AA-01",
            "point": "2",
            "state": "non_attuato",
        },
        {
            "id": "3",
            "name": "PR.AA-02.1",
            "function": "PR",
            "category": "PR.AA",
            "measure": "PR.AA-02",
            "point": "1",
            "state": None,
        },
        {
            "id": "4",
            "name": "ID.AM-01.1",
            "function": "ID",
            "category": "ID.AM",
            "measure": "ID.AM-01",
            "point": "1",
            "state": "attuato",
        },
    ]
    tree = calc.build_tree(rows, W)
    assert [n["code"] for n in tree] == ["ID", "PR"]
    pr = tree[1]
    assert pr["percentage"] == 50.0 and pr["total"] == 3 and pr["not_assessed"] == 1
    m1 = pr["children"][0]["children"][0]
    assert (
        m1["code"] == "PR.AA-01"
        and m1["percentage"] == 50.0
        and [p["point"] for p in m1["children"]] == ["1", "2"]
    )
    assert tree[0]["percentage"] == 100.0


# --- seed (§21: 45 scenari, 323 requisiti, 672 collegamenti) ------------------------------------------------
def test_seed_counts_and_integrity(seeded):
    assert Requirement.objects.count() == 323 and RiskScenario.objects.count() == 45
    assert RiskRequirementLink.objects.count() == 672
    assert dict(
        Requirement.objects.values_list("framework__name").annotate(
            n=__import__("django").db.models.Count("pk")
        )
    ) == {"NIS": 195, "PSNC": 128}
    assert RiskScenario.objects.filter(factors_to_verify=True).count() == 16
    assert sorted(
        RiskScenario.objects.filter(factors_to_verify=True).values_list("code", flat=True)
    ) == sorted(
        [
            "R05",
            "R09",
            "R14",
            "R15",
            "R20",
            "R21",
            "R23",
            "R24",
            "R27",
            "R29",
            "R35",
            "R40",
            "R41",
            "R42",
            "R43",
            "R44",
        ]
    )
    assert RiskScenario.objects.filter(scope="transversal").count() == 9
    assert not Requirement.objects.filter(function="").exists()


def test_seed_is_idempotent_and_keeps_manual_edits(seeded, adm):
    before = (
        Requirement.objects.count(),
        RiskScenario.objects.count(),
        RiskRequirementLink.objects.count(),
    )
    r = Requirement.objects.get(framework__name="NIS", name="PR.AA-03.3")
    original = r.description
    adm.patch(f"{RQ}{r.pk}/", {"description": "modificato a mano"}, format="json")
    out = seed.load_all()
    assert out == {"frameworks": 0, "requirements": 0, "scenarios": 0, "links": 0, "levels": 0}
    assert (
        Requirement.objects.count(),
        RiskScenario.objects.count(),
        RiskRequirementLink.objects.count(),
    ) == before
    assert Requirement.objects.get(pk=r.pk).description == "modificato a mano"
    seed.load_all(update=True)  # --update riallinea ai valori del file
    assert Requirement.objects.get(pk=r.pk).description == original


def test_seed_classifications_match_the_mapping_and_scopes(seeded):
    rows = list(csv.DictReader(open(Path(seed.DATA) / "requisiti_nis_psnc.csv", encoding="utf-8")))
    expected = {(r["framework"], r["codice"]): seed.CLASS_MAP[r["classificazione"]] for r in rows}
    got = {
        (r.framework.name, r.name): r.classification
        for r in Requirement.objects.select_related("framework")
    }
    assert got == expected  # il ricalcolo dalla mappatura coincide con il file
    nis = Requirement.objects.filter(framework__name="NIS").first()
    psnc = Requirement.objects.filter(framework__name="PSNC").first()
    assert nis.scope == "organization" and nis.scope_qualifications == []
    assert psnc.scope == "qualified_systems" and psnc.scope_qualifications == ["BENE_ICT"]
    assert Requirement.objects.get(framework__name="NIS", name="DE.AE-03.1").function == "DE"


# --- requisiti ----------------------------------------------------------------------------------------------------------
def test_requirement_derives_fields_validates_code_and_business_key(adm):
    f = fw(adm, "TEST", default_scope="organization")
    r = req(adm, f["id"], "PR.AA-03.3")
    d = r["fields"]
    assert (d["function"], d["category"], d["measure"], d["point"]) == (
        "PR",
        "PR.AA",
        "PR.AA-03",
        "3",
    )
    assert d["scope"] == "organization" and r["code"].startswith("REQ-")
    bad = adm.post(RQ, {"name": "PRAA-1", "fields": {"framework": f["id"]}}, format="json")
    assert bad.data["code"] == "invalid_requirement_code"
    dup = adm.post(RQ, {"name": "PR.AA-03.3", "fields": {"framework": f["id"]}}, format="json")
    assert dup.status_code == 409 and dup.data["code"] == "duplicate_business_key"
    other = fw(adm, "OTHER")
    assert req(adm, other["id"], "PR.AA-03.3")  # stesso codice in un altro framework: ok
    assert (
        adm.patch(f"{RQ}{r['id']}/", {"name": "ID.AM-01.1"}, format="json").data["fields"][
            "function"
        ]
        == "ID"
    )
    assert (
        adm.patch(f"{RQ}{r['id']}/", {"fields": {"function": "XX"}}, format="json").data["code"]
        == "field_readonly"
    )
    assert adm.get(RQ, {"search": "PR.AA-03"}).data["count"] == 1


def test_scope_defaults_from_framework_and_can_be_overridden_per_requirement(adm):
    f = fw(adm, "PS", default_scope="qualified_systems", default_scope_qualifications=["BENE_ICT"])
    a = req(adm, f["id"], "PR.AC-1.1")
    assert a["fields"]["scope"] == "qualified_systems" and a["fields"]["scope_qualifications"] == [
        "BENE_ICT"
    ]
    b = req(adm, f["id"], "PR.AC-1.2", scope="organization")  # «salvo dove diversamente espresso»
    assert b["fields"]["scope"] == "organization" and b["fields"]["scope_qualifications"] == []
    bad = adm.patch(f"{RQ}{b['id']}/", {"fields": {"scope": "qualified_systems"}}, format="json")
    assert bad.data["code"] == "scope_qualifications_required"


def test_framework_business_key_and_reserved_field_names(adm):
    fw(adm, "UNO")
    assert adm.post(FW, {"name": "UNO"}, format="json").data["code"] == "duplicate_business_key"
    from apps.entities.modelfields import FieldSpec
    from apps.entities.registry import register_entity

    with pytest.raises(ValueError):
        register_entity(
            object, key="zzz", module="x", plural="z", fields=[FieldSpec("version", "text")]
        )


# --- stati di attuazione ------------------------------------------------------------------------------------------------------
def test_status_derives_name_requires_state_and_unique_per_requirement(adm):
    f = fw(adm, "S1")
    r = req(adm, f["id"], "PR.AA-01.1")
    s = status(adm, r["id"], "parzialmente_attuato", implementation_description="MFA su VPN")
    assert s["name"] == "S1 PR.AA-01.1" and s["code"].startswith("ATT-")
    assert (
        adm.post(ST, {"fields": {"requirement": r["id"], "state": "attuato"}}, format="json").data[
            "code"
        ]
        == "duplicate_business_key"
    )
    assert adm.post(ST, {"fields": {"requirement": r["id"]}}, format="json").status_code == 400
    r2 = req(adm, f["id"], "PR.AA-01.2")
    assert (
        adm.post(ST, {"fields": {"requirement": r2["id"], "state": "boh"}}, format="json").data[
            "reason"
        ]
        == "invalid_option"
    )


def test_not_applicable_needs_rationale(adm):
    f = fw(adm, "S2")
    r = req(adm, f["id"], "PR.AA-01.1")
    bad = adm.post(
        ST, {"fields": {"requirement": r["id"], "state": "non_applicabile"}}, format="json"
    )
    assert bad.data["code"] == "na_rationale_required"
    ok = status(adm, r["id"], "non_applicabile", na_rationale="Non usiamo sistemi cloud")
    assert ok["fields"]["na_rationale"].startswith("Non")


def test_status_history_and_exceptions_are_audited(adm):
    f = fw(adm, "S3")
    r = req(adm, f["id"], "PR.AA-01.1")
    s = status(adm, r["id"], "attuato")
    sid = s["id"]
    new = adm.put(
        f"{ST}{sid}/exceptions/",
        {
            "exceptions": [
                {
                    "target_type": "group",
                    "target": "G2",
                    "state": "parzialmente_attuato",
                    "note": "fornitori",
                }
            ]
        },
        format="json",
    )
    assert new.status_code == 200 and new.data[0]["target"] == "G2"
    d = adm.get(f"{ST}{sid}/").data
    assert d["version"] == 2
    rev = Revision.objects.get(entity_type="requirement_status", entity_id=sid, version=2)
    assert (
        rev.changes == ["exceptions"]
        and rev.snapshot["exceptions"][0]["state"] == "parzialmente_attuato"
    )
    same = adm.put(f"{ST}{sid}/exceptions/", {"exceptions": new.data}, format="json")
    assert (
        same.status_code == 200 and adm.get(f"{ST}{sid}/").data["version"] == 2
    )  # invariato: nessuna versione
    assert adm.put(f"{ST}{sid}/exceptions/", {"exceptions": []}, format="json").data == []
    assert adm.get(f"{ST}{sid}/").data["version"] == 3


def test_exceptions_validation(adm):
    f = fw(adm, "S4")
    r = req(adm, f["id"], "PR.AA-01.1")
    sid = status(adm, r["id"], "attuato")["id"]

    def put(items):
        return adm.put(f"{ST}{sid}/exceptions/", {"exceptions": items}, format="json")

    assert (
        put([{"target_type": "group", "target": "G9", "state": "attuato"}]).data["code"]
        == "invalid_exceptions"
    )
    assert (
        put([{"target_type": "group", "target": "G1", "state": "boh"}]).data["code"]
        == "invalid_exceptions"
    )
    assert (
        put(
            [
                {
                    "target_type": "system",
                    "target": "00000000-0000-0000-0000-000000000000",
                    "state": "attuato",
                }
            ]
        ).status_code
        == 400
    )
    two = [{"target_type": "group", "target": "G1", "state": "attuato"}] * 2
    assert put(two).data["code"] == "invalid_exceptions"  # duplicati
    sysid = adm.post(
        "/api/inventory/systems/",
        {"name": "S", "fields": {"system_type": "SOFTWARE"}},
        format="json",
    ).data["id"]
    assert (
        put([{"target_type": "system", "target": sysid, "state": "non_attuato"}]).status_code == 200
    )


def test_unit_scope_owner_edits_only_own_unit_statuses(adm):
    f = fw(adm, "S5")
    mine, other = req(adm, f["id"], "PR.AA-01.1"), req(adm, f["id"], "PR.AA-01.2")
    org = adm.post(
        "/api/inventory/organizations/",
        {"name": "IT", "custom_fields": {"kind": "department"}},
        format="json",
    ).data
    me = make_user("own@example.com", "owner")
    adm.post(
        "/api/inventory/people/",
        {
            "name": "Io",
            "fields": {"user": str(me.pk)},
            "connections": {"person-organization": [org["id"]]},
        },
        format="json",
    )
    a = status(adm, mine["id"], "attuato")
    status(adm, other["id"], "attuato")
    adm.patch(
        f"{ST}{a['id']}/",
        {"connections": {"requirement-status-organization": [org["id"]]}},
        format="json",
    )
    c = client(type(me).objects.get(pk=me.pk))
    assert c.get(ST).data["count"] == 2  # lettura generale
    assert (
        c.patch(f"{ST}{a['id']}/", {"fields": {"state": "non_attuato"}}, format="json").status_code
        == 200
    )
    b = adm.get(ST, {"search": "01.2"}).data["results"][0]["id"]
    assert (
        c.patch(f"{ST}{b}/", {"fields": {"state": "non_attuato"}}, format="json").status_code == 403
    )


# --- albero e %  --------------------------------------------------------------------------------------------------------------------
def test_tree_endpoint_percentages_obsolete_and_not_assessed(adm):
    f = fw(adm, "T1")
    a, b, c, d = (req(adm, f["id"], f"PR.AA-01.{i}") for i in (1, 2, 3, 4))
    status(adm, a["id"], "attuato")
    status(adm, b["id"], "non_attuato")
    status(adm, c["id"], "non_applicabile", na_rationale="x")
    adm.patch(f"{RQ}{d['id']}/", {"fields": {"status_obsolete": True}}, format="json")
    t = adm.get("/api/compliance/tree/", {"framework": f["id"]}).data
    assert (
        t["summary"]["total"] == 3
        and t["summary"]["percentage"] == 50.0
        and t["summary"]["excluded"] == 1
    )
    pr = t["tree"][0]
    assert (
        pr["code"] == "PR"
        and pr["children"][0]["children"][0]["code"] == "PR.AA-01"
        and len(pr["children"][0]["children"][0]["children"]) == 3
    )
    assert (
        adm.get(
            "/api/compliance/tree/", {"framework": "00000000-0000-0000-0000-000000000000"}
        ).status_code
        == 404
    )


# --- mappatura rischi ↔ requisiti --------------------------------------------------------------------------------------------------
def test_links_from_requirement_recompute_classification_and_keep_manual_classes(adm):
    f = fw(adm, "L1")
    r = req(adm, f["id"], "PR.AA-01.1")
    s1 = adm.post(SC, {"name": "Scenario 1", "fields": {"code": "RX1"}}, format="json").data
    s2 = adm.post(SC, {"name": "Scenario 2", "fields": {"code": "RX2"}}, format="json").data
    put = lambda items: adm.put(f"{RQ}{r['id']}/risks/", {"links": items}, format="json")  # noqa: E731
    assert put([{"scenario": s1["id"], "link_type": "direct"}]).status_code == 200
    assert adm.get(f"{RQ}{r['id']}/").data["fields"]["classification"] == "direct"
    put(
        [
            {"scenario": s1["id"], "link_type": "direct"},
            {"scenario": s2["id"], "link_type": "support"},
        ]
    )
    assert adm.get(f"{RQ}{r['id']}/").data["fields"]["classification"] == "direct_support"
    put([{"scenario": s2["id"], "link_type": "support"}])
    assert adm.get(f"{RQ}{r['id']}/").data["fields"]["classification"] == "support"
    put([])
    assert adm.get(f"{RQ}{r['id']}/").data["fields"]["classification"] is None
    # trasversale: impostata a mano, la mappatura non la cambia
    adm.patch(f"{RQ}{r['id']}/", {"fields": {"classification": "transversal"}}, format="json")
    put([{"scenario": s1["id"], "link_type": "direct"}])
    assert adm.get(f"{RQ}{r['id']}/").data["fields"]["classification"] == "transversal"
    assert put([{"scenario": s1["id"], "link_type": "boh"}]).data["code"] == "invalid_links"
    assert (
        put([{"scenario": "00000000-0000-0000-0000-000000000000", "link_type": "direct"}]).data[
            "code"
        ]
        == "invalid_links"
    )
    assert Revision.objects.filter(
        entity_type="requirement", entity_id=r["id"], changes__contains=["risk_links"]
    ).exists()


def test_links_from_scenario_side_and_relations_groups(adm):
    f = fw(adm, "L2")
    r1, r2 = req(adm, f["id"], "PR.AA-01.1"), req(adm, f["id"], "PR.AA-01.2")
    s = adm.post(SC, {"name": "Scenario", "fields": {"code": "RY1"}}, format="json").data
    items = [
        {"requirement": r1["id"], "link_type": "direct"},
        {"requirement": r2["id"], "link_type": "support"},
    ]
    r = adm.put(f"{SC}{s['id']}/requirements/", {"links": items}, format="json")
    assert r.status_code == 200 and [x["link_type"] for x in r.data] == ["direct", "support"]
    assert adm.get(f"{RQ}{r1['id']}/").data["fields"]["classification"] == "direct"
    assert adm.get(f"{RQ}{r2['id']}/").data["fields"]["classification"] == "support"
    rel = adm.get(f"{SC}{s['id']}/relations/").data
    assert next(g for g in rel if g["key"] == "requirement-links")["count"] == 2
    rel = adm.get(f"{RQ}{r1['id']}/relations/").data
    assert next(g for g in rel if g["key"] == "risk-links")["items"][0]["name"] == "Scenario"
    assert adm.get(f"{RQ}{r1['id']}/risks/").data[0]["code"] == "RY1"
    viewer = client(make_user("v@example.com"))
    assert viewer.put(f"{RQ}{r1['id']}/risks/", {"links": []}, format="json").status_code == 403


def test_scenario_card_flag_factors_to_verify_cleared_on_manual_save(seeded, adm):
    sc = RiskScenario.objects.get(code="R05")
    assert sc.factors_to_verify is True
    d = adm.patch(
        f"{SC}{sc.pk}/", {"fields": {"applicability_factors": ["privilegi"]}}, format="json"
    ).data
    assert d["fields"]["factors_to_verify"] is False and d["fields"]["code"] == "R05"
    assert (
        adm.post(SC, {"name": "dup", "fields": {"code": "R05"}}, format="json").data["code"]
        == "duplicate_business_key"
    )
    assert adm.get(SC, {"search": "R05"}).data["count"] == 1  # ricerca per codice
    assert (
        adm.post(
            SC, {"name": "x", "fields": {"code": "R99", "threats": "non una lista"}}, format="json"
        ).status_code
        == 400
    )


# --- Beni ICT ----------------------------------------------------------------------------------------------------------------------------
def test_ict_view_lists_qualified_requirements_exceptions_and_systems(adm):
    f = fw(adm, "P1", default_scope="qualified_systems", default_scope_qualifications=["BENE_ICT"])
    r = req(adm, f["id"], "PR.AC-1.1")
    org_req = req(adm, f["id"], "PR.AC-1.2", scope="organization")
    ict = adm.post(
        "/api/inventory/systems/",
        {
            "name": "ICT",
            "fields": {
                "system_type": "SOFTWARE",
                "regulatory_qualifications": ["BENE_ICT"],
                "qualification_details": QUAL_DETAILS,
            },
        },
        format="json",
    ).data
    plain = adm.post(
        "/api/inventory/systems/",
        {"name": "Normale", "fields": {"system_type": "SOFTWARE"}},
        format="json",
    ).data
    sid = status(adm, r["id"], "attuato")["id"]
    adm.put(
        f"{ST}{sid}/exceptions/",
        {
            "exceptions": [
                {
                    "target_type": "system",
                    "target": ict["id"],
                    "state": "non_attuato",
                    "note": "legacy",
                },
                {"target_type": "system", "target": plain["id"], "state": "non_attuato"},
            ]
        },
        format="json",
    )
    adm.patch(
        f"{ST}{sid}/", {"connections": {"requirement-status-system": [plain["id"]]}}, format="json"
    )
    d = adm.get("/api/compliance/ict-assets/").data
    assert [x["name"] for x in d["systems"]] == ["ICT"] and d["systems"][0]["exceptions"] == 1
    only = next(x for x in d["requirements"] if x["id"] == r["id"])
    assert [e["system"] for e in only["exceptions"]] == [ict["id"]] and only[
        "voluntary_systems"
    ] == [plain["id"]]
    assert all(
        x["name"] != org_req["name"] for x in d["requirements"]
    )  # ambito «organizzazione»: escluso


# --- azioni dal requisito -----------------------------------------------------------------------------------------------------------------
def test_create_action_from_requirement_and_rule_gets_normative_type(adm):
    f = fw(adm, "A1")
    r = req(adm, f["id"], "GV.PO-01.1")
    rule = req(adm, f["id"], "GV.RR-01.1", classification="rule")
    a = adm.post(
        f"{RQ}{r['id']}/actions/",
        {"title": "Aggiornare la policy", "due_date": "2027-09-01"},
        format="json",
    )
    assert a.status_code == 201 and a.data["code"].startswith("AZ-")
    d = adm.get(f"/api/tasks/actions/{a.data['id']}/").data
    assert d["fields"]["origin_type"] == "requirement" and d["fields"]["origin_label"].endswith(
        "GV.PO-01.1"
    )
    assert (
        d["connections"]["action-requirement"] == [r["id"]]
        and d["fields"]["action_type"] == "misura_trattamento"
    )
    b = adm.post(
        f"{RQ}{rule['id']}/actions/",
        {"title": "Comunicazione annuale", "recurrence_months": 12, "due_date": "2027-03-01"},
        format="json",
    )
    f2 = adm.get(f"/api/tasks/actions/{b.data['id']}/").data["fields"]
    assert f2["action_type"] == "adempimento_normativo" and f2["recurrence_months"] == 12
    assert adm.post(f"{RQ}{r['id']}/actions/", {"title": " "}, format="json").status_code == 400
    assert (
        client(make_user("nope@example.com"))
        .post(f"{RQ}{r['id']}/actions/", {"title": "x"}, format="json")
        .status_code
        == 403
    )


def test_verified_action_proposes_but_does_not_apply_the_status_change(adm, admin_user):
    f = fw(adm, "A2")
    r = req(adm, f["id"], "PR.AA-01.1")
    resp = make_user("resp@example.com")
    s = status(adm, r["id"], "non_attuato")
    adm.patch(f"{ST}{s['id']}/", {"responsible_users": [str(resp.pk)]}, format="json")
    act = adm.post(f"{RQ}{r['id']}/actions/", {"title": "Implementare MFA"}, format="json").data
    A = "/api/tasks/actions/"
    adm.post(f"{A}{act['id']}/transition/", {"to": "completed", "note": "fatto"}, format="json")
    att = adm.get(f"{RQ}{r['id']}/attuazione/").data
    assert att["proposals"] == [] and len(att["actions"]) == 1
    verifier = client(make_user("ver@example.com", "ciso"))
    assert (
        verifier.post(f"{A}{act['id']}/transition/", {"to": "verified"}, format="json").status_code
        == 200
    )
    n = Notification.objects.filter(user=resp, kind="requirement_proposal")
    assert (
        n.count() == 1
        and "Implementare" not in n[0].title["it"]
        and "PR.AA-01.1" in n[0].title["it"]
    )
    att = adm.get(f"{RQ}{r['id']}/attuazione/").data
    assert [p["name"] for p in att["proposals"]] == ["Implementare MFA"]
    assert (
        adm.get(f"{ST}{s['id']}/").data["fields"]["state"] == "non_attuato"
    )  # proposto, non applicato


# --- import/export -----------------------------------------------------------------------------------------------------------------------------
def csvf(text, name="f.csv"):
    return SimpleUploadedFile(name, text.encode("utf-8"))


def test_requirement_import_upserts_by_framework_and_code_and_roundtrips(adm):
    fw(adm, "IMP")
    text = "nome,descrizione,campo:framework,campo:classification\nPR.AA-01.1,Testo uno,IMP,direct\nPR.AA-01.2,Testo due,IMP,\n"
    r = adm.post(
        "/api/importexport/entity:requirement/preview/", {"file": csvf(text)}, format="multipart"
    )
    assert r.data["summary"]["created"] == 2, r.data["results"]
    adm.post(f"/api/importexport/jobs/{r.data['id']}/confirm/", {}, format="json")
    again = adm.post(
        "/api/importexport/entity:requirement/preview/",
        {"file": csvf(text.replace("Testo due", "Testo DUE"))},
        format="multipart",
    )
    assert (
        again.data["summary"]["created"],
        again.data["summary"]["updated"],
        again.data["summary"]["unchanged"],
    ) == (0, 1, 1)
    bad = adm.post(
        "/api/importexport/entity:requirement/preview/",
        {"file": csvf("nome,campo:framework\nPR.AA-01.9,NESSUNO\n")},
        format="multipart",
    )
    assert bad.data["results"][0]["error"]["reason"] == "unknown_reference"
    exp = adm.get("/api/importexport/entity:requirement/export/", {"fmt": "xlsx"})
    r2 = adm.post(
        "/api/importexport/entity:requirement/preview/",
        {"file": SimpleUploadedFile("e.xlsx", exp.content)},
        format="multipart",
    )
    assert (
        r2.data["summary"]["error"] == 0
        and r2.data["summary"]["created"] == 0
        and r2.data["summary"]["updated"] == 0
    )


def test_risk_links_import_export_profile(seeded, adm):
    exp = adm.get("/api/importexport/links:risk_requirements/export/", {"fmt": "csv"})
    lines = exp.content.decode("utf-8-sig").strip().splitlines()
    assert lines[0] == "rischio,framework,requisito,tipo" and len(lines) == 673
    r = adm.post(
        "/api/importexport/links:risk_requirements/preview/",
        {"file": SimpleUploadedFile("l.csv", exp.content)},
        format="multipart",
    )
    assert r.data["summary"]["unchanged"] == 672 and r.data["summary"]["error"] == 0
    text = "rischio,framework,requisito,tipo\nR01,NIS,ID.AM-08.1,supporto\nR99,NIS,ID.AM-08.1,diretto\n"
    r = adm.post(
        "/api/importexport/links:risk_requirements/preview/",
        {"file": csvf(text)},
        format="multipart",
    )
    assert r.data["summary"]["updated"] == 1 and r.data["summary"]["error"] == 1
    adm.post(
        f"/api/importexport/jobs/{r.data['id']}/confirm/", {"skip_errors": True}, format="json"
    )
    assert (
        RiskRequirementLink.objects.get(
            scenario__code="R01", requirement__name="ID.AM-08.1"
        ).link_type
        == "support"
    )
    assert (
        adm.post(
            "/api/importexport/links:risk_requirements/preview/",
            {"file": csvf("a,b\n1,2\n")},
            format="multipart",
        ).data["code"]
        == "import_unknown_columns"
    )


def test_meta_and_permissions_for_compliance_module(seeded, adm):
    m = {e["key"]: e for e in adm.get("/api/meta").data["entities"]}
    assert {"framework", "requirement", "requirement_status", "risk_scenario"} <= set(m)
    assert m["requirement"]["module"] == "compliance" and m["risk_scenario"]["module"] == "risk"
    viewer = client(make_user("vw@example.com"))
    assert (
        viewer.get(RQ).status_code == 200 and viewer.get("/api/compliance/tree/").status_code == 200
    )
    assert viewer.post(RQ, {"name": "PR.AA-01.1"}, format="json").status_code == 403
    assert get_spec("requirement_status").unit_connection == "requirement-status-organization"


def test_mitigation_levels_are_loaded_on_the_nis_requirements_without_overwriting_manual_ones(
    seeded, adm
):
    """195 requisiti NIS delle misure rafforzate con livello L1–L4 (file fornito dal responsabile, 23/12/2026)."""
    from collections import Counter

    nis = Requirement.objects.filter(framework__name="NIS")
    assert nis.count() == 195 and not nis.filter(mitigation_level="").exists()
    assert Counter(nis.values_list("mitigation_level", flat=True)) == {
        "L1": 76,
        "L2": 15,
        "L3": 82,
        "L4": 22,
    }
    assert (
        not Requirement.objects.filter(framework__name="PSNC").exclude(mitigation_level="").exists()
    )
    r = nis.get(name="GV.RM-03.1")
    assert r.mitigation_level == "L1"
    adm.patch(f"{RQ}{r.pk}/", {"fields": {"mitigation_level": "L3"}}, format="json")
    assert (
        seed.load_all()["levels"] == 0 and Requirement.objects.get(pk=r.pk).mitigation_level == "L3"
    )
    assert (
        seed.load_all(update=True)["levels"] == 1
        and Requirement.objects.get(pk=r.pk).mitigation_level == "L1"
    )


def test_procedure_requirements_are_covered_by_published_procedure_documents(seeded, adm):
    from apps.entities.models import Connection, ConnectionDefinition, Counter
    from apps.policies import services as policy_services
    from apps.policies.models import Document, DocumentVersion

    needs = Requirement.objects.filter(requires_procedure=True)
    assert needs.count() == 75 and needs.filter(framework__name="NIS").count() == 75
    r = needs.first()
    base = adm.get(f"/api/compliance/requirements/{r.pk}/attuazione/").data["procedure"]
    assert base["required"] is True and base["state"] == "missing"
    ov = adm.get("/api/compliance/procedures/").data
    assert ov["total"] == 75 and ov["counts"] == {"missing": 75, "draft": 0, "current": 0}

    def doc(kind, name):
        d = adm.post(
            "/api/policies/documents/", {"name": name, "fields": {"doc_type": kind}}, format="json"
        )
        assert d.status_code == 201, d.data
        return d.data["id"]

    def link(doc_id):
        d = ConnectionDefinition.objects.get(name="document-requirement")
        Connection.objects.create(
            definition=d, from_type="document", from_id=doc_id, to_type="requirement", to_id=r.pk
        )

    policy = doc("POL", "Politica")
    link(policy)  # una politica non è una procedura
    assert (
        adm.get(f"/api/compliance/requirements/{r.pk}/attuazione/").data["procedure"]["state"]
        == "missing"
    )
    proc = doc("PRO", "Procedura di gestione degli accessi")
    link(proc)
    got = adm.get(f"/api/compliance/requirements/{r.pk}/attuazione/").data["procedure"]
    assert got["state"] == "draft" and {x["name"] for x in got["documents"]} == {
        "Politica",
        "Procedura di gestione degli accessi",
    }
    d = Document.objects.get(pk=proc)
    DocumentVersion.objects.create(
        document=d,
        incremental_id=Counter.next("document_version"),
        name="v1.0",
        number="1.0",
        status="published",
    )
    policy_services.sync_document(d)
    assert (
        adm.get(f"/api/compliance/requirements/{r.pk}/attuazione/").data["procedure"]["state"]
        == "current"
    )
    assert adm.get("/api/compliance/procedures/").data["counts"] == {
        "missing": 74,
        "draft": 0,
        "current": 1,
    }
    # un requisito che non la richiede non ha nulla da coprire
    other = Requirement.objects.filter(requires_procedure=False).first()
    assert adm.get(f"/api/compliance/requirements/{other.pk}/attuazione/").data["procedure"] == {
        "required": False,
        "state": None,
        "documents": [],
    }
    # il valore messo a mano non si ripristina all'avvio successivo; --update riallinea al file
    adm.patch(f"{RQ}{r.pk}/", {"fields": {"requires_procedure": False}}, format="json")
    seed.load_all()
    assert Requirement.objects.get(pk=r.pk).requires_procedure is False
    seed.load_all(update=True)
    assert Requirement.objects.get(pk=r.pk).requires_procedure is True
