"""4.2b — campagne BIA: schede, tabella d'impatto, chiusura, esito per sistema, export, coerenza, dipendenze (§12.3–12.8)."""

from datetime import datetime, timedelta
from io import BytesIO

import pytest
from openpyxl import load_workbook

from apps.bcm import calculations as calc
from apps.bcm import campaigns
from apps.bcm.models import BiaCampaign, BiaRecord
from apps.catalogs import services as catalog_services
from apps.catalogs.registry import get_catalog
from apps.entities.connections import REV
from apps.notifications.models import Notification
from tests.conftest import make_user
from tests.supply_helpers import client

pytestmark = pytest.mark.django_db
ACT = "/api/inventory/activities/"
SYS = "/api/inventory/systems/"
ORG = "/api/inventory/organizations/"
CAMP = "/api/bcm/campaigns/"
REC = "/api/bcm/records/"
B = [
    {"code": "F1", "from": 0, "to": 45},
    {"code": "F2", "from": 46, "to": 90},
    {"code": "F3", "from": 91, "to": 150},
    {"code": "F4", "from": 151, "to": 1440},
    {"code": "F5", "from": 1441, "to": None},
]
S = ["BASSO", "MEDIO_BASSO", "MEDIO", "MEDIO_ALTO", "ALTO"]


# --- calcoli puri (casi della procedura, §12.5) ------------------------------------------------------------------------------
def test_impact_proposal_matches_the_procedure_cases():
    assert list(calc.impact_proposal(240, B, S).values()) == [
        "MEDIO_BASSO",
        "MEDIO",
        "MEDIO_ALTO",
        "ALTO",
        "ALTO",
    ]
    assert set(calc.impact_proposal(30, B, S).values()) == {"ALTO"}
    assert list(calc.impact_proposal(60, B, S).values()) == [
        "MEDIO_ALTO",
        "ALTO",
        "ALTO",
        "ALTO",
        "ALTO",
    ]
    assert (
        calc.impact_proposal(10**6, B, S)["F5"] == "ALTO"
        and calc.impact_proposal(None, B, S) is None
    )
    # mai sotto Basso: RTO oltre 24 h → k = ultima fascia
    assert list(calc.impact_proposal(5000, B, S).values()) == S


def table(*levels):
    return dict(zip(["F1", "F2", "F3", "F4", "F5"], levels, strict=True))


def test_impact_table_edit_rules():
    ok = table(
        "MEDIO_ALTO", "MEDIO_ALTO", "MEDIO_ALTO", "ALTO", "ALTO"
    )  # 4 h con prima fascia aumentata
    assert calc.impact_errors(ok, 240, B, S) == []
    assert calc.impact_errors(calc.impact_proposal(240, B, S), 240, B, S) == []
    first_high = table("ALTO", "ALTO", "ALTO", "ALTO", "ALTO")
    assert {e["code"] for e in calc.impact_errors(first_high, 240, B, S)} == {
        "above_max"
    }  # oltre Medio-alto sulle fasce prima di k
    lowered = table("BASSO", "MEDIO", "MEDIO_ALTO", "ALTO", "ALTO")
    assert [e["code"] for e in calc.impact_errors(lowered, 240, B, S)] == ["below_proposal"]
    decreasing = table("MEDIO_ALTO", "MEDIO", "MEDIO_ALTO", "ALTO", "ALTO")
    assert {e["code"] for e in calc.impact_errors(decreasing, 240, B, S)} >= {"not_monotonic"}
    unlocked = table("MEDIO_BASSO", "MEDIO", "MEDIO_ALTO", "MEDIO_ALTO", "ALTO")
    assert [e["code"] for e in calc.impact_errors(unlocked, 240, B, S)] == ["locked_high"]
    assert calc.impact_errors({}, 240, B, S)[0]["code"] == "missing"
    assert calc.impact_errors(ok, None, B, S) == [{"code": "rto_required"}]


def test_changing_the_rto_keeps_valid_manual_increases_and_warns_on_the_others():
    manual = table(
        "MEDIO_ALTO", "MEDIO_ALTO", "MEDIO_ALTO", "ALTO", "ALTO"
    )  # 4 h + aumenti manuali
    kept, warn = calc.adapt_impact_table(manual, 240, 240, B, S)
    assert kept == manual and warn == []
    # RTO 2 h (k=2): F1 resta aumentato, F2 resta aumentato, F3 diventa Alto
    new, warn = calc.adapt_impact_table(manual, 240, 120, B, S)
    assert new == table("MEDIO_ALTO", "MEDIO_ALTO", "ALTO", "ALTO", "ALTO") and warn == []
    # RTO 30 min (tutto Alto): gli aumenti non hanno più senso → avviso
    new, warn = calc.adapt_impact_table(manual, 240, 30, B, S)
    assert set(new.values()) == {"ALTO"} and set(warn) == {"F1", "F2"}
    # nessuna modifica manuale: segue la proposta
    plain = calc.impact_proposal(240, B, S)
    assert calc.adapt_impact_table(plain, 240, 600, B, S)[0] == calc.impact_proposal(600, B, S)
    assert calc.adapt_impact_table(None, None, 60, B, S)[0] == calc.impact_proposal(60, B, S)


def w(**kw):
    return {
        "label": "Chiusura mercato",
        "weekdays": [0, 1, 2, 3, 4],
        "time_from": "08:00",
        "time_to": "12:00",
        "rto": 30,
        "rto_rationale": "x",
        **kw,
    }


def test_window_validation_and_coverage_across_midnight():
    assert calc.window_errors(w()) == []
    assert set(
        calc.window_errors(w(label="", weekdays=[], time_to="08:00", rto=0, date_from="2027-01-01"))
    ) == {"label", "weekdays", "times", "dates", "rto"}
    assert calc.window_errors(w(time_from="25:00")) == ["times"]
    mon_10 = datetime(2027, 3, 1, 10, 0)  # lunedì
    assert mon_10.weekday() == 0 and calc.window_covers(w(), mon_10)
    assert not calc.window_covers(w(), datetime(2027, 3, 6, 10, 0))  # sabato
    assert calc.window_covers(w(), datetime(2027, 3, 1, 12, 0)) and not calc.window_covers(
        w(), datetime(2027, 3, 1, 12, 1)
    )
    night = w(
        weekdays=[4], time_from="22:00", time_to="06:00"
    )  # venerdì sera: il giorno è quello di inizio
    assert calc.window_covers(night, datetime(2027, 3, 5, 23, 30))  # ven 23:30
    assert calc.window_covers(
        night, datetime(2027, 3, 6, 5, 0)
    )  # sab 05:00, appartiene alla fascia di venerdì
    assert not calc.window_covers(night, datetime(2027, 3, 6, 23, 30))  # sab sera: no
    assert not calc.window_covers(
        night, datetime(2027, 3, 5, 5, 0)
    )  # ven mattina: la fascia di giovedì non è prevista
    season = w(date_from="2027-06-01", date_to="2027-06-30")
    assert not calc.window_covers(season, mon_10) and calc.window_covers(
        season, datetime(2027, 6, 7, 9, 0)
    )


def test_reference_rto():
    assert calc.reference_rto(True, 90, [w(rto=10)]) == 90
    assert calc.reference_rto(False, 90, [w(rto=30), w(rto=15)]) == 15
    assert calc.reference_rto(False, None, []) is None


# --- scenario -----------------------------------------------------------------------------------------------------------------
@pytest.fixture
def adm(admin_user):
    return client(admin_user)


def mk_org(adm, name):
    r = adm.post(ORG, {"name": name, "custom_fields": {"kind": "department"}}, format="json")
    assert r.status_code == 201, r.data
    return r.data["id"]


def mk_act(adm, name, parent=None, **f):
    body = {"name": name, "fields": f}
    if parent:
        body["connections"] = {f"process-children{REV}": [parent]}
    r = adm.post(ACT, body, format="json")
    assert r.status_code == 201, r.data
    return r.data["id"]


def mk_sys(adm, name, procs=(), **f):
    r = adm.post(
        SYS,
        {
            "name": name,
            "fields": {"system_type": "SOFTWARE", **f},
            "connections": {"system-process": list(procs)},
        },
        format="json",
    )
    assert r.status_code == 201, r.data
    return r.data["id"]


def mk_campaign(adm, coordinator, year=2027, **f):
    r = adm.post(
        CAMP,
        {
            "fields": {
                "year": year,
                "coordinator": str(coordinator.pk),
                "due_date": "2027-12-31",
                **f,
            }
        },
        format="json",
    )
    assert r.status_code == 201, r.data
    return r.data


def tr(c, base, pk, to, note="", expect=200):
    r = c.post(f"/api/bcm/{base}/{pk}/transition/", {"to": to, "note": note}, format="json")
    assert r.status_code == expect, r.data
    return r


def records_of(c):
    return {
        r.activity.name: r
        for r in BiaRecord.objects.filter(campaign_id=c["id"]).select_related("activity")
    }


GOOD = {
    "sl_homogeneous": True,
    "rto_single": 120,
    "rpo": 15,
    "nis_macro_areas": [{"macro_area": "ENERGIA", "category": None}],
}


def fill(adm, rec, **extra):
    r = adm.patch(f"{REC}{rec.pk}/", {"fields": {**GOOD, **extra}}, format="json")
    assert r.status_code == 200, r.data
    return r


@pytest.fixture
def world(adm, admin_user):
    catalog_services.create_item(
        get_catalog("nis_macro_areas"),
        None,
        code="ENERGIA",
        labels={"it": "Energia"},
        data={"relevance_category": "MEDIO"},
    )
    ua, ub = mk_org(adm, "Direzione A"), mk_org(adm, "Direzione B")
    coord = make_user("coord@example.com", "ciso")
    root = mk_act(adm, "Mercato", owner_unit=ua)
    l1 = mk_act(adm, "Offerte", root, owner_unit=ua)
    l2 = mk_act(adm, "Regolamento", root, owner_unit=ub)
    retired = mk_act(adm, "Dismessa", status="dismessa", owner_unit=ua)
    s_root = mk_sys(adm, "Su nodo", procs=[root])
    s1 = mk_sys(adm, "Piattaforma", procs=[l1, l2])
    return {
        "ua": ua,
        "ub": ub,
        "coord": coord,
        "root": root,
        "l1": l1,
        "l2": l2,
        "retired": retired,
        "s_root": s_root,
        "s1": s1,
    }


def started(adm, world):
    c = mk_campaign(adm, world["coord"])
    tr(client(world["coord"]), "campaigns", c["id"], "in_progress")
    return c


# --- campagna: creazione e avvio ----------------------------------------------------------------------------------------------
def test_campaign_code_start_rules_and_perimeter(adm, world):
    c = mk_campaign(adm, world["coord"])
    assert (
        c["fields"]["code"] == "BIA-2027"
        and c["fields"]["status"] == "draft"
        and c["name"] == "BIA-2027"
    )
    assert mk_campaign(adm, world["coord"])["fields"]["code"] == "BIA-2027-2"
    nocoord = adm.post(CAMP, {"fields": {"year": 2028}}, format="json").data
    assert (
        tr(adm, "campaigns", nocoord["id"], "in_progress", expect=400).data["code"]
        == "bia_coordinator_required"
    )
    assert (
        adm.post(
            CAMP,
            {"fields": {"year": 2028, "start_date": "2028-02-01", "due_date": "2028-01-01"}},
            format="json",
        ).data["code"]
        == "bia_dates_invalid"
    )
    tr(client(world["coord"]), "campaigns", c["id"], "in_progress")
    assert (
        tr(adm, "campaigns", nocoord["id"], "in_progress", expect=409).data["code"]
        == "bia_campaign_already_open"
    )
    recs = records_of(c)
    assert set(recs) == {"Offerte", "Regolamento"}  # solo foglie attive; il nodo e la dismessa no
    assert all(r.status == "to_fill" and r.rto_reference is None for r in recs.values())
    assert len(BiaCampaign.objects.get(pk=c["id"]).perimeter) == 2
    # i sistemi collegati all'attività sono precompilati e quelli collegati al livello superiore suggeriti
    sug = adm.get(f"{REC}{recs['Offerte'].pk}/system-suggestions/").data["results"]
    assert {x["name"] for x in sug} == {"Piattaforma", "Su nodo"}
    got = adm.get(f"{REC}{recs['Offerte'].pk}/").data["connections"]["bia-record-system"]
    assert len(got) == 2
    assert (
        Notification.objects.filter(kind="assignment").count() == 0
    )  # nessun owner impostato sulle attività del test


def test_only_the_coordinator_role_approves_campaign_transitions(adm, world):
    c = mk_campaign(adm, world["coord"])
    analyst = client(make_user("an@example.com", "risk_analyst"))
    tr(analyst, "campaigns", c["id"], "in_progress", expect=403)
    assert client(make_user("v@example.com", "viewer")).post(
        f"{CAMP}{c['id']}/transition/", {"to": "in_progress"}, format="json"
    ).status_code in (403, 404)


# --- scheda: compilazione, convalida, ambito per area ---------------------------------------------------------------------------
def test_record_editing_recompute_and_validation_guard(adm, world):
    c = started(adm, world)
    rec = records_of(c)["Offerte"]
    r = fill(adm, rec)
    d = r.data["fields"]
    assert (
        d["rto_reference"] == 120 and d["status"] == "filling"
    )  # la prima modifica porta in compilazione
    assert list(d["impact_table_proposed"].values()) == [
        "MEDIO",
        "MEDIO_ALTO",
        "ALTO",
        "ALTO",
        "ALTO",
    ]
    assert d["impact_table"] == d["impact_table_proposed"]
    # SL non omogenei: RTO di riferimento = minimo delle fasce, RTO unico azzerato
    r = adm.patch(
        f"{REC}{rec.pk}/",
        {
            "fields": {
                "sl_homogeneous": False,
                "critical_windows": [
                    w(rto=40),
                    w(label="Sera", rto=25, time_from="18:00", time_to="20:00"),
                ],
                "rto_outside": 240,
            }
        },
        format="json",
    )
    f = r.data["fields"]
    assert (
        f["rto_reference"] == 25
        and f["rto_single"] is None
        and set(f["impact_table"].values()) == {"ALTO"}
    )
    # sl omogenei di nuovo: fasce e RTO fuori fascia sono ignorati
    f = adm.patch(
        f"{REC}{rec.pk}/", {"fields": {"sl_homogeneous": True, "rto_single": 120}}, format="json"
    ).data["fields"]
    assert f["critical_windows"] == [] and f["rto_outside"] is None and f["rto_reference"] == 120
    # RPO minimo 5 minuti, fasce strutturalmente valide
    assert adm.patch(f"{REC}{rec.pk}/", {"fields": {"rpo": 2}}, format="json").status_code == 400
    bad = adm.patch(
        f"{REC}{rec.pk}/",
        {"fields": {"sl_homogeneous": False, "critical_windows": [w(weekdays=[])]}},
        format="json",
    )
    assert bad.status_code == 400 and bad.data["code"] == "bia_window_invalid"
    # convalida: area responsabile obbligatoria; tutti i requisiti della procedura
    rec.refresh_from_db()
    BiaRecord.objects.filter(pk=rec.pk).update(owner_unit=None)
    v = tr(adm, "records", rec.pk, "validated", expect=409)
    assert (
        v.data["code"] == "bia_record_invalid"
        and {"code": "owner_unit_required"} in v.data["errors"]
    )
    BiaRecord.objects.filter(pk=rec.pk).update(
        owner_unit_id=world["ua"], rpo=None, nis_macro_areas=[]
    )
    codes = {e["code"] for e in tr(adm, "records", rec.pk, "validated", expect=409).data["errors"]}
    assert codes == {"rpo_required", "macro_area_required"}


def test_non_homogeneous_record_needs_windows_rationale_and_outside_rto(adm, world):
    c = started(adm, world)
    rec = records_of(c)["Offerte"]
    fill(adm, rec, sl_homogeneous=False, critical_windows=[w(rto_rationale="")], rto_outside=None)
    codes = [e["code"] for e in tr(adm, "records", rec.pk, "validated", expect=409).data["errors"]]
    assert "rto_rationale_required" in codes and "rto_outside_required" in codes
    fill(adm, rec, sl_homogeneous=False, critical_windows=[w()], rto_outside=240)
    assert tr(adm, "records", rec.pk, "validated").data["fields"]["status"] == "validated"


def test_macro_area_is_required_only_when_the_catalog_has_values(adm, world):
    from apps.catalogs.models import CatalogItem

    c = started(adm, world)
    rec = records_of(c)["Offerte"]
    fill(adm, rec, nis_macro_areas=[])
    assert "macro_area_required" in [
        e["code"] for e in tr(adm, "records", rec.pk, "validated", expect=409).data["errors"]
    ]
    CatalogItem.objects.filter(catalog="nis_macro_areas").update(
        is_active=False
    )  # catalogo vuoto (§20.1)
    assert tr(adm, "records", rec.pk, "validated").status_code == 200


def test_validated_record_is_locked_and_only_the_coordinator_reopens_it(adm, world):
    c = started(adm, world)
    rec = records_of(c)["Offerte"]
    fill(adm, rec)
    tr(adm, "records", rec.pk, "validated")
    r = adm.patch(f"{REC}{rec.pk}/", {"fields": {"rpo": 30}}, format="json")
    assert r.status_code == 409 and r.data["code"] == "entity_locked"
    area_owner = client(make_user("o@example.com", "owner"))
    assert area_owner.post(
        f"{REC}{rec.pk}/transition/", {"to": "filling", "note": "x"}, format="json"
    ).status_code in (403, 404)
    assert (
        tr(client(world["coord"]), "records", rec.pk, "filling", expect=400).data["code"]
        == "transition_note_required"
    )
    tr(client(world["coord"]), "records", rec.pk, "filling", note="rivedere l'RPO")
    assert adm.patch(f"{REC}{rec.pk}/", {"fields": {"rpo": 30}}, format="json").status_code == 200


def test_area_owner_validates_only_the_records_of_their_own_area(adm, world):
    owner = make_user("o@example.com", "owner")
    p = adm.post(
        "/api/inventory/people/",
        {
            "name": "Resp A",
            "fields": {"email": owner.email, "user": str(owner.pk)},
            "connections": {"person-organization": [world["ua"]]},
        },
        format="json",
    )
    assert p.status_code == 201, p.data
    c = started(adm, world)
    recs = records_of(c)
    mine, other = recs["Offerte"], recs["Regolamento"]  # area A e area B
    oc = client(owner)
    assert oc.get(f"{REC}{other.pk}/").status_code == 200  # lettura generale
    assert oc.patch(f"{REC}{other.pk}/", {"fields": GOOD}, format="json").status_code in (403, 404)
    assert oc.patch(f"{REC}{mine.pk}/", {"fields": GOOD}, format="json").status_code == 200
    assert (
        oc.post(f"{REC}{mine.pk}/transition/", {"to": "validated"}, format="json").status_code
        == 200
    )
    fill(adm, other)
    assert oc.post(
        f"{REC}{other.pk}/transition/", {"to": "validated"}, format="json"
    ).status_code in (403, 404)


# --- aggiunta di attività e gerarchia durante la campagna -------------------------------------------------------------------------
def test_new_leaves_join_the_campaign_and_a_leaf_that_becomes_a_node_keeps_a_historical_record(
    adm, world
):
    c = started(adm, world)
    recs = records_of(c)
    fill(adm, recs["Offerte"], rto_single=90)
    # nuova foglia creata altrove durante la campagna: entra da sola
    new = mk_act(adm, "Nuova", owner_unit=world["ua"])
    assert "Nuova" in records_of(c)
    # dalla pagina della campagna: crea attività sotto un padre
    r = adm.post(
        f"{CAMP}{c['id']}/activities/",
        {"name": "Dalla campagna", "owner_unit": world["ub"]},
        format="json",
    )
    assert r.status_code == 201 and r.data["record"]
    # l'attività «Offerte» (foglia con scheda) riceve un figlio: scheda storica + scheda del figlio precompilata dal padre
    kid = mk_act(adm, "Offerte intraday", world["l1"], owner_unit=world["ua"])
    after = records_of(c)
    assert after["Offerte"].superseded is True
    assert (
        after["Offerte intraday"].rto_single == 90 and after["Offerte intraday"].superseded is False
    )
    assert (
        adm.patch(
            f"{REC}{after['Offerte'].pk}/", {"fields": {"rpo": 20}}, format="json"
        ).status_code
        == 409
    )
    prog = adm.get(f"{CAMP}{c['id']}/overview/").data
    assert (
        prog["totals"]["total"] == 4 and kid
    )  # Regolamento, Nuova, Dalla campagna, Offerte intraday
    # un'attività dismessa esce dal perimetro
    adm.patch(f"{ACT}{new}/", {"fields": {"status": "dismessa"}}, format="json")
    assert records_of(c)["Nuova"].superseded is True and new


def test_activities_with_bia_records_cannot_be_deleted(adm, world):
    started(adm, world)
    r = adm.delete(f"{ACT}{world['l1']}/")
    assert r.status_code == 409 and r.data["code"] == "activity_has_bia_records"


# --- chiusura --------------------------------------------------------------------------------------------------------------
def complete(adm, c, **per_activity):
    for name, rec in records_of(c).items():
        if rec.superseded:
            continue
        fill(adm, rec, **per_activity.get(name, {}))
        tr(adm, "records", rec.pk, "validated")


def test_closing_needs_every_record_validated_then_writes_everything(adm, world):
    c = started(adm, world)
    recs = records_of(c)
    fill(adm, recs["Offerte"], rto_single=45)  # fascia 0–45: Alto
    tr(adm, "records", recs["Offerte"].pk, "validated")
    r = tr(client(world["coord"]), "campaigns", c["id"], "closed", expect=409)
    assert r.data["code"] == "bia_records_pending" and r.data["count"] == 1
    # le schede dei sistemi cambiano: «Regolamento» non ha più il sistema, «Offerte» ne aggiunge uno
    adm.patch(
        f"{REC}{recs['Regolamento'].pk}/",
        {"connections": {"bia-record-system": [world["s1"]]}},
        format="json",
    )
    fill(adm, recs["Regolamento"], rto_single=600, specific_regulations=[])
    tr(adm, "records", recs["Regolamento"].pk, "validated")
    tr(client(world["coord"]), "campaigns", c["id"], "closed")
    assert adm.get(f"{CAMP}{c['id']}/").data["fields"]["status"] == "closed"
    # valori scritti sulle attività, con l'origine
    a1 = adm.get(f"{ACT}{world['l1']}/").data["fields"]
    assert (
        a1["rto_reference"] == 45
        and a1["rpo"] == 15
        and a1["bia_source"]["code"] == "BIA-2027"
        and a1["own_criticality"] == "ALTO"
    )
    # nodo non foglia: aggregato (minimo RTO)
    root = adm.get(f"{ACT}{world['root']}/").data["fields"]
    assert root["rto_reference"] == 45 and root["own_criticality"] == "ALTO"
    # collegamenti sistema↔attività riallineati alle schede
    sys1 = adm.get(f"{SYS}{world['s1']}/").data
    assert set(sys1["connections"]["system-process"]) == {world["l1"], world["l2"]}
    # criticità ufficiale: RTO minimo 45 → Alto; serve 2 attività → resta Alto (massimo)
    f = sys1["fields"]
    assert (f["bia_criticality"], f["bia_criticality_source"]) == ("ALTO", "bia") and f[
        "bia_detail"
    ]["campaign"]["code"] == "BIA-2027"
    assert f["relevance_category"] == "MEDIO" and f["mitigation_level_min"] == "L3"
    res = adm.get(f"{CAMP}{c['id']}/systems/").data
    assert res["final"] is True
    row = next(x for x in res["results"] if x["name"] == "Piattaforma")
    assert (
        row["rto_min"] == 45
        and row["rpo_min"] == 15
        and len(row["served"]) == 2
        and row["criticality"] == "ALTO"
    )
    # sola lettura: né modifica né riapertura delle schede, né aggiunta di attività
    assert adm.patch(
        f"{REC}{recs['Offerte'].pk}/", {"fields": {"rpo": 30}}, format="json"
    ).status_code in (409,)
    assert (
        adm.post(f"{CAMP}{c['id']}/activities/", {"name": "x"}, format="json").data["code"]
        == "bia_campaign_closed"
    )
    # nuova campagna: parte dai valori dell'ultima chiusa
    c2 = mk_campaign(adm, world["coord"], year=2028)
    tr(client(world["coord"]), "campaigns", c2["id"], "in_progress")
    r2 = records_of(c2)["Offerte"]
    assert r2.rto_single == 45 and r2.status == "to_fill" and r2.impact_table == a1["impact_table"]
    assert campaigns.last_closed().code == "BIA-2027"


def test_closing_flags_open_risk_campaigns_for_reacquisition(adm, world):
    from apps.risk import services as risk_services
    from apps.risk.models import CampaignSystem

    rc = adm.post(
        "/api/risk/campaigns/", {"name": "Risk 2027", "fields": {"year": 2027}}, format="json"
    )
    assert rc.status_code == 201, rc.data
    assert (
        adm.post(
            f"/api/risk/campaigns/{rc.data['id']}/transition/", {"to": "in_progress"}, format="json"
        ).status_code
        == 200
    )
    assert CampaignSystem.objects.filter(campaign_id=rc.data["id"], system_id=world["s1"]).exists()
    c = started(adm, world)
    complete(adm, c)
    tr(client(world["coord"]), "campaigns", c["id"], "closed")
    flagged = CampaignSystem.objects.filter(campaign_id=rc.data["id"], to_review=True)
    assert flagged.filter(system_id=world["s1"]).exists()
    assert all(x.bia_criticality != (x.system.bia_criticality or "") for x in flagged)
    phases = adm.get(f"/api/risk/campaigns/{rc.data['id']}/phases/").data
    assert phases["systems"]["to_review"] == flagged.count()
    cs = flagged.first()
    risk_services.reacquire_system(cs, None)
    cs.refresh_from_db()
    assert cs.to_review is False and cs.bia_criticality == cs.system.bia_criticality


def test_open_campaign_systems_view_is_a_preview_from_the_records(adm, world):
    c = started(adm, world)
    recs = records_of(c)
    fill(adm, recs["Offerte"], rto_single=60)
    pv = adm.get(f"{CAMP}{c['id']}/systems/").data
    assert pv["final"] is False
    row = next(x for x in pv["results"] if x["name"] == "Piattaforma")
    assert (
        row["detail"]["rto_min"] == 60 and row["criticality"] == "ALTO"
    )  # base Medio-alto +1 più attività
    assert row["relevance_category"] == "MEDIO"


def test_provisional_system_value_survives_until_the_first_closure(adm, world):
    f = adm.get(f"{SYS}{world['s1']}/").data["fields"]
    assert f["bia_criticality_source"] != "bia"
    c = started(adm, world)
    complete(adm, c)
    tr(client(world["coord"]), "campaigns", c["id"], "closed")
    assert adm.get(f"{SYS}{world['s1']}/").data["fields"]["bia_criticality_source"] == "bia"


# --- avanzamento, export, coerenza, dipendenze, solleciti -----------------------------------------------------------------------
def test_progress_by_area(adm, world):
    c = started(adm, world)
    recs = records_of(c)
    fill(adm, recs["Offerte"])
    tr(adm, "records", recs["Offerte"].pk, "validated")
    p = adm.get(f"{CAMP}{c['id']}/overview/").data
    by_unit = {a["unit"]: a for a in p["areas"]}
    assert by_unit["Direzione A"]["validated"] == 1 and by_unit["Direzione B"]["to_fill"] == 1
    assert (
        p["totals"] == {"to_fill": 1, "filling": 0, "validated": 1, "total": 2}
        and p["can_coordinate"] is True
    )


def test_excel_export_has_the_exact_system_headers_and_filters_by_area(adm, world):
    c = started(adm, world)
    complete(adm, c)
    tr(client(world["coord"]), "campaigns", c["id"], "closed")
    r = adm.get(f"{CAMP}{c['id']}/export/")
    assert r.status_code == 200 and "spreadsheetml" in r["Content-Type"]
    wb = load_workbook(BytesIO(r.content))
    assert wb.sheetnames == ["Matrice d'impatto", "Schede BIA", "Sistemi"]
    from apps.bcm.exports import SYSTEM_HEADERS

    assert [c.value for c in wb["Sistemi"][1]] == SYSTEM_HEADERS
    assert SYSTEM_HEADERS[3] == "RTO minimo in fascia oraria critica" and len(SYSTEM_HEADERS) == 10
    impact = [[c.value for c in row] for row in wb["Matrice d'impatto"].iter_rows(min_row=1)]
    assert impact[0][-5:] == [
        f"Impatto: {x}"
        for x in ("0–45 min", "46–90 min", "91–150 min", "151 min–24 h", "oltre 24 h")
    ]
    assert len(impact) == 3  # intestazione + le due foglie
    one = load_workbook(BytesIO(adm.get(f"{CAMP}{c['id']}/export/", {"unit": world["ua"]}).content))
    assert one["Matrice d'impatto"].max_row == 2  # solo l'area A
    mac = adm.get("/api/bcm/activities/macro-areas/export/")
    assert mac.status_code == 200 and load_workbook(BytesIO(mac.content)).active.max_row >= 3


def test_coherence_warnings(adm, world):
    c = started(adm, world)
    recs = records_of(c)
    fill(adm, recs["Offerte"], rto_single=45)
    tr(adm, "records", recs["Offerte"].pk, "validated")
    sysd = adm.get(f"{SYS}{world['s1']}/").data
    adm.patch(
        f"{SYS}{world['s1']}/",
        {
            "fields": {"recovery_time_guaranteed": 1440, "rpo_guaranteed": 600},
            "version": sysd["version"],
        },
        format="json",
    )
    fill(
        adm, recs["Regolamento"], sl_homogeneous=False, critical_windows=[w(rto=60)], rto_outside=30
    )
    tr(adm, "records", recs["Regolamento"].pk, "validated")
    tr(client(world["coord"]), "campaigns", c["id"], "closed")
    codes = {
        (x["code"], x.get("label")) for x in adm.get(f"{CAMP}{c['id']}/coherence/").data["results"]
    }
    names = {a for a, _ in codes}
    assert {"recovery_exceeds_rto", "rpo_exceeds", "rto_outside_below_window"} <= names
    gen = adm.get("/api/bcm/coherence/").data
    assert "hierarchy" in gen and any(x["code"] == "recovery_exceeds_rto" for x in gen["results"])


def test_dependencies_from_system_supplier_and_site_with_critical_window_flag(adm, world):
    c = started(adm, world)
    always = w(weekdays=list(range(7)), time_from="00:00", time_to="23:59", rto=20)
    recs = records_of(c)
    fill(adm, recs["Offerte"], sl_homogeneous=False, critical_windows=[always], rto_outside=240)
    fill(adm, recs["Regolamento"], rto_single=300)
    for r in recs.values():
        tr(adm, "records", r.pk, "validated")
    tr(client(world["coord"]), "campaigns", c["id"], "closed")
    d = adm.get(f"/api/bcm/dependencies/system/{world['s1']}/").data
    rows = {a["name"]: a for a in d["activities"]}
    assert (
        rows["Offerte"]["rto_reference"] == 20
        and rows["Offerte"]["in_critical_window"] is True
        and rows["Regolamento"]["in_critical_window"] is False
    )
    assert [a["name"] for a in d["activities"]][0] == "Offerte"  # ordinati per RTO crescente
    # fornitore → contratto → sistema
    sup = adm.post(
        ORG, {"name": "Cloud S.p.A.", "custom_fields": {"kind": "supplier"}}, format="json"
    ).data["id"]
    ct = adm.post(
        "/api/inventory/contracts/",
        {
            "name": "Hosting",
            "connections": {"contract-organization": [sup], "contract-system": [world["s1"]]},
        },
        format="json",
    )
    assert ct.status_code == 201, ct.data
    assert {
        a["name"] for a in adm.get(f"/api/bcm/dependencies/supplier/{sup}/").data["activities"]
    } == {"Offerte", "Regolamento"}
    # sede → hardware (anche componente di un rack) → sistema
    site = adm.post("/api/inventory/sites/", {"name": "Sala CED"}, format="json").data["id"]
    rack = adm.post(
        "/api/inventory/hardware/",
        {"name": "Rack", "connections": {"hardware-site": [site]}},
        format="json",
    ).data["id"]
    srv = adm.post(
        "/api/inventory/hardware/",
        {"name": "Server", "connections": {f"hardware-children{REV}": [rack]}},
        format="json",
    ).data["id"]
    adm.patch(f"{SYS}{world['s1']}/", {"connections": {"system-hardware": [srv]}}, format="json")
    assert {
        a["name"] for a in adm.get(f"/api/bcm/dependencies/site/{site}/").data["activities"]
    } == {"Offerte", "Regolamento"}
    assert adm.get(f"/api/bcm/dependencies/boh/{site}/").status_code == 404


def test_reminders_once_each(adm, world):
    owner = make_user("o@example.com", "owner")
    mk = adm.post(
        ACT,
        {"name": "Con owner", "fields": {"owner_unit": world["ua"], "owner": str(owner.pk)}},
        format="json",
    )
    assert mk.status_code == 201
    c = mk_campaign(
        adm, world["coord"], due_date=(datetime.now() + timedelta(days=3)).date().isoformat()
    )
    tr(client(world["coord"]), "campaigns", c["id"], "in_progress")
    assert Notification.objects.filter(user=owner, kind="assignment").count() == 1  # avvio
    campaigns.reminders()
    campaigns.reminders()
    assert Notification.objects.filter(user=owner, kind="due_soon").count() == 1
    late = (datetime.now() - timedelta(days=1)).date()
    BiaCampaign.objects.filter(pk=c["id"]).update(due_date=late)
    campaigns.reminders()
    campaigns.reminders()
    assert Notification.objects.filter(user=owner, kind="overdue").count() == 1


def test_campaign_deletion_rules(adm, world):
    c = mk_campaign(adm, world["coord"])
    assert adm.delete(f"{CAMP}{c['id']}/").status_code in (204, 200)
    c2 = started(adm, world)
    r = adm.delete(f"{CAMP}{c2['id']}/")
    assert r.status_code == 409 and r.data["code"] == "bia_campaign_not_deletable"


def test_reminders_job_is_scheduled_daily():
    from apps.jobs import runner
    from apps.jobs.models import Schedule

    runner.ensure_default_schedules()
    s = Schedule.objects.get(key="bcm.reminders")
    assert (s.at_time.hour, s.at_time.minute) == (7, 45)
