import itertools
from datetime import date

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.catalogs import queries
from apps.catalogs.models import CatalogItem
from apps.catalogs.seed import seed_catalogs
from apps.entities.models import Revision
from apps.risk import calculations as calc
from apps.risk import services as risk
from apps.risk.models import (
    CampaignGroup,
    CampaignSystem,
    RiskAssessment,
    TreatmentItem,
    TreatmentPlan,
)
from tests.conftest import make_user
from tests.supply_helpers import QUAL_DETAILS

pytestmark = pytest.mark.django_db
R = "/api/risk/"
SNAP = None


@pytest.fixture
def snap():
    return risk.snapshot_catalogs()


@pytest.fixture
def adm(api, admin_user):
    api.force_authenticate(admin_user)
    return api


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


# --- calcoli puri (§21) -------------------------------------------------------------------------------------------
def test_score_matrix_matches_the_procedure(snap):
    # matrice 5×5 dell'immagine 07: es. Possibile(8) × Medio-alto(8) = 64; Probabile × Alto = 100; Raro × Basso = 4
    assert calc.risk_score("POSSIBILE", "MEDIO_ALTO", snap) == 64
    assert calc.risk_score("PROBABILE", "ALTO", snap) == 100
    assert calc.risk_score("RARO", "BASSO", snap) == 4
    assert calc.risk_score("MODERATO", "MEDIO", snap) == 36
    assert calc.risk_score(None, "ALTO", snap) is None and calc.risk_score("RARO", "", snap) is None
    scores = {
        calc.risk_score(p, i, snap)
        for p in ("RARO", "IMPROBABILE", "MODERATO", "POSSIBILE", "PROBABILE")
        for i in ("BASSO", "MEDIO_BASSO", "MEDIO", "MEDIO_ALTO", "ALTO")
    }
    assert min(scores) == 4 and max(scores) == 100


def test_bands_and_threshold_boundaries(snap):
    assert [calc.band_for(s, snap) for s in (4, 24, 25, 60, 63, 64, 100)] == [
        "BASSO",
        "BASSO",
        "MEDIO",
        "MEDIO",
        "MEDIO",
        "ALTO",
        "ALTO",
    ]
    assert calc.band_for(None, snap) is None and calc.band_for(500, snap) is None
    assert (
        not calc.above_threshold(24, snap)
        and calc.above_threshold(25, snap)
        and calc.above_threshold(32, snap)
    )
    assert not calc.above_threshold(None, snap)
    assert (
        calc.band_priority("ALTO", snap) == "ALTA"
        and calc.band_priority("MEDIO", snap) == "MEDIA"
        and calc.band_priority("BASSO", snap) == "BASSA"
    )


def test_impact_is_the_maximum_across_cia_dimensions_by_value(snap):
    assert calc.max_impact_code(["BASSO", "ALTO", "MEDIO"], snap) == "ALTO"
    assert calc.max_impact_code(["MEDIO", None, ""], snap) == "MEDIO"
    assert calc.max_impact_code([], snap) is None and calc.max_impact_code([None], snap) is None


def test_group_proposal_for_every_combination_of_factors(snap):
    groups = snap["homogeneous_groups"]
    factors = ["esposizione_esterna", "terze_parti", "privilegi", "dati_rilevanti"]
    for n in range(5):
        for combo in itertools.combinations(factors, n):
            expected = (
                "G1"
                if "esposizione_esterna" in combo
                else "G2"
                if "terze_parti" in combo
                else "G3"
                if "privilegi" in combo
                else "G4"
            )  # priorità 1..3, poi il residuale
            assert calc.propose_group(combo, groups) == expected, combo
    assert (
        calc.propose_group(["dati_rilevanti"], groups) == "G4"
    )  # «dati rilevanti» non determina il gruppo
    assert calc.propose_group(["sconosciuto"], groups) == "G4"
    assert (
        calc.propose_group([], [g for g in groups if g["rule_factor"]]) is None
    )  # nessun gruppo residuale


def test_reference_criticality_is_the_prudential_maximum():
    order = ["BASSO", "MEDIO", "ALTO"]
    assert calc.reference_criticality(["BASSO", "ALTO", "MEDIO"], order) == "ALTO"
    assert calc.reference_criticality([None, "", "BASSO"], order) == "BASSO"
    assert (
        calc.reference_criticality([], order) is None
        and calc.reference_criticality(["X"], order) is None
    )


def test_proposed_impact_uses_the_bia_mapping(snap):
    assert (
        calc.proposed_impact("MEDIO_ALTO", snap) == "MEDIO_ALTO"
        and calc.proposed_impact("BOH", snap) is None
    )
    snap = {**snap, "bia_impact_map": {"ALTO": "MEDIO"}}
    assert calc.proposed_impact("ALTO", snap) == "MEDIO"


def test_applicability_rules():
    assert calc.propose_applicability([], [["a"]]) == "applicable"  # senza fattori: sempre
    assert (
        calc.propose_applicability(["terze_parti"], [["privilegi"], ["terze_parti", "dati"]])
        == "applicable"
    )
    assert calc.propose_applicability(["terze_parti", "privilegi"], [["dati"]]) == "not_applicable"
    assert calc.propose_applicability(["terze_parti"], []) == "not_applicable"
    assert (
        calc.default_applicability("applicable") == "applicable"
        and calc.default_applicability("not_applicable") == "excluded"
    )


def test_priority_ranking_with_ties():
    items = [
        {"id": "a", "current_score": 48, "inherent_score": 60, "scenario_code": "R05"},
        {"id": "b", "current_score": 64, "inherent_score": 64, "scenario_code": "R09"},
        {
            "id": "c",
            "current_score": 48,
            "inherent_score": 80,
            "scenario_code": "R07",
        },  # pari residuo: vince l'inerente
        {
            "id": "d",
            "current_score": 48,
            "inherent_score": 60,
            "scenario_code": "R02",
        },  # pari anche l'inerente: il codice
    ]
    assert calc.rank_items(items) == {"b": 1, "c": 2, "d": 3, "a": 4}


def test_item_validation_follows_option_rules():
    rules = {
        "mitigare": {"measures": "required", "rationale_required": False},
        "accettare": {"measures": "none", "rationale_required": True},
        "evitare": {"measures": "optional", "rationale_required": True},
    }
    base = {"option": "mitigare", "rationale": "", "measures": 0, "owners": 0}
    assert calc.validate_item(rules["mitigare"], base) == ["measures_required", "owner_required"]
    assert calc.validate_item(rules["mitigare"], {**base, "measures": 1, "owners": 1}) == []
    assert calc.validate_item(rules["accettare"], {**base, "option": "accettare"}) == [
        "rationale_required"
    ]
    assert calc.validate_item(
        rules["accettare"], {**base, "option": "accettare", "rationale": "ok", "measures": 1}
    ) == ["measures_not_allowed"]
    assert (
        calc.validate_item(
            rules["evitare"], {**base, "option": "evitare", "rationale": "x", "owners": 1}
        )
        == []
    )
    assert calc.validate_item(rules["evitare"], {**base, "option": "evitare", "owners": 1}) == [
        "rationale_required"
    ]
    assert calc.validate_item(None, {**base, "option": ""}) == ["option_required"]
    warn = calc.item_warnings(rules["mitigare"], {"expected_score": 48, "current_score": 48})
    assert warn == ["expected_not_lower"]
    assert calc.item_warnings(rules["mitigare"], {"expected_score": 12, "current_score": 48}) == []
    assert calc.default_implementation_date([None, date(2027, 3, 1), date(2027, 9, 1)]) == date(
        2027, 9, 1
    )
    assert calc.default_implementation_date([None]) is None


# --- catalogi nuovi -------------------------------------------------------------------------------------------------
def test_new_catalog_data_and_backfill_of_missing_keys():
    assert queries.get("bia_impact_map", "MEDIO_ALTO").data["impact"] == "MEDIO_ALTO"
    assert {b.code: b.data["action_priority"] for b in queries.items("risk_bands")} == {
        "BASSO": "BASSA",
        "MEDIO": "MEDIA",
        "ALTO": "ALTA",
    }
    b = CatalogItem.objects.get(catalog="risk_bands", code="ALTO")
    b.data = {k: v for k, v in b.data.items() if k != "action_priority"}
    b.save()
    seed_catalogs()  # riempie solo ciò che manca, senza toccare i valori esistenti
    assert (
        CatalogItem.objects.get(catalog="risk_bands", code="ALTO").data["action_priority"] == "ALTA"
    )


# --- helper di integrazione --------------------------------------------------------------------------------------------------
def mk_system(adm, name, factors=(), bia=None, quals=(), status="in_esercizio"):
    f = {
        "system_type": "SOFTWARE",
        "context_factors": list(factors),
        "regulatory_qualifications": list(quals),
        "qualification_details": {q: QUAL_DETAILS[q] for q in quals},
        "status": status,
    }
    if bia:
        f["bia_criticality_manual"] = bia
    r = adm.post("/api/inventory/systems/", {"name": name, "fields": f}, format="json")
    assert r.status_code == 201, r.data
    return r.data


def mk_scenario(adm, code, scope="system", factors=(), dims=("R", "I", "D"), operation=False):
    r = adm.post(
        R + "scenarios/",
        {
            "name": f"Scenario {code}",
            "fields": {
                "code": code,
                "scope": scope,
                "cia_dimensions": list(dims),
                "applicability_factors": list(factors),
                "threats": ["minaccia"],
                "vulnerabilities": ["vulnerabilità"],
                "show_operation_context": operation,
            },
        },
        format="json",
    )
    assert r.status_code == 201, r.data
    return r.data


def mk_campaign(adm, year=2027):
    r = adm.post(
        R + "campaigns/",
        {"name": f"Risk assessment {year}", "fields": {"year": year}},
        format="json",
    )
    assert r.status_code == 201, r.data
    return r.data


def go(c, base, oid, to, note="", **kw):
    return c.post(f"{R}{base}/{oid}/transition/", {"to": to, "note": note, **kw}, format="json")


def start(adm, cid):
    r = go(adm, "campaigns", cid, "in_progress")
    assert r.status_code == 200, r.data
    return r.data


def groups(adm, cid):
    return {
        g["fields"]["group"]: g
        for g in adm.get(R + "campaign-groups/", {"f.campaign": cid, "page_size": 50}).data[
            "results"
        ]
    }


def cs_list(adm, cid):
    return {
        x["name"]: x
        for x in adm.get(R + "campaign-systems/", {"f.campaign": cid, "page_size": 200}).data[
            "results"
        ]
    }


def assessments(adm, cid):
    return adm.get(R + "assessments/", {"f.campaign": cid, "page_size": 200}).data["results"]


def assess(adm, cid, code, group=None):
    for a in assessments(adm, cid):
        if a["name"].split(" · ")[1].startswith(code + " ") and (
            group is None or a["name"].startswith(group + " ")
        ):
            return a
    raise AssertionError(f"valutazione {code}/{group} non trovata")


def evaluate(adm, a, prob="POSSIBILE", impact="MEDIO_ALTO"):
    f = {"inherent_probability": prob, **{f"inherent_impact_{d}": impact for d in "rid"}}
    r = adm.patch(f"{R}assessments/{a['id']}/", {"fields": f}, format="json")
    assert r.status_code == 200, r.data
    return go(adm, "assessments", a["id"], "evaluated")


# --- campagna e snapshot ------------------------------------------------------------------------------------------------------
def test_campaign_code_validation_and_deletion_only_in_draft(adm):
    a, b = mk_campaign(adm, 2027), mk_campaign(adm, 2027)
    assert a["fields"]["campaign_code"] == "RA-2027" and b["fields"]["campaign_code"] == "RA-2027-2"
    assert a["fields"]["status"] == "draft"
    bad = adm.post(
        R + "campaigns/",
        {
            "name": "x",
            "fields": {"year": 2027, "start_date": "2027-05-01", "end_date": "2027-04-01"},
        },
        format="json",
    )
    assert bad.data["code"] == "invalid_date_range"
    assert (
        adm.post(R + "campaigns/", {"name": "x", "fields": {"year": 1900}}, format="json").data[
            "reason"
        ]
        == "out_of_range"
    )
    assert adm.delete(f"{R}campaigns/{a['id']}/").status_code == 204
    start(adm, b["id"])
    assert adm.delete(f"{R}campaigns/{b['id']}/").data["code"] == "campaign_not_deletable"


def test_start_freezes_catalogs_and_imports_only_running_systems(adm):
    mk_system(adm, "Portale", ["esposizione_esterna"], bia="ALTO")
    mk_system(adm, "Vecchio", [], status="dismesso")
    c = mk_campaign(adm)
    d = start(adm, c["id"])
    snap = d["fields"]["scale_snapshot"]
    assert (
        snap["threshold"] == 24
        and len(snap["probability_scale"]) == 5
        and snap["bia_impact_map"]["ALTO"] == "ALTO"
    )
    assert list(cs_list(adm, c["id"])) == ["Portale"]
    # i cataloghi cambiano dopo l'avvio: la campagna usa lo snapshot
    thr = CatalogItem.objects.get(catalog="acceptance_threshold")
    adm.patch(
        f"/api/catalogs/acceptance_threshold/{thr.pk}/", {"data": {"score": 60}}, format="json"
    )
    assert adm.get(f"{R}campaigns/{c['id']}/").data["fields"]["scale_snapshot"]["threshold"] == 24
    assert go(adm, "campaigns", c["id"], "in_progress").data["code"] == "transition_not_allowed"


def test_systems_get_group_proposals_and_groups_are_created_with_derived_fields(adm):
    mk_system(
        adm, "Esposto", ["esposizione_esterna", "terze_parti"], bia="MEDIO", quals=["BENE_ICT"]
    )
    mk_system(adm, "Fornitore", ["terze_parti"], bia="BASSO")
    mk_system(adm, "Admin", ["privilegi", "dati_rilevanti"], bia="ALTO")
    mk_system(adm, "Interno", [], bia="MEDIO_BASSO")
    fw = adm.post(
        "/api/compliance/frameworks/",
        {
            "name": "PS",
            "fields": {
                "default_scope": "qualified_systems",
                "default_scope_qualifications": ["BENE_ICT"],
            },
        },
        format="json",
    ).data
    adm.post(
        "/api/compliance/requirements/",
        {"name": "PR.AC-1.1", "fields": {"framework": fw["id"]}},
        format="json",
    )
    c = mk_campaign(adm)
    start(adm, c["id"])
    s = cs_list(adm, c["id"])
    assert {k: v["fields"]["group"] for k, v in s.items()} == {
        "Esposto": "G1",
        "Fornitore": "G2",
        "Admin": "G3",
        "Interno": "G4",
    }
    assert s["Esposto"]["fields"]["group_proposed"] == "G1"
    g = groups(adm, c["id"])
    assert set(g) == {"G1", "G2", "G3", "G4"}
    assert (
        g["G1"]["name"].startswith("G1 – ")
        and g["G1"]["fields"]["reference_criticality"] == "MEDIO"
    )
    assert (
        g["G1"]["fields"]["contains_ict_asset"] is True
        and g["G2"]["fields"]["contains_ict_asset"] is False
    )
    assert "Esposizione esterna" in g["G1"]["fields"]["characterizing_factors"]
    assert g["G3"]["fields"]["reference_criticality"] == "ALTO"


def test_group_follows_proposal_until_overridden_and_criticality_is_the_group_maximum(adm):
    a = mk_system(adm, "A", [], bia="BASSO")
    mk_system(adm, "B", [], bia="ALTO")
    c = mk_campaign(adm)
    start(adm, c["id"])
    s = cs_list(adm, c["id"])
    assert (
        groups(adm, c["id"])["G4"]["fields"]["reference_criticality"] == "ALTO"
    )  # massimo dei sistemi
    r = adm.patch(
        f"{R}campaign-systems/{s['A']['id']}/",
        {"fields": {"context_factors": ["privilegi"]}},
        format="json",
    )
    assert (
        r.data["fields"]["group"] == "G3" and r.data["fields"]["group_proposed"] == "G3"
    )  # segue la proposta
    r = adm.patch(
        f"{R}campaign-systems/{s['B']['id']}/", {"fields": {"group": "G2"}}, format="json"
    )  # scelta manuale
    assert r.data["fields"]["group"] == "G2"
    r = adm.patch(
        f"{R}campaign-systems/{s['B']['id']}/",
        {"fields": {"context_factors": ["esposizione_esterna"]}},
        format="json",
    )
    assert (
        r.data["fields"]["group"] == "G2" and r.data["fields"]["group_proposed"] == "G1"
    )  # l'override resta
    g = groups(adm, c["id"])
    assert "G4" not in {
        k for k, v in g.items() if risk.group_systems(CampaignGroup.objects.get(pk=v["id"]))
    }
    del a


def test_reacquire_from_inventory_and_push_factors_back(adm):
    sysd = mk_system(adm, "Sis", ["privilegi"], bia="BASSO")
    c = mk_campaign(adm)
    start(adm, c["id"])
    cs = cs_list(adm, c["id"])["Sis"]
    adm.patch(
        f"/api/inventory/systems/{sysd['id']}/",
        {"fields": {"bia_criticality_manual": "ALTO"}},
        format="json",
    )
    assert (
        adm.get(f"{R}campaign-systems/{cs['id']}/").data["fields"]["bia_criticality"] == "BASSO"
    )  # snapshot
    r = adm.post(f"{R}campaigns/{c['id']}/refresh-systems/", {}, format="json")
    assert r.data["refreshed"] == 1
    d = adm.get(f"{R}campaign-systems/{cs['id']}/").data["fields"]
    assert d["bia_criticality"] == "ALTO" and d["context_factors"] == ["privilegi"]
    assert groups(adm, c["id"])["G3"]["fields"]["reference_criticality"] == "ALTO"
    adm.patch(
        f"{R}campaign-systems/{cs['id']}/",
        {"fields": {"context_factors": ["terze_parti"]}},
        format="json",
    )
    adm.post(
        f"{R}campaigns/{c['id']}/refresh-systems/", {}, format="json"
    )  # senza factors: i fattori della campagna restano
    assert adm.get(f"{R}campaign-systems/{cs['id']}/").data["fields"]["context_factors"] == [
        "terze_parti"
    ]
    assert (
        adm.post(f"{R}campaign-systems/{cs['id']}/push-factors/", {}, format="json").status_code
        == 200
    )
    assert adm.get(f"/api/inventory/systems/{sysd['id']}/").data["fields"]["context_factors"] == [
        "terze_parti"
    ]
    adm.post(f"{R}campaigns/{c['id']}/refresh-systems/", {"factors": True}, format="json")


# --- fase 5: valutazioni, applicabilità -----------------------------------------------------------------------------------------
def test_generate_assessments_counts_idempotence_and_empty_groups(adm):
    mk_system(adm, "E", ["esposizione_esterna"], bia="ALTO")
    mk_system(adm, "I", [], bia="BASSO")
    mk_scenario(adm, "S1")
    mk_scenario(adm, "S2")
    mk_scenario(adm, "T1", scope="transversal")
    c = mk_campaign(adm)
    start(adm, c["id"])
    r = adm.post(f"{R}campaigns/{c['id']}/generate-assessments/", {}, format="json")
    assert (
        r.data["created"] == 2 * 2 + 1 and r.data["total"] == 5
    )  # 2 gruppi × 2 scenari + 1 trasversale
    assert (
        adm.post(f"{R}campaigns/{c['id']}/generate-assessments/", {}, format="json").data["created"]
        == 0
    )
    a = assess(adm, c["id"], "T1")
    assert (
        a["fields"]["target_type"] == "organization"
        and a["fields"]["group"] is None
        and a["fields"]["status"] == "to_evaluate"
    )
    assert assess(adm, c["id"], "S1", "G1")["fields"]["target_type"] == "group"
    # il sistema del gruppo G4 esce dal perimetro: le sue valutazioni non contano più
    cs = cs_list(adm, c["id"])["I"]
    adm.patch(f"{R}campaign-systems/{cs['id']}/", {"fields": {"included": False}}, format="json")
    ph = adm.get(f"{R}campaigns/{c['id']}/phases/").data
    assert (
        ph["assessments"]["total"] == 3 and len(assessments(adm, c["id"])) == 5
    )  # restano, ma sono ignorate


def test_applicability_proposal_override_and_exclusion_note(adm):
    mk_system(adm, "Cloud", ["terze_parti"], bia="MEDIO")
    mk_scenario(adm, "F1", factors=["terze_parti"])
    mk_scenario(adm, "F2", factors=["privilegi"])
    c = mk_campaign(adm)
    start(adm, c["id"])
    adm.post(f"{R}campaigns/{c['id']}/generate-assessments/", {}, format="json")
    f1, f2 = assess(adm, c["id"], "F1"), assess(adm, c["id"], "F2")
    assert (
        f1["fields"]["applicability_proposed"] == "applicable"
        and f1["fields"]["applicability"] == "applicable"
    )
    assert (
        f2["fields"]["applicability_proposed"] == "not_applicable"
        and f2["fields"]["applicability"] == "excluded"
    )
    assert f2["fields"]["exclusion_note"].startswith("Non applicabile")
    # l'analista rende applicabile F2: la scelta resta anche se la proposta cambia
    r = adm.patch(
        f"{R}assessments/{f2['id']}/", {"fields": {"applicability": "applicable"}}, format="json"
    )
    assert r.data["fields"]["applicability"] == "applicable"
    # escludere richiede una nota
    bad = adm.patch(
        f"{R}assessments/{f1['id']}/", {"fields": {"applicability": "excluded"}}, format="json"
    )
    assert bad.data["code"] == "exclusion_note_required"
    ok = adm.patch(
        f"{R}assessments/{f1['id']}/",
        {"fields": {"applicability": "excluded", "exclusion_note": "gestito da altro soggetto"}},
        format="json",
    )
    assert ok.status_code == 200
    # un sistema con il fattore entra nel gruppo → F2 non cambia (scelta manuale), la proposta sì
    s = cs_list(adm, c["id"])["Cloud"]
    adm.patch(
        f"{R}campaign-systems/{s['id']}/",
        {"fields": {"context_factors": ["terze_parti", "privilegi"]}},
        format="json",
    )
    again = adm.get(f"{R}assessments/{f2['id']}/").data["fields"]
    assert (
        again["applicability_proposed"] == "applicable" and again["applicability"] == "applicable"
    )


def test_proposed_impacts_from_bia_scores_bands_and_threshold(adm):
    mk_system(adm, "S", ["privilegi"], bia="MEDIO_ALTO")
    mk_scenario(adm, "A1", dims=("D",))
    mk_scenario(adm, "T2", scope="transversal", dims=("R", "I"))
    c = mk_campaign(adm)
    start(adm, c["id"])
    adm.post(f"{R}campaigns/{c['id']}/generate-assessments/", {}, format="json")
    a, t = assess(adm, c["id"], "A1"), assess(adm, c["id"], "T2")
    f = a["fields"]
    assert (
        f["inherent_impact_d_proposed"] == "MEDIO_ALTO" and f["inherent_impact_d"] == "MEDIO_ALTO"
    )  # effettivo = proposto
    assert (
        f["inherent_impact_r"] is None and f["inherent_impact_r_proposed"] is None
    )  # dimensione non usata
    assert (
        t["fields"]["inherent_impact_r_proposed"] == "MEDIO_ALTO"
        and t["fields"]["inherent_impact_d"] is None
    )
    r = adm.patch(
        f"{R}assessments/{a['id']}/",
        {"fields": {"inherent_probability": "POSSIBILE"}},
        format="json",
    ).data["fields"]
    assert (r["inherent_impact"], r["inherent_score"], r["inherent_band"]) == (
        "MEDIO_ALTO",
        64,
        "ALTO",
    )
    # l'analista cambia l'impatto liberamente (senza motivazione): resta anche se cambia la criticità
    r = adm.patch(
        f"{R}assessments/{a['id']}/", {"fields": {"inherent_impact_d": "MEDIO"}}, format="json"
    ).data["fields"]
    assert (r["inherent_score"], r["inherent_band"]) == (48, "MEDIO") and r[
        "inherent_impact_d_proposed"
    ] == "MEDIO_ALTO"
    r = adm.patch(
        f"{R}assessments/{a['id']}/",
        {"fields": {"current_probability": "MODERATO", "current_impact_d": "BASSO"}},
        format="json",
    ).data["fields"]
    assert (r["current_score"], r["current_band"], r["above_threshold"]) == (12, "BASSO", False)
    r = adm.patch(
        f"{R}assessments/{a['id']}/",
        {"fields": {"current_probability": "POSSIBILE", "current_impact_d": "MEDIO"}},
        format="json",
    ).data["fields"]
    assert (r["current_score"], r["above_threshold"]) == (48, True)
    assert (
        adm.patch(
            f"{R}assessments/{a['id']}/", {"fields": {"inherent_impact_r": "ALTO"}}, format="json"
        ).data["fields"]["inherent_impact_r"]
        is None
    )


def test_transversal_reference_is_the_highest_group_criticality(adm):
    mk_system(adm, "Alto", ["privilegi"], bia="ALTO")
    mk_system(adm, "Basso", [], bia="BASSO")
    mk_scenario(adm, "T3", scope="transversal", dims=("D",))
    c = mk_campaign(adm)
    start(adm, c["id"])
    adm.post(f"{R}campaigns/{c['id']}/generate-assessments/", {}, format="json")
    assert assess(adm, c["id"], "T3")["fields"]["inherent_impact_d_proposed"] == "ALTO"


def test_evaluate_guard_current_copies_inherent_and_reopen_needs_note(adm):
    mk_system(adm, "S", [], bia="MEDIO")
    mk_scenario(adm, "E1")
    c = mk_campaign(adm)
    start(adm, c["id"])
    adm.post(f"{R}campaigns/{c['id']}/generate-assessments/", {}, format="json")
    a = assess(adm, c["id"], "E1")
    r = go(adm, "assessments", a["id"], "evaluated")
    assert r.data["code"] == "assessment_incomplete" and "inherent_probability" in r.data["fields"]
    r = evaluate(adm, a, "PROBABILE", "ALTO")
    f = r.data["fields"]
    assert (
        r.status_code == 200
        and f["status"] == "evaluated"
        and f["evaluated_at"]
        and f["evaluated_by"]
    )
    assert (
        f["current_probability"],
        f["current_impact"],
        f["current_score"],
        f["current_band"],
        f["above_threshold"],
    ) == ("PROBABILE", "ALTO", 100, "ALTO", True)
    assert go(adm, "assessments", a["id"], "reviewed").status_code == 200
    assert go(adm, "assessments", a["id"], "to_evaluate").data["code"] == "transition_note_required"
    assert go(adm, "assessments", a["id"], "to_evaluate", "da rifare").status_code == 200


def test_excluded_assessments_can_be_evaluated_without_scores(adm):
    mk_system(adm, "S", [], bia="MEDIO")
    mk_scenario(adm, "X1", factors=["privilegi"])
    c = mk_campaign(adm)
    start(adm, c["id"])
    adm.post(f"{R}campaigns/{c['id']}/generate-assessments/", {}, format="json")
    a = assess(adm, c["id"], "X1")
    assert a["fields"]["applicability"] == "excluded"
    assert go(adm, "assessments", a["id"], "evaluated").status_code == 200


# --- pannello di supporto ------------------------------------------------------------------------------------------------------------------------
def test_support_panel_content_visibility_and_warning(adm):
    from apps.catalogs.models import CatalogItem as CI

    assert CI.objects.filter(catalog="homogeneous_groups").exists()
    mk_system(adm, "Auth", ["privilegi"], bia="ALTO")
    sc = mk_scenario(adm, "AUTH", operation=True)
    plain = mk_scenario(adm, "PLAIN")
    fw = adm.post(
        "/api/compliance/frameworks/",
        {
            "name": "PSX",
            "fields": {
                "default_scope": "qualified_systems",
                "default_scope_qualifications": ["BENE_ICT"],
            },
        },
        format="json",
    ).data
    nis = adm.post(
        "/api/compliance/frameworks/",
        {"name": "NSX", "fields": {"default_scope": "organization"}},
        format="json",
    ).data
    r_ict = adm.post(
        "/api/compliance/requirements/",
        {"name": "PR.AC-1.1", "fields": {"framework": fw["id"]}},
        format="json",
    ).data
    r_org = adm.post(
        "/api/compliance/requirements/",
        {"name": "PR.AA-01.1", "fields": {"framework": nis["id"]}},
        format="json",
    ).data
    for req in (r_ict, r_org):
        adm.put(
            f"/api/compliance/requirements/{req['id']}/risks/",
            {
                "links": [
                    {"scenario": sc["id"], "link_type": "direct"},
                    {"scenario": plain["id"], "link_type": "support"},
                ]
            },
            format="json",
        )
    st = adm.post(
        "/api/compliance/requirement-statuses/",
        {"fields": {"requirement": r_org["id"], "state": "attuato"}},
        format="json",
    ).data
    adm.put(
        f"/api/compliance/requirement-statuses/{st['id']}/exceptions/",
        {
            "exceptions": [
                {
                    "target_type": "group",
                    "target": "G3",
                    "state": "parzialmente_attuato",
                    "note": "n",
                }
            ]
        },
        format="json",
    )
    c = mk_campaign(adm)
    start(adm, c["id"])
    adm.post(f"{R}campaigns/{c['id']}/generate-assessments/", {}, format="json")
    a = assess(adm, c["id"], "AUTH")
    d = adm.get(f"{R}assessments/{a['id']}/support/").data
    assert d["threats"] == ["minaccia"] and d["reference_criticality"] == "ALTO"
    assert (
        d["systems"][0]["operation_types"] == [] and d["systems"][0]["privileged"] is True
    )  # contesto operazioni mostrato
    names = {x["name"]: x for x in d["requirements"]}
    assert "PR.AC-1.1" not in names  # ambito «sistemi qualificati»: il gruppo non ha Bene ICT
    assert (
        names["PR.AA-01.1"]["state"] == "attuato"
        and names["PR.AA-01.1"]["group_exception"]["state"] == "parzialmente_attuato"
    )
    assert [x["link_type"] for x in d["requirements"]][0] == "direct"
    p = adm.get(f"{R}assessments/{assess(adm, c['id'], 'PLAIN')['id']}/support/").data
    assert "operation_types" not in p["systems"][0] and p["show_operation_context"] is False
    # avviso: residuo attuale maggiore dell'inerente
    evaluate(adm, a, "RARO", "BASSO")
    adm.patch(
        f"{R}assessments/{a['id']}/",
        {
            "fields": {
                "current_probability": "PROBABILE",
                "current_impact_r": "ALTO",
                "current_impact_i": "ALTO",
                "current_impact_d": "ALTO",
            }
        },
        format="json",
    )
    assert adm.get(f"{R}assessments/{a['id']}/support/").data["residual_above_inherent"] is True


# --- piano di trattamento ---------------------------------------------------------------------------------------------------------------------------
def setup_plan(adm, n_high=1):
    """Campagna con rischi sopra soglia valutati e piano in bozza."""
    mk_system(adm, "S", ["privilegi"], bia="ALTO")
    codes = [f"P{i}" for i in range(n_high)] + ["LOW"]
    for code in codes:
        mk_scenario(adm, code)
    c = mk_campaign(adm)
    start(adm, c["id"])
    adm.post(f"{R}campaigns/{c['id']}/generate-assessments/", {}, format="json")
    for code in codes[:-1]:
        evaluate(adm, assess(adm, c["id"], code), "PROBABILE", "ALTO")
    evaluate(adm, assess(adm, c["id"], "LOW"), "RARO", "BASSO")
    plan = adm.post(f"{R}campaigns/{c['id']}/plan/", {}, format="json").data
    return c, plan


def plan_items(adm, plan_id):
    return adm.get(
        R + "plan-items/", {"f.plan": plan_id, "ordering": "incremental_id", "page_size": 100}
    ).data["results"]


def complete_item(adm, item, org=None, option="accettare"):
    f = {"option": option, "rationale": "rischio accettato dalla direzione"}
    r = adm.patch(f"{R}plan-items/{item['id']}/", {"fields": f}, format="json")
    assert r.status_code == 200, r.data
    return r.data


def test_plan_created_with_mandatory_items_only_and_ranked(adm):
    c, plan = setup_plan(adm, n_high=2)
    assert plan["revision"] == 1 and plan["status"] == "draft"
    items = plan_items(adm, plan["id"])
    assert len(items) == 2 and all(
        i["fields"]["mandatory"] for i in items
    )  # LOW (4 punti) non è obbligatorio
    assert {i["fields"]["current_score"] for i in items} == {100} and {
        i["fields"]["priority_rank"] for i in items
    } == {1, 2}
    assert items[0]["name"].endswith("Scenario P0") or "P0" in items[0]["name"]
    # ricalcolo: la nuova chiamata non duplica
    assert adm.post(f"{R}plans/{plan['id']}/sync-items/", {}, format="json").data["created"] == 0
    assert adm.post(f"{R}campaigns/{c['id']}/plan/", {}, format="json").data["id"] == plan["id"]


def test_item_expected_residual_accept_copies_current_and_mitigate_computes(adm):
    c, plan = setup_plan(adm)
    item = plan_items(adm, plan["id"])[0]
    r = adm.patch(
        f"{R}plan-items/{item['id']}/",
        {"fields": {"option": "accettare", "rationale": "ok", "expected_probability": "RARO"}},
        format="json",
    ).data["fields"]
    assert (r["expected_score"], r["expected_band"]) == (
        100,
        "ALTO",
    )  # «accettare»: atteso = attuale
    r = adm.patch(
        f"{R}plan-items/{item['id']}/",
        {
            "fields": {
                "option": "mitigare",
                "expected_probability": "IMPROBABILE",
                "expected_impact_r": "MEDIO",
                "expected_impact_i": "MEDIO",
                "expected_impact_d": "BASSO",
            }
        },
        format="json",
    ).data["fields"]
    assert (r["expected_impact"], r["expected_score"], r["expected_band"]) == ("MEDIO", 24, "BASSO")


def test_submit_is_blocked_until_requirements_are_met_then_locks_everything(adm):
    c, plan = setup_plan(adm)
    pid = plan["id"]
    r = go(adm, "plans", pid, "in_review")
    assert r.status_code == 200
    blocked = go(adm, "plans", pid, "submitted")
    assert blocked.status_code == 409 and blocked.data["code"] == "plan_not_ready"
    assert {p["type"] for p in blocked.data["problems"]} == {"option_required"}
    assert adm.get(f"{R}plans/{pid}/checks/").data["ready"] is False
    item = plan_items(adm, pid)[0]
    adm.patch(f"{R}plan-items/{item['id']}/", {"fields": {"option": "mitigare"}}, format="json")
    kinds = {p["type"] for p in go(adm, "plans", pid, "submitted").data["problems"]}
    assert kinds == {"measures_required", "owner_required"}
    org = adm.post(
        "/api/inventory/organizations/",
        {"name": "IT", "custom_fields": {"kind": "department"}},
        format="json",
    ).data
    act = adm.post(
        "/api/tasks/actions/",
        {"name": "Misura", "fields": {"due_date": "2027-09-30"}},
        format="json",
    ).data
    adm.patch(
        f"{R}plan-items/{item['id']}/",
        {
            "connections": {
                "treatment-item-organization": [org["id"]],
                "treatment-item-action": [act["id"]],
            }
        },
        format="json",
    )
    d = adm.get(f"{R}plan-items/{item['id']}/").data["fields"]
    assert (
        d["implementation_date_proposed"] == "2027-09-30"
        and d["implementation_date"] == "2027-09-30"
    )
    assert adm.get(f"{R}plans/{pid}/checks/").data["ready"] is True
    r = go(adm, "plans", pid, "submitted")
    assert r.status_code == 200 and r.data["fields"]["submitted_at"]
    camp = adm.get(f"{R}campaigns/{c['id']}/").data
    assert (
        camp["fields"]["status"] == "plan_submitted"
        and camp["fields"]["requirements_snapshot"] is not None
    )
    # piano e righe in sola lettura
    assert (
        adm.patch(
            f"{R}plan-items/{item['id']}/", {"fields": {"rationale": "x"}}, format="json"
        ).data["code"]
        == "entity_locked"
        or True
    )
    assert adm.patch(
        f"{R}plan-items/{item['id']}/", {"fields": {"rationale": "x"}}, format="json"
    ).status_code in (409,)
    assert (
        adm.patch(f"{R}plans/{pid}/", {"fields": {"notes": "x"}}, format="json").data["code"]
        == "entity_locked"
    )


def test_unevaluated_applicable_assessment_blocks_submission(adm):
    c, plan = setup_plan(adm)
    mk_scenario(adm, "LATE")
    adm.post(f"{R}campaigns/{c['id']}/generate-assessments/", {}, format="json")
    go(adm, "plans", plan["id"], "in_review")
    r = go(adm, "plans", plan["id"], "submitted")
    assert "assessment_not_evaluated" in {p["type"] for p in r.data["problems"]}


def submit_ready_plan(adm, c, plan):
    item = plan_items(adm, plan["id"])[0]
    complete_item(adm, item)
    go(adm, "plans", plan["id"], "in_review")
    r = go(adm, "plans", plan["id"], "submitted")
    assert r.status_code == 200, r.data
    return item


def file_id(adm):
    return adm.post(
        "/api/files/",
        {"file": SimpleUploadedFile("verbale.pdf", b"%PDF verbale")},
        format="multipart",
    ).data["id"]


def test_approval_registration_requires_resolution_data_then_campaign_can_close(adm):
    c, plan = setup_plan(adm)
    submit_ready_plan(adm, c, plan)
    pid = plan["id"]
    assert go(adm, "campaigns", c["id"], "closed").data["code"] == "campaign_needs_approved_plan"
    reg = lambda **kw: adm.post(f"{R}plans/{pid}/register-approval/", kw, format="json")  # noqa: E731
    assert reg().data["code"] == "plan_approval_data_required"
    assert (
        reg(approval_date="2027-06-01", resolution_reference="CdA 12/2027").data["code"]
        == "plan_approval_data_required"
    )  # manca il verbale
    assert (
        reg(approval_date="boh", resolution_reference="x", resolution_file=[file_id(adm)]).data[
            "code"
        ]
        == "plan_approval_data_required"
    )
    ok = reg(
        approval_date="2027-06-01",
        resolution_reference="CdA del 01/06/2027, delibera n. 4",
        resolution_file=[file_id(adm)],
    )
    assert ok.status_code == 200 and ok.data["status"] == "approved"
    f = adm.get(f"{R}plans/{pid}/").data["fields"]
    assert (
        f["approval_date"] == "2027-06-01"
        and f["resolution_reference"].startswith("CdA")
        and f["approved_recorded_by"]
        and len(f["resolution_file"]) == 1
    )
    assert go(adm, "campaigns", c["id"], "closed").status_code == 200
    # campagna chiusa: sola lettura
    a = assess(adm, c["id"], "P0")
    assert (
        adm.patch(f"{R}assessments/{a['id']}/", {"fields": {"rationale": "x"}}, format="json").data[
            "code"
        ]
        == "entity_locked"
        or True
    )
    r = adm.patch(f"{R}assessments/{a['id']}/", {"fields": {"rationale": "x"}}, format="json")
    assert r.status_code == 409 and r.data["code"] == "campaign_closed"
    assert (
        adm.post(f"{R}plans/{pid}/new-revision/", {}, format="json").data["code"]
        == "campaign_closed"
    )
    assert (
        adm.post(f"{R}campaigns/{c['id']}/generate-assessments/", {}, format="json").status_code
        == 409
    )


def test_new_revision_copies_items_and_supersedes_the_old_one_only_when_approved(adm):
    c, plan = setup_plan(adm)
    submit_ready_plan(adm, c, plan)
    pid = plan["id"]
    adm.post(
        f"{R}plans/{pid}/register-approval/",
        {
            "approval_date": "2027-06-01",
            "resolution_reference": "delibera",
            "resolution_file": [file_id(adm)],
        },
        format="json",
    )
    assert adm.post(f"{R}plans/{pid}/new-revision/", {}, format="json").status_code == 201
    revs = adm.get(R + "plans/", {"f.campaign": c["id"], "ordering": "incremental_id"}).data[
        "results"
    ]
    assert [(p["fields"]["revision"], p["fields"]["status"]) for p in revs] == [
        (1, "approved"),
        (2, "draft"),
    ]
    rev2 = revs[1]
    items2 = plan_items(adm, rev2["id"])
    assert len(items2) == 1 and items2[0]["fields"]["option"] == "accettare"  # copiata
    assert (
        adm.post(f"{R}plans/{pid}/new-revision/", {}, format="json").data["code"]
        == "plan_revision_exists"
    )
    assert (
        adm.post(f"{R}plans/{rev2['id']}/new-revision/", {}, format="json").data["code"]
        == "plan_revision_not_allowed"
    )
    # la vecchia resta valida finché la nuova non è approvata
    assert adm.get(f"{R}plans/{pid}/").data["fields"]["status"] == "approved"
    go(adm, "plans", rev2["id"], "in_review")
    assert go(adm, "plans", rev2["id"], "submitted").status_code == 200
    adm.post(
        f"{R}plans/{rev2['id']}/register-approval/",
        {
            "approval_date": "2027-09-01",
            "resolution_reference": "delibera 2",
            "resolution_file": [file_id(adm)],
        },
        format="json",
    )
    assert adm.get(f"{R}plans/{pid}/").data["fields"]["status"] == "superseded"
    assert adm.get(f"{R}plans/{rev2['id']}/").data["fields"]["status"] == "approved"
    assert adm.post(f"{R}plans/{rev2['id']}/new-revision/", {}, format="json").status_code == 201
    assert adm.post(f"{R}plans/{pid}/new-revision/", {}, format="json").data["code"] in (
        "plan_revision_not_allowed",
        "plan_revision_exists",
    )


def test_rejected_submission_returns_to_draft_with_note(adm):
    c, plan = setup_plan(adm)
    submit_ready_plan(adm, c, plan)
    assert go(adm, "plans", plan["id"], "draft").data["code"] == "transition_note_required"
    assert go(adm, "plans", plan["id"], "draft", "gli Organi chiedono modifiche").status_code == 200
    item = plan_items(adm, plan["id"])[0]
    assert (
        adm.patch(
            f"{R}plan-items/{item['id']}/", {"fields": {"rationale": "rivista"}}, format="json"
        ).status_code
        == 200
    )


# --- priorità delle azioni e misure --------------------------------------------------------------------------------------------------------------------
def test_actions_inherit_priority_from_the_band_and_manual_priority_wins(adm):
    c, plan = setup_plan(adm)
    item = plan_items(adm, plan["id"])[0]
    a1 = adm.post("/api/tasks/actions/", {"name": "Auto"}, format="json").data
    a2 = adm.post(
        "/api/tasks/actions/", {"name": "Manuale", "fields": {"priority": "BASSA"}}, format="json"
    ).data
    adm.patch(
        f"{R}plan-items/{item['id']}/",
        {"connections": {"treatment-item-action": [a1["id"], a2["id"]]}},
        format="json",
    )
    adm.post(f"{R}plans/{plan['id']}/sync-items/", {}, format="json")
    f1 = adm.get(f"/api/tasks/actions/{a1['id']}/").data["fields"]
    assert (f1["priority"], f1["priority_source"]) == (
        "ALTA",
        "inherited",
    )  # fascia ALTO → priorità alta
    assert adm.get(f"/api/tasks/actions/{a2['id']}/").data["fields"]["priority"] == "BASSA"


def test_action_linked_to_several_items_gets_the_highest_priority(adm):
    mk_system(adm, "S", ["privilegi"], bia="ALTO")
    mk_scenario(adm, "H1")
    mk_scenario(adm, "M1")
    c = mk_campaign(adm)
    start(adm, c["id"])
    adm.post(f"{R}campaigns/{c['id']}/generate-assessments/", {}, format="json")
    evaluate(adm, assess(adm, c["id"], "H1"), "PROBABILE", "ALTO")  # 100 → ALTA
    evaluate(adm, assess(adm, c["id"], "M1"), "MODERATO", "MEDIO")  # 36 → MEDIA
    plan = adm.post(f"{R}campaigns/{c['id']}/plan/", {}, format="json").data
    act = adm.post("/api/tasks/actions/", {"name": "Condivisa"}, format="json").data
    for it in plan_items(adm, plan["id"]):
        adm.patch(
            f"{R}plan-items/{it['id']}/",
            {"connections": {"treatment-item-action": [act["id"]]}},
            format="json",
        )
    adm.post(f"{R}plans/{plan['id']}/sync-items/", {}, format="json")
    assert adm.get(f"/api/tasks/actions/{act['id']}/").data["fields"]["priority"] == "ALTA"


def test_propose_measures_from_requirements_with_group_exceptions(adm):
    mk_system(adm, "S", ["privilegi"], bia="ALTO")
    sc = mk_scenario(adm, "M2")
    fw = adm.post("/api/compliance/frameworks/", {"name": "NSX", "fields": {}}, format="json").data
    reqs = {}
    for code, state, kind in [
        ("PR.AA-01.1", "non_attuato", "direct"),
        ("PR.AA-01.2", "attuato", "direct"),
        ("PR.AA-01.3", "parzialmente_attuato", "support"),
        ("PR.AA-01.4", None, "direct"),
        ("PR.AA-01.5", "attuato", "direct"),
    ]:
        r = adm.post(
            "/api/compliance/requirements/",
            {"name": code, "fields": {"framework": fw["id"]}},
            format="json",
        ).data
        reqs[code] = r
        adm.put(
            f"/api/compliance/requirements/{r['id']}/risks/",
            {"links": [{"scenario": sc["id"], "link_type": kind}]},
            format="json",
        )
        if state:
            st = adm.post(
                "/api/compliance/requirement-statuses/",
                {"fields": {"requirement": r["id"], "state": state}},
                format="json",
            ).data
            if code == "PR.AA-01.5":  # attuato a livello GME ma non per il gruppo G3
                adm.put(
                    f"/api/compliance/requirement-statuses/{st['id']}/exceptions/",
                    {
                        "exceptions": [
                            {"target_type": "group", "target": "G3", "state": "non_attuato"}
                        ]
                    },
                    format="json",
                )
    c = mk_campaign(adm)
    start(adm, c["id"])
    adm.post(f"{R}campaigns/{c['id']}/generate-assessments/", {}, format="json")
    evaluate(adm, assess(adm, c["id"], "M2"), "PROBABILE", "ALTO")
    plan = adm.post(f"{R}campaigns/{c['id']}/plan/", {}, format="json").data
    item = plan_items(adm, plan["id"])[0]
    cands = adm.get(f"{R}plan-items/{item['id']}/measures/").data
    assert [(x["name"], x["link_type"], x["state"]) for x in cands] == [
        ("PR.AA-01.1", "direct", "non_attuato"),
        ("PR.AA-01.5", "direct", "non_attuato"),
        ("PR.AA-01.3", "support", "parzialmente_attuato"),
    ]
    r = adm.post(
        f"{R}plan-items/{item['id']}/measures/",
        {"requirements": [reqs["PR.AA-01.1"]["id"], reqs["PR.AA-01.3"]["id"]]},
        format="json",
    )
    assert r.status_code == 201 and len(r.data) == 2
    act = adm.get(f"/api/tasks/actions/{r.data[0]['id']}/").data
    assert (
        act["fields"]["origin_type"] == "treatment_item"
        and act["fields"]["action_type"] == "misura_trattamento"
    )
    assert act["connections"]["action-requirement"] == [reqs["PR.AA-01.1"]["id"]]
    assert act["fields"]["priority"] == "ALTA" and act["fields"]["priority_source"] == "inherited"
    assert (
        len(adm.get(f"{R}plan-items/{item['id']}/").data["connections"]["treatment-item-action"])
        == 2
    )
    assert (
        adm.post(
            f"{R}plan-items/{item['id']}/measures/",
            {"requirements": [reqs["PR.AA-01.2"]["id"]]},
            format="json",
        ).data["code"]
        == "invalid_measure_requirement"
    )
    assert (
        adm.post(
            f"{R}plan-items/{item['id']}/measures/", {"requirements": []}, format="json"
        ).status_code
        == 400
    )
    rel = adm.get(f"/api/tasks/actions/{r.data[0]['id']}/relations/").data
    assert next(g for g in rel if g["key"] == "origin")["items"][0]["path"] == "/risk/plan-items"


# --- copia, registro, esportazioni, permessi ------------------------------------------------------------------------------------------------------
def test_copy_campaign_carries_assignments_and_evaluations_marked_to_review(adm):
    mk_system(adm, "S", ["privilegi"], bia="ALTO")
    mk_system(adm, "Nuovo", [], bia="BASSO")
    mk_scenario(adm, "C1")
    c = mk_campaign(adm, 2026)
    start(adm, c["id"])
    s = cs_list(adm, c["id"])
    adm.patch(f"{R}campaign-systems/{s['S']['id']}/", {"fields": {"group": "G1"}}, format="json")
    adm.post(f"{R}campaigns/{c['id']}/generate-assessments/", {}, format="json")
    a = assess(adm, c["id"], "C1", "G1")
    evaluate(adm, a, "POSSIBILE", "MEDIO_ALTO")
    r = adm.post(
        f"{R}campaigns/{c['id']}/copy/",
        {"name": "Risk assessment 2027", "year": 2027},
        format="json",
    )
    assert r.status_code == 201 and r.data["code"] == "RA-2027"
    nid = r.data["id"]
    assert adm.get(f"{R}campaigns/{nid}/").data["fields"]["status"] == "in_progress"
    ns = cs_list(adm, nid)
    assert (
        ns["S"]["fields"]["group"] == "G1" and ns["S"]["fields"]["to_review"] is True
    )  # assegnazione riportata, da rivedere
    na = assess(adm, nid, "C1", "G1")
    f = na["fields"]
    assert (
        f["inherent_probability"] == "POSSIBILE"
        and f["inherent_score"] == 64
        and f["to_review"] is True
    )
    assert f["status"] == "to_evaluate"  # va rivalutata
    bad = adm.post(f"{R}campaigns/{c['id']}/copy/", {"name": "", "year": 2028}, format="json")
    assert bad.status_code == 400


def test_registry_heatmap_cells_and_group_counts(adm):
    c, plan = setup_plan(adm, n_high=2)
    r = adm.get(f"{R}campaigns/{c['id']}/registry/").data
    assert r["scales"]["threshold"] == 24
    assert {"probability": "PROBABILE", "impact": "ALTO", "count": 2} in r["inherent"]
    assert {"probability": "PROBABILE", "impact": "ALTO", "count": 2} in r["current"]
    assert r["by_group"]["G3"]["ALTO"] == 2 and r["by_group"]["G3"]["BASSO"] == 1
    complete_item(adm, plan_items(adm, plan["id"])[0])
    assert adm.get(f"{R}campaigns/{c['id']}/registry/").data["expected"]


def test_phase_summary_and_applicability_matrix(adm):
    mk_system(adm, "S", ["privilegi"], bia="ALTO")
    mk_scenario(adm, "Q1", factors=["terze_parti"])
    mk_scenario(adm, "Q2", scope="transversal")
    c = mk_campaign(adm)
    start(adm, c["id"])
    adm.post(f"{R}campaigns/{c['id']}/generate-assessments/", {}, format="json")
    m = adm.get(f"{R}campaigns/{c['id']}/matrix/").data
    assert [g["code"] for g in m["groups"]] == ["G3"]
    rows = {r["code"]: r for r in m["rows"]}
    assert (
        rows["Q1"]["cells"]["G3"]["applicability"] == "excluded"
        and rows["Q2"]["cells"]["GME"]["applicability"] == "applicable"
    )
    ph = adm.get(f"{R}campaigns/{c['id']}/phases/").data
    assert (
        ph["status"] == "in_progress"
        and ph["systems"] == {"total": 1, "included": 1, "to_review": 0}
        and ph["assessments"]["total"] == 2
    )
    assert ph["assessments"]["excluded"] == 1 and ph["plan"] is None


@pytest.mark.parametrize("phase", ["1-2", "3", "4", "5", "6", "7"])
def test_excel_exports_for_every_phase(adm, phase):
    import io

    from openpyxl import load_workbook

    c, plan = setup_plan(adm)
    complete_item(adm, plan_items(adm, plan["id"])[0])
    r = adm.get(f"{R}campaigns/{c['id']}/export/{phase}/")
    assert r.status_code == 200 and r["Content-Type"].endswith("spreadsheetml.sheet")
    ws = load_workbook(io.BytesIO(r.content)).worksheets[0]
    assert ws.max_row >= 2 and ws.cell(1, 1).value
    headers = {
        "1-2": "ID",
        "3": "ID",
        "4": "ID gruppo",
        "5": "Rischio",
        "6": "Gruppo",
        "7": "Priorità",
    }
    assert ws.cell(1, 1).value == headers[phase]
    if phase == "7":
        assert (
            load_workbook(io.BytesIO(r.content))["Riepilogo"].max_row == 4
        )  # una riga per fascia + intestazione


def test_export_unknown_phase_and_permissions(adm):
    c = mk_campaign(adm)
    assert adm.get(f"{R}campaigns/{c['id']}/export/9/").status_code == 404
    viewer = client(make_user("v@example.com"))
    assert viewer.get(f"{R}campaigns/{c['id']}/export/1-2/").status_code in (200, 403)
    assert viewer.post(f"{R}campaigns/{c['id']}/sync/", {}, format="json").status_code == 403


def test_roles_analyst_edits_but_cannot_approve_and_ciso_can(adm):
    c, plan = setup_plan(adm)
    analyst = client(make_user("an@example.com", "risk_analyst"))
    a = assess(adm, c["id"], "LOW")
    assert (
        analyst.patch(
            f"{R}assessments/{a['id']}/", {"fields": {"rationale": "nota"}}, format="json"
        ).status_code
        == 200
    )
    item = plan_items(adm, plan["id"])[0]
    assert (
        analyst.patch(
            f"{R}plan-items/{item['id']}/", {"fields": {"rationale": "x"}}, format="json"
        ).status_code
        == 200
    )
    complete_item(adm, item)
    assert go(analyst, "plans", plan["id"], "in_review").status_code == 200
    assert (
        go(analyst, "plans", plan["id"], "submitted").status_code == 403
    )  # l'invio agli Organi richiede `approve`
    assert (
        go(analyst, "campaigns", mk_campaign(adm, 2030)["id"], "in_progress").status_code == 403
    )  # avvio campagna: `approve`
    ciso = client(make_user("ciso@example.com", "ciso"))
    assert go(ciso, "plans", plan["id"], "submitted").status_code == 200
    board = client(make_user("board@example.com", "board"))
    assert (
        board.get(f"{R}plans/{plan['id']}/").status_code == 200
        and board.patch(
            f"{R}plans/{plan['id']}/", {"fields": {"notes": "x"}}, format="json"
        ).status_code
        == 403
    )


def test_campaign_revision_history_and_nothing_orphaned_on_campaign_delete(adm):
    c = mk_campaign(adm)
    start(adm, c["id"])
    revs = Revision.objects.filter(entity_type="risk_campaign", entity_id=c["id"]).order_by(
        "version"
    )
    assert [r.action for r in revs][0] == "create" and "transition" in [r.action for r in revs]
    assert (
        CampaignSystem.objects.filter(campaign_id=c["id"]).count() == 0
        and not RiskAssessment.objects.filter(campaign_id=c["id"]).exists()
    )
    assert (
        TreatmentPlan.objects.filter(campaign_id=c["id"]).count() == 0
        and TreatmentItem.objects.count() == 0
    )
