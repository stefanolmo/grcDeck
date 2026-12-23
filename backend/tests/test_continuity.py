"""4.2c — piani di continuità, programma e test di ripristino (§12.9–12.10)."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.bcm import analysis, continuity
from apps.bcm.models import ContinuityPlan
from apps.catalogs import services as catalog_services
from apps.catalogs.models import CatalogItem
from apps.catalogs.registry import get_catalog
from apps.entities import services as entity_services
from apps.entities.connections import REV
from apps.entities.models import Counter
from apps.entities.registry import get_spec
from apps.notifications.models import Notification
from apps.policies import services as policy_services
from apps.policies.models import Document, DocumentVersion
from tests.conftest import make_user
from tests.supply_helpers import client

pytestmark = pytest.mark.django_db
PLAN = "/api/bcm/plans/"
TEST = "/api/bcm/tests/"
PROG = "/api/bcm/test-programs/"
ACT = "/api/inventory/activities/"
SYS = "/api/inventory/systems/"


@pytest.fixture
def adm(admin_user):
    return client(admin_user)


def set_bia(pid, **values):
    spec = get_spec("process")
    entity_services.set_computed(spec, spec.model.objects.get(pk=pid), values, note="test")
    from apps.bcm import derived

    derived.recompute_nodes()


def mk_act(adm, name, parent=None, **bia):
    body = {"name": name}
    if parent:
        body["connections"] = {f"process-children{REV}": [parent]}
    pid = adm.post(ACT, body, format="json").data["id"]
    if bia:
        set_bia(pid, **bia)
    return pid


def mk_sys(adm, name, procs=()):
    r = adm.post(
        SYS,
        {
            "name": name,
            "fields": {"system_type": "SOFTWARE"},
            "connections": {"system-process": list(procs)},
        },
        format="json",
    )
    assert r.status_code == 201, r.data
    return r.data["id"]


def mk_doc(adm, published=True, name="Piano di continuità"):
    d = adm.post(
        "/api/policies/documents/", {"name": name, "fields": {"doc_type": "PIA"}}, format="json"
    )
    assert d.status_code == 201, d.data
    doc = Document.objects.get(pk=d.data["id"])
    if published:
        DocumentVersion.objects.create(
            document=doc,
            incremental_id=Counter.next("document_version"),
            name="v1.0",
            number="1.0",
            status="published",
        )
        policy_services.sync_document(doc)
    return doc


def set_last_test(plan_id, day):
    plan = ContinuityPlan.objects.get(pk=plan_id)
    entity_services.set_computed(
        get_spec("continuity_plan"), plan, {"last_test_date": day}, note="t"
    )
    continuity.recompute_plan(plan)


def mk_plan(adm, document=None, **extra):
    fields = {"plan_type": "PCO", **extra.pop("fields", {})}
    if document is not None:
        fields["document"] = str(document.pk)
    r = adm.post(PLAN, {"name": "Piano SCADA", "fields": fields, **extra}, format="json")
    assert r.status_code == 201, r.data
    return r.data


def tr(c, base, pk, to, note="", expect=200):
    r = c.post(f"/api/bcm/{base}/{pk}/transition/", {"to": to, "note": note}, format="json")
    assert r.status_code == expect, r.data
    return r


# --- piani -------------------------------------------------------------------------------------------------------------------
def test_plan_code_and_status_follow_the_document(adm):
    doc = mk_doc(adm, published=False)
    p = mk_plan(adm, doc)
    assert p["code"] == "PCO-001" and p["fields"]["status"] == "not_current"
    DocumentVersion.objects.create(
        document=doc,
        incremental_id=Counter.next("document_version"),
        name="v1.0",
        number="1.0",
        status="published",
    )
    policy_services.sync_document(doc)
    assert adm.get(f"{PLAN}{p['id']}/").data["fields"]["status"] == "current"
    # una revisione in corso non toglie la vigenza: la versione pubblicata resta in vigore
    DocumentVersion.objects.create(
        document=doc,
        incremental_id=Counter.next("document_version"),
        name="v2.0",
        number="2.0",
        status="in_review",
    )
    policy_services.sync_document(doc)
    doc.refresh_from_db()
    assert (
        doc.status == "in_review"
        and adm.get(f"{PLAN}{p['id']}/").data["fields"]["status"] == "current"
    )
    # documento ritirato → piano non vigente
    Document.objects.filter(pk=doc.pk).update(status="withdrawn")
    entity_services.set_computed(get_spec("document"), doc, {"status": "withdrawn"}, note="t")
    continuity.recompute_plan(ContinuityPlan.objects.get(pk=p["id"]))
    assert adm.get(f"{PLAN}{p['id']}/").data["fields"]["status"] == "not_current"


def test_next_test_date_uses_the_plan_frequency_or_the_type_default(adm):
    doc = mk_doc(adm)
    p = mk_plan(adm, doc)
    pid = p["id"]
    assert (
        adm.get(f"{PLAN}{pid}/").data["fields"]["next_test_date"] is None
    )  # mai testato e nessuna periodicità
    plan = ContinuityPlan.objects.get(pk=pid)
    entity_services.set_computed(
        get_spec("continuity_plan"), plan, {"last_test_date": "2027-01-31"}, note="t"
    )
    item = CatalogItem.objects.get(catalog="continuity_plan_types", code="PCO")
    catalog_services.update_item(
        get_catalog("continuity_plan_types"), item, None, data={"test_frequency_months": 12}
    )
    assert (
        adm.get(f"{PLAN}{pid}/").data["fields"]["next_test_date"] == "2028-01-31"
    )  # periodicità dal tipo
    r = adm.patch(f"{PLAN}{pid}/", {"fields": {"test_frequency_months": 6}}, format="json")
    assert r.data["fields"]["next_test_date"] == "2027-07-31"  # quella del piano prevale
    ov = adm.get(f"/api/bcm/plans/{pid}/overview/").data
    assert (
        ov["frequency"] == 6
        and ov["frequency_from_type"] is False
        and ov["document"]["current"] is True
    )


def test_plan_team_is_validated_and_objectives_come_from_the_bia(adm):
    person = adm.post("/api/inventory/people/", {"name": "Mario Rossi"}, format="json").data["id"]
    a = mk_act(adm, "Telecontrollo", rto_reference=45, rpo=10)
    s = mk_sys(adm, "SCADA", procs=[a])
    p = mk_plan(
        adm,
        mk_doc(adm),
        fields={"team": [{"person": person, "role": "Coordinatore"}]},
        connections={"plan-process": [a], "plan-system": [s]},
    )
    assert p["fields"]["team"] == [{"person": person, "role": "Coordinatore"}]
    bad = adm.patch(
        f"{PLAN}{p['id']}/",
        {"fields": {"team": [{"person": "00000000-0000-0000-0000-000000000000", "role": "x"}]}},
        format="json",
    )
    assert bad.status_code == 400 and bad.data["reason"] == "unknown_reference"
    obj = adm.get(f"/api/bcm/plans/{p['id']}/overview/").data["objectives"]
    assert (
        obj["activities"][0]["rto"] == 45
        and obj["systems"][0]["rto"] == 45
        and obj["systems"][0]["rpo"] == 10
    )


# --- test ----------------------------------------------------------------------------------------------------------------------
def mk_test(adm, plan, systems=(), activities=(), planned="2027-05-10", **fields):
    r = adm.post(
        TEST,
        {
            "fields": {"test_type": "BACKUP", "planned_date": planned, **fields},
            "connections": {
                "test-plan": [plan],
                "test-system": list(systems),
                "test-process": list(activities),
            },
        },
        format="json",
    )
    assert r.status_code == 201, r.data
    return r.data


def items_of(adm, t):
    return {i["name"]: i for i in adm.get(f"/api/bcm/tests/{t['id']}/overview/").data["items"]}


def fill_items(adm, t, **values):
    for name, i in items_of(adm, t).items():
        r = adm.patch(
            f"/api/bcm/test-items/{i['id']}/",
            {
                "fields": {
                    "outcome": "passed",
                    "measured_recovery": 30,
                    "measured_data_loss": 5,
                    **values.get(name, {}),
                },
                "version": i["version"],
            },
            format="json",
        )
        assert r.status_code == 200, r.data


def test_test_code_per_year_and_items_with_bia_objectives(adm):
    a = mk_act(adm, "Telecontrollo", rto_reference=45, rpo=10)
    b = mk_act(adm, "Reportistica", rto_reference=600, rpo=60)
    s = mk_sys(adm, "SCADA", procs=[a, b])
    plan = mk_plan(adm, mk_doc(adm))["id"]
    t1 = mk_test(adm, plan, [s], [a])
    t2 = mk_test(adm, plan, [s], planned="2028-01-10")
    t3 = mk_test(adm, plan, [s], planned="2027-09-01")
    assert (t1["fields"]["code"], t2["fields"]["code"], t3["fields"]["code"]) == (
        "TST-2027-01",
        "TST-2028-01",
        "TST-2027-02",
    )
    items = items_of(adm, t1)
    assert (
        items["SCADA"]["expected_rto"] == 45 and items["SCADA"]["expected_rpo"] == 10
    )  # minimo delle attività servite
    assert (
        items["Telecontrollo"]["expected_rto"] == 45
        and items["Telecontrollo"]["kind"] == "activity"
    )
    # le voci non si creano a mano: nascono dall'ambito
    assert (
        adm.post(
            "/api/bcm/test-items/", {"name": "x", "fields": {"test": t1["id"]}}, format="json"
        ).status_code
        == 400
    )
    # togliere un sistema dall'ambito toglie la voce senza risultati, ma non quella con risultati
    adm.patch(f"{TEST}{t1['id']}/", {"connections": {"test-process": []}}, format="json")
    assert "Telecontrollo" not in items_of(adm, t1)
    fill_items(adm, t1)
    adm.patch(f"{TEST}{t1['id']}/", {"connections": {"test-system": []}}, format="json")
    assert "SCADA" in items_of(adm, t1)


def test_execution_guard_dates_proposals_and_closing_rules(adm):
    a = mk_act(adm, "Telecontrollo", rto_reference=45, rpo=10)
    s = mk_sys(adm, "SCADA", procs=[a])
    plan = mk_plan(adm, mk_doc(adm), fields={"test_frequency_months": 12})["id"]
    t = mk_test(adm, plan, [s])
    tid = t["id"]
    tr(adm, "tests", tid, "in_progress")
    err = tr(adm, "tests", tid, "executed", expect=409).data
    assert err["code"] == "continuity_test_invalid" and set(err["errors"]) == {
        "executed_date_required",
        "overall_outcome_required",
        "results_required",
    }
    adm.patch(
        f"{TEST}{tid}/",
        {"fields": {"executed_date": "2026-05-10", "overall_outcome": "partial"}},
        format="json",
    )
    fill_items(
        adm, t, SCADA={"measured_recovery": 90, "measured_data_loss": 20, "outcome": "failed"}
    )
    tr(adm, "tests", tid, "executed")
    # piano: ultimo e prossimo test
    p = adm.get(f"{PLAN}{plan}/").data["fields"]
    assert p["last_test_date"] == "2026-05-10" and p["next_test_date"] == "2027-05-10"
    # proposta (non applicata): valori misurati su ripristino e RPO garantiti
    ov = adm.get(f"/api/bcm/tests/{tid}/overview/").data
    assert adm.get(f"{SYS}{s}/").data["fields"]["recovery_time_guaranteed"] is None
    assert ov["proposals"][0]["changes"]["recovery_time_guaranteed"] == {"from": None, "to": 90}
    # chiusura: qualcosa non è andato bene → serve almeno un'azione di rimedio; la chiude solo chi approva
    assert tr(adm, "tests", tid, "closed", expect=409).data["code"] == "continuity_findings_pending"
    act = adm.post(
        f"{TEST}{tid}/actions/", {"title": "Rivedere il piano di restore"}, format="json"
    )
    assert act.status_code == 201
    from apps.tasks.models import Action

    a_obj = Action.objects.get(pk=act.data["id"])
    assert a_obj.action_type == "rimedio_test" and a_obj.origin_type == "continuity_test"
    assert (
        adm.get(f"/api/bcm/tests/{tid}/overview/").data["actions"][0]["name"]
        == "Rivedere il piano di restore"
    )
    analyst = client(make_user("an@example.com", "risk_analyst"))
    assert (
        analyst.post(f"{TEST}{tid}/transition/", {"to": "closed"}, format="json").status_code == 403
    )
    tr(adm, "tests", tid, "closed")
    assert (
        adm.patch(f"{TEST}{tid}/", {"fields": {"summary": "x"}}, format="json").data["code"]
        == "entity_locked"
    )
    # applicare le proposte (a test chiuso, dopo la conferma)
    r = adm.post(
        f"{TEST}{tid}/apply-proposals/", {"items": [ov["proposals"][0]["item"]]}, format="json"
    )
    assert r.data == {"applied": 1}
    f = adm.get(f"{SYS}{s}/").data["fields"]
    assert f["recovery_time_guaranteed"] == 90 and f["rpo_guaranteed"] == 20
    assert adm.get(f"/api/bcm/tests/{tid}/overview/").data["proposals"] == []


def test_a_passed_test_closes_without_actions_and_cancellation_needs_a_note(adm):
    a = mk_act(adm, "Telecontrollo", rto_reference=45, rpo=10)
    plan = mk_plan(adm, mk_doc(adm))["id"]
    t = mk_test(adm, plan, activities=[a])
    tr(adm, "tests", t["id"], "in_progress")
    adm.patch(
        f"{TEST}{t['id']}/",
        {"fields": {"executed_date": "2026-05-10", "overall_outcome": "passed"}},
        format="json",
    )
    fill_items(adm, t)
    tr(adm, "tests", t["id"], "executed")
    tr(adm, "tests", t["id"], "closed")
    t2 = mk_test(adm, plan, activities=[a])
    assert (
        tr(adm, "tests", t2["id"], "cancelled", expect=400).data["code"]
        == "transition_note_required"
    )
    tr(adm, "tests", t2["id"], "cancelled", note="sospeso per manutenzione")
    assert adm.delete(f"{TEST}{t2['id']}/").status_code == 409


def test_future_execution_dates_are_refused(adm):
    plan = mk_plan(adm, mk_doc(adm))["id"]
    t = mk_test(adm, plan)
    r = adm.patch(
        f"{TEST}{t['id']}/",
        {"fields": {"executed_date": (timezone.localdate() + timedelta(days=3)).isoformat()}},
        format="json",
    )
    assert r.status_code == 400 and r.data["code"] == "continuity_executed_in_future"


# --- programma annuale -----------------------------------------------------------------------------------------------------
def test_program_proposes_plans_to_test_and_plans_them(adm):
    doc = mk_doc(adm)
    a = mk_act(adm, "Telecontrollo", rto_reference=45, rpo=10)
    s = mk_sys(adm, "SCADA", procs=[a])
    never = mk_plan(adm, doc, connections={"plan-system": [s], "plan-process": [a]})["id"]
    soon = mk_plan(adm, mk_doc(adm, name="Altro"), fields={"test_frequency_months": 12})["id"]
    set_last_test(soon, "2027-03-01")
    later = mk_plan(adm, mk_doc(adm, name="Terzo"), fields={"test_frequency_months": 24})["id"]
    set_last_test(later, "2027-03-01")
    not_current = mk_plan(adm, mk_doc(adm, published=False, name="Bozza"))["id"]
    prog = adm.post(PROG, {"fields": {"year": 2028}}, format="json").data
    assert prog["name"] == "Programma test 2028"
    assert (
        adm.post(PROG, {"fields": {"year": 2028}}, format="json").status_code == 409
    )  # un programma per anno
    props = adm.get(f"/api/bcm/test-programs/{prog['id']}/overview/").data["proposals"]
    ids = {p["id"]: p for p in props}
    assert set(ids) == {
        never,
        soon,
    }  # mai testato e in scadenza nel 2028; non quello del 2029 né quello non vigente
    assert ids[never]["never_tested"] is True and not_current not in ids and later not in ids
    r = adm.post(
        f"/api/bcm/test-programs/{prog['id']}/plan-test/",
        {"plan": never, "test_type": "FAILOVER", "planned_date": "2028-03-15"},
        format="json",
    )
    assert r.status_code == 201
    ov = adm.get(f"/api/bcm/test-programs/{prog['id']}/overview/").data
    assert [x["id"] for x in ov["proposals"]] == [soon] and ov["tests"][0]["plans"] == [never]
    items = items_of(adm, {"id": r.data["id"]})
    assert (
        set(items) == {"SCADA", "Telecontrollo"} and items["SCADA"]["expected_rto"] == 45
    )  # ambito dal piano
    assert adm.delete(f"{PROG}{prog['id']}/").status_code == 409


# --- copertura e coerenza -----------------------------------------------------------------------------------------------------
def test_coverage_counts_ancestors_and_current_plans_only_and_feeds_the_coherence_report(adm):
    root = mk_act(adm, "Mercato")
    leaf = mk_act(
        adm,
        "Offerte",
        root,
        rto_reference=45,
        rpo=10,
        own_criticality="ALTO",
        bia_source={"code": "BIA-2027"},
    )
    other = mk_act(
        adm, "Regolamento", root, rto_reference=900, rpo=60, bia_source={"code": "BIA-2027"}
    )
    low = mk_act(adm, "Archivio", rto_reference=5000, rpo=60, bia_source={"code": "BIA-2027"})
    cov = adm.get("/api/bcm/coverage/").data
    rows = {r["name"]: r for r in cov["activities"]}
    assert (
        rows["Offerte"]["critical"] is True
        and rows["Offerte"]["covered"] is False
        and rows["Archivio"]["critical"] is False
    )
    assert cov["uncovered_critical"] == 1
    codes = [x["code"] for x in analysis.coherence(None)]
    assert "critical_without_plan" in codes
    mk_plan(adm, mk_doc(adm, published=False), connections={"plan-process": [root]})
    assert (
        adm.get("/api/bcm/coverage/").data["uncovered_critical"] == 1
    )  # piano non vigente: non copre
    mk_plan(
        adm, mk_doc(adm, name="Vigente"), connections={"plan-process": [root]}
    )  # sul padre: copre i figli
    cov = adm.get("/api/bcm/coverage/").data
    rows = {r["name"]: r for r in cov["activities"]}
    assert (
        rows["Offerte"]["covered"]
        and rows["Offerte"]["plans"][0]["via"] == "ancestor"
        and cov["uncovered_critical"] == 0
    )
    assert (
        "critical_without_plan" not in [x["code"] for x in analysis.coherence(None)]
        and low
        and other
        and leaf
    )


def test_coherence_flags_overdue_plan_tests_and_slow_recoveries(adm):
    a = mk_act(adm, "Telecontrollo", rto_reference=45, rpo=10)
    s = mk_sys(adm, "SCADA", procs=[a])
    plan = mk_plan(
        adm, mk_doc(adm), fields={"test_frequency_months": 1}, connections={"plan-process": [a]}
    )["id"]
    t = mk_test(adm, plan, [s])
    tr(adm, "tests", t["id"], "in_progress")
    adm.patch(
        f"{TEST}{t['id']}/",
        {"fields": {"executed_date": "2026-01-10", "overall_outcome": "failed"}},
        format="json",
    )
    fill_items(adm, t, SCADA={"measured_recovery": 120, "outcome": "failed"})
    tr(adm, "tests", t["id"], "executed")
    found = {x["code"]: x for x in analysis.coherence(None)}
    assert (
        found["last_test_exceeds_rto"]["guaranteed"] == 120
        and found["last_test_exceeds_rto"]["rto"] == 45
    )
    assert "plan_test_overdue" in found  # prossimo test: 10/02/2027, passato


# --- promemoria e permessi ----------------------------------------------------------------------------------------------------------
def test_reminders_once_each_and_scheduled(adm):
    from apps.jobs import runner
    from apps.jobs.models import Schedule

    ciso = make_user("ciso@example.com", "ciso")
    plan = mk_plan(adm, mk_doc(adm), fields={"test_frequency_months": 12})["id"]
    set_last_test(plan, "2025-01-01")
    mk_test(adm, plan, planned=(timezone.localdate() + timedelta(days=3)).isoformat())
    continuity.reminders()
    continuity.reminders()
    kinds = list(Notification.objects.filter(user=ciso).values_list("kind", flat=True))
    assert sorted(kinds) == [
        "due_soon",
        "overdue",
    ]  # il piano è scaduto da tempo; il test è fra 3 giorni
    runner.ensure_default_schedules()
    s = Schedule.objects.get(key="bcm.test_reminders")
    assert (s.at_time.hour, s.at_time.minute) == (7, 50)


def test_permissions_and_plan_deletion(adm):
    viewer = client(make_user("v@example.com", "viewer"))
    assert (
        viewer.post(PLAN, {"name": "x", "fields": {"plan_type": "PCO"}}, format="json").status_code
        == 403
    )
    assert viewer.get(f"{PLAN}").status_code == 200
    analyst = client(make_user("an@example.com", "risk_analyst"))
    plan = mk_plan(analyst)
    assert (
        analyst.post(
            "/api/bcm/test-programs/", {"fields": {"year": 2030}}, format="json"
        ).status_code
        == 201
    )
    mk_test(adm, plan["id"])
    assert adm.delete(f"{PLAN}{plan['id']}/").status_code == 409
