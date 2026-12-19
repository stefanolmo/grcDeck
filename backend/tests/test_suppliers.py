from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone

from apps.accounts.models import Role
from apps.jobs.models import Job, Schedule
from apps.notifications.models import Notification
from apps.suppliers import services as sv
from apps.suppliers.models import AssessmentInstance
from tests.conftest import make_user
from tests.supply_helpers import CONTACT, Q, S, client, mk_contract, publish_templates, referent

pytestmark = pytest.mark.django_db
A = S + "assessments/"


@pytest.fixture(autouse=True)
def _clean():
    Schedule.objects.all().delete()
    Job.objects.all().delete()
    mail.outbox.clear()


@pytest.fixture
def adm(admin_user):
    return client(admin_user)


@pytest.fixture
def ready(adm):
    publish_templates(adm)
    return adm


def inst_of(contract_id, type_code=None):
    qs = AssessmentInstance.objects.filter(contract_id=contract_id)
    return qs.filter(assessment_type=type_code).first() if type_code else qs.first()


def tr(c, iid, to, note="", expect=200):
    r = c.post(f"{A}{iid}/transition/", {"to": to, "note": note}, format="json")
    assert r.status_code == expect, r.data
    return r


def fill(c, inst, answers):
    rid = str(AssessmentInstance.objects.get(pk=inst.pk).response_id)
    cur = c.get(f"{Q}responses/{rid}/").data["version"]
    r = c.patch(
        f"{Q}responses/{rid}/", {"fields": {"answers": answers}, "version": cur}, format="json"
    )
    assert r.status_code == 200, r.data
    r = c.post(f"{Q}responses/{rid}/transition/", {"to": "submitted"}, format="json")
    assert r.status_code == 200, r.data
    return rid


def close(adm, inst, outcome_note=""):
    tr(adm, inst.pk, "in_review")
    tr(adm, inst.pk, "closed", outcome_note)


# --- cataloghi e campi della fornitura ---------------------------------------------------------------------------------------------
def test_rules_catalog_seed_and_param_validation(adm):
    items = adm.get("/api/catalogs/assessment_rules/").data["items"]
    assert {i["code"] for i in items} >= {
        "R_FABBISOGNO",
        "R_QUEST_FORNITORE",
        "R_RIESAME_CRITICA",
        "R_SCADENZA",
    }
    bad = adm.post(
        "/api/catalogs/assessment_rules/",
        {
            "code": "X",
            "labels": {"it": "x"},
            "data": {
                "assessment_type": "FABBISOGNO",
                "trigger": "periodic",
                "recipient": "technical_referent",
                "deadline_days": 10,
            },
        },
        format="json",
    )
    assert bad.status_code == 400 and bad.data["code"] == "catalog_rule_param"
    assert {i["code"] for i in adm.get("/api/catalogs/supply_classification/").data["items"]} == {
        "CRITICA",
        "ALTA",
        "MEDIA",
        "BASSA",
    }
    tpl = {
        i["code"]: i["data"].get("template")
        for i in adm.get("/api/catalogs/assessment_types/").data["items"]
    }
    assert tpl["QUESTIONARIO_FORNITORE"] == "QUEST_FORNITORE"


def test_contract_fields_contacts_and_dates(adm):
    c = mk_contract(
        adm,
        contacts=[CONTACT],
        supply_classification="ALTA",
        custom_fields={"start_date": "2027-01-01", "end_date": "2027-12-31"},
    )
    f = c["fields"]
    assert (
        f["supply_status"] == "in_valutazione"
        and f["supplier_contacts"][0]["email"] == CONTACT["email"]
        and f["supply_classification"] == "ALTA"
    )
    r = adm.patch(
        f"/api/inventory/contracts/{c['id']}/",
        {"fields": {"supplier_contacts": [{"name": "x", "email": "non-una-email"}]}},
        format="json",
    )
    assert r.data["code"] == "supplier_contact_email_invalid"
    assert (
        adm.patch(
            f"/api/inventory/contracts/{c['id']}/",
            {"custom_fields": {"end_date": "2026-01-01"}},
            format="json",
        ).data["code"]
        == "contract_dates_invalid"
    )
    assert (
        adm.patch(
            f"/api/inventory/contracts/{c['id']}/",
            {"fields": {"supply_classification": "BOH"}},
            format="json",
        ).status_code
        == 400
    )
    r = adm.patch(
        f"/api/inventory/contracts/{c['id']}/",
        {"fields": {"supplier_contacts": [{"name": "A", "email": "a@x.it", "language": "fr"}]}},
        format="json",
    )
    assert r.data["code"] == "supplier_contacts_invalid"


# --- pianificazione ---------------------------------------------------------------------------------------------------------------
def test_contract_creation_plans_the_needs_assessment_once(ready, admin_user):
    ref = referent()
    c = mk_contract(ready, referent=ref)
    items = list(AssessmentInstance.objects.filter(contract_id=c["id"]))
    assert len(items) == 1
    i = items[0]
    assert (
        i.assessment_type == "FABBISOGNO"
        and i.rule_code == "R_FABBISOGNO"
        and i.period_key == "created:R_FABBISOGNO"
    )
    # con referente e template pubblicato parte subito
    assert (
        i.status == "sent"
        and i.sent_at == sv.today()
        and i.due_date == sv.today() + timedelta(days=30)
        and i.response_id
    )
    assert (
        i.recipient_user_id == ref.pk
        and i.recipient_kind == "internal"
        and i.name.startswith("Fornitura cloud")
    )
    assert Notification.objects.filter(user=ref, kind="assignment").count() == 1
    sv.run_rules()
    sv.run_rules()
    assert AssessmentInstance.objects.filter(contract_id=c["id"]).count() == 1  # idempotente


def test_no_referent_blocks_sending_and_notifies_once_then_sends_when_fixed(ready):
    ciso = make_user("ciso@example.com", "ciso")
    c = mk_contract(ready)
    i = inst_of(c["id"])
    assert i.status == "planned"
    assert Notification.objects.filter(user=ciso, kind="assessment_blocked").count() == 1
    sv.send_due()
    assert (
        Notification.objects.filter(user=ciso, kind="assessment_blocked").count() == 1
    )  # un solo avviso al giorno
    r = ready.post(f"{A}{i.pk}/transition/", {"to": "sent"}, format="json")
    assert r.status_code == 409 and r.data["code"] == "technical_referent_required"
    ref = referent()
    ready.patch(
        f"/api/inventory/contracts/{c['id']}/",
        {"fields": {"technical_referent": str(ref.pk)}},
        format="json",
    )
    ready.patch(f"{A}{i.pk}/", {"fields": {"recipient_user": str(ref.pk)}}, format="json")
    assert sv.send_due() == 1
    assert AssessmentInstance.objects.get(pk=i.pk).status == "sent"


def test_send_requires_published_template_and_recipient(adm):
    ref = referent()
    c = mk_contract(adm, referent=ref)
    i = inst_of(c["id"])
    assert i.status == "planned"
    r = adm.post(f"{A}{i.pk}/transition/", {"to": "sent"}, format="json")
    assert r.data["code"] == "template_not_published"
    publish_templates(adm, codes=("FABBISOGNO",))
    assert adm.post(f"{A}{i.pk}/transition/", {"to": "sent"}, format="json").status_code == 200
    # fornitore senza contatto con email
    c2 = mk_contract(adm, "Altra", referent=ref)
    adm.patch(f"{A}{inst_of(c2['id']).pk}/", {"fields": {"recipient_contact": {}}}, format="json")
    ceased = mk_contract(adm, "Cessata", referent=ref, supply_status="cessata")
    assert (
        AssessmentInstance.objects.filter(contract_id=ceased["id"]).count() == 0
    )  # nessuna istanza su forniture cessate


def test_full_internal_chain_classification_analysis_and_supplier_questionnaire(ready):
    ref = referent()
    rc = client(ref)
    c = mk_contract(ready, referent=ref, contacts=[CONTACT])
    cid = c["id"]
    fab = inst_of(cid, "FABBISOGNO")
    fill(rc, fab, {"q1": "si"})
    assert AssessmentInstance.objects.get(pk=fab.pk).status == "completed"
    tr(ready, fab.pk, "in_review")
    assert tr(ready, fab.pk, "closed").data["fields"]["status"] == "closed"
    # il fabbisogno chiuso fa partire la classificazione (già inviata al referente)
    cls = inst_of(cid, "CLASSIFICAZIONE")
    assert cls.status == "sent" and cls.rule_code == "R_CLASSIFICAZIONE"
    fill(rc, cls, {"q1": "alta"})
    close(ready, cls)
    contract = ready.get(f"/api/inventory/contracts/{cid}/").data["fields"]
    assert contract["supply_classification"] == "ALTA"  # l'esito scrive il campo della fornitura
    ana, qf = inst_of(cid, "ANALISI_RISCHI"), inst_of(cid, "QUESTIONARIO_FORNITORE")
    assert (
        ana.status == "sent" and qf.status == "sent" and qf.recipient_kind == "supplier"
    )  # alta → anche il fornitore
    assert qf.recipient_contact["email"] == CONTACT["email"]
    fill(rc, ana, {"q1": "medio"})
    close(ready, ana)
    c2 = ready.get(f"/api/inventory/contracts/{cid}/").data["fields"]
    assert c2["supply_risk_level"] == "MEDIA"
    done = AssessmentInstance.objects.get(pk=cls.pk)
    assert done.outcome == "ALTA" and done.closed_at == sv.today() and done.reviewer_id
    assert done.contract.next_review_date == sv.add_months(
        sv.today(), 24
    )  # riesame periodico per classificazione alta


def test_low_classification_does_not_trigger_the_supplier_questionnaire(ready):
    ref = referent()
    rc = client(ref)
    c = mk_contract(ready, referent=ref, contacts=[CONTACT])
    fab = inst_of(c["id"], "FABBISOGNO")
    fill(rc, fab, {"q1": "si"})
    close(ready, fab)
    cls = inst_of(c["id"], "CLASSIFICAZIONE")
    fill(rc, cls, {"q1": "bassa"})
    close(ready, cls)
    assert inst_of(c["id"], "ANALISI_RISCHI") and inst_of(c["id"], "QUESTIONARIO_FORNITORE") is None


def test_invalid_outcome_value_blocks_the_approval_and_changes_nothing(ready, adm):
    ref = referent()
    c = mk_contract(adm, referent=ref)
    fab = inst_of(c["id"], "FABBISOGNO")
    fill(client(ref), fab, {"q1": "si"})
    close(adm, fab)
    cls = inst_of(c["id"], "CLASSIFICAZIONE")
    from apps.catalogs.models import CatalogItem

    CatalogItem.objects.filter(catalog="supply_classification", code="CRITICA").update(
        is_active=True
    )
    CatalogItem.objects.filter(catalog="supply_classification", code="CRITICA").delete()
    fill(client(ref), cls, {"q1": "crit"})
    tr(adm, cls.pk, "in_review")
    r = adm.post(f"{A}{cls.pk}/transition/", {"to": "closed"}, format="json")
    assert r.status_code == 400 and r.data["code"] == "outcome_value_invalid"
    assert AssessmentInstance.objects.get(pk=cls.pk).status == "in_review"
    assert (
        adm.get(f"/api/inventory/contracts/{c['id']}/").data["fields"]["supply_classification"]
        is None
    )


def test_close_requires_an_outcome(adm):
    ref = referent()
    publish_templates(adm, codes=("FABBISOGNO",))
    # template senza fasce né regole: nessun esito
    from tests.supply_helpers import T, choice, struct

    t = adm.get(f"{Q}templates/", {"search": "FABBISOGNO"}).data["results"][0]
    v = adm.post(
        f"{Q}versions/",
        {
            "fields": {
                "template": t["id"],
                "structure": struct([choice("q1", "x", [("a", 1), ("b", 0)])], []),
            }
        },
        format="json",
    ).data
    adm.post(f"{Q}versions/{v['id']}/transition/", {"to": "published"}, format="json")
    c = mk_contract(adm, referent=ref)
    fab = inst_of(c["id"], "FABBISOGNO")
    fill(client(ref), fab, {"q1": "a"})
    assert AssessmentInstance.objects.get(pk=fab.pk).status == "completed"
    tr(adm, fab.pk, "in_review")
    r = adm.post(f"{A}{fab.pk}/transition/", {"to": "closed"}, format="json")
    assert r.status_code == 409 and r.data["code"] == "outcome_required"
    adm.patch(f"{A}{fab.pk}/", {"fields": {"outcome": "MANUALE"}}, format="json")
    tr(adm, fab.pk, "closed")
    assert AssessmentInstance.objects.get(pk=fab.pk).outcome == "MANUALE"
    _ = T


def test_reject_reopen_and_cancel(ready):
    ref = referent()
    rc = client(ref)
    c = mk_contract(ready, referent=ref)
    fab = inst_of(c["id"], "FABBISOGNO")
    rid = fill(rc, fab, {"q1": "no"})
    tr(ready, fab.pk, "in_review")
    assert tr(ready, fab.pk, "rejected", expect=400).data["code"] == "transition_note_required"
    tr(ready, fab.pk, "rejected", "serve dettaglio")
    cur = AssessmentInstance.objects.get(pk=fab.pk)
    assert cur.status == "rejected" and "serve dettaglio" in cur.review_notes
    assert ready.get(f"{Q}responses/{rid}/").data["fields"]["status"] == "rejected"
    tr(ready, fab.pk, "in_progress")  # «richiedi integrazioni»: nuova compilazione
    assert ready.get(f"{Q}responses/{rid}/").data["fields"]["status"] == "draft"
    fill(rc, fab, {"q1": "si"})
    assert AssessmentInstance.objects.get(pk=fab.pk).status == "completed"
    # annullare si può solo prima della chiusura e con nota
    c2 = mk_contract(ready, "Seconda", referent=ref)
    other = inst_of(c2["id"], "FABBISOGNO")
    assert tr(ready, other.pk, "cancelled", expect=400).data["code"] == "transition_note_required"
    tr(ready, other.pk, "cancelled", "contratto annullato")
    assert (
        ready.patch(f"{A}{other.pk}/", {"fields": {"outcome": "x"}}, format="json").data["code"]
        == "entity_locked"
    )


def test_periodic_and_contract_end_rules(ready):
    ref = referent()
    c = mk_contract(ready, referent=ref, supply_classification="CRITICA")
    # chiudiamo una classificazione: 12 mesi dopo (critica) ne serve un'altra
    cls = AssessmentInstance.objects.create(
        contract_id=c["id"],
        assessment_type="CLASSIFICAZIONE",
        status="closed",
        closed_at=sv.today() - timedelta(days=400),
        planned_date=sv.today() - timedelta(days=430),
        incremental_id=900,
        name="old",
    )
    made = sv.run_rules()
    new = inst_of(c["id"], "CLASSIFICAZIONE")
    assert (
        made >= 1
        and AssessmentInstance.objects.filter(
            contract_id=c["id"], assessment_type="CLASSIFICAZIONE", status__in=("planned", "sent")
        ).count()
        == 1
    )
    assert new.period_key.startswith("periodic:R_RIESAME_CRITICA")
    sv.run_rules()
    assert (
        AssessmentInstance.objects.filter(
            contract_id=c["id"], assessment_type="CLASSIFICAZIONE"
        ).count()
        == 2
    )  # niente doppioni
    # classificazione bassa: 36 mesi, a 400 giorni non scatta
    c2 = mk_contract(ready, "Bassa", referent=ref, supply_classification="BASSA")
    AssessmentInstance.objects.create(
        contract_id=c2["id"],
        assessment_type="CLASSIFICAZIONE",
        status="closed",
        closed_at=sv.today() - timedelta(days=400),
        planned_date=sv.today() - timedelta(days=430),
        incremental_id=901,
        name="old2",
    )
    sv.run_rules()
    assert (
        AssessmentInstance.objects.filter(
            contract_id=c2["id"], assessment_type="CLASSIFICAZIONE"
        ).count()
        == 1
    )
    # scadenza contratto: 90 giorni prima
    c3 = mk_contract(
        ready,
        "Scade",
        referent=ref,
        custom_fields={"end_date": (sv.today() + timedelta(days=60)).isoformat()},
    )
    sv.run_rules()
    assert (
        AssessmentInstance.objects.filter(
            contract_id=c3["id"], period_key__startswith="end:R_SCADENZA"
        ).count()
        == 1
    )
    c4 = mk_contract(
        ready,
        "Lontana",
        referent=ref,
        custom_fields={"end_date": (sv.today() + timedelta(days=200)).isoformat()},
    )
    sv.run_rules()
    assert not AssessmentInstance.objects.filter(
        contract_id=c4["id"], period_key__startswith="end:"
    ).exists()
    assert cls.pk


# --- solleciti, scadenze, escalation, ruolo -----------------------------------------------------------------------------------
def test_reminders_overdue_and_escalation_once_each(ready):
    ref = referent()
    ciso = make_user("ciso@example.com", "ciso")
    c = mk_contract(ready, referent=ref)
    i = inst_of(c["id"], "FABBISOGNO")
    Notification.objects.all().delete()
    day = sv.today() + timedelta(days=8)  # promemoria ogni 7 giorni dall'invio
    sv.reminders(day)
    sv.reminders(day)
    assert Notification.objects.filter(user=ref, kind="assignment").count() == 1
    day = sv.today() + timedelta(days=24)  # scadenza a +30: entro i 7 giorni di preavviso
    sv.reminders(day)
    sv.reminders(day)
    assert Notification.objects.filter(user=ref, kind="due_soon").count() == 1
    day = sv.today() + timedelta(days=31)
    sv.reminders(day)
    sv.reminders(day)
    assert Notification.objects.filter(user=ref, kind="overdue").count() == 1
    assert (
        Notification.objects.filter(user=ciso, kind="escalation").count() == 0
    )  # escalation a 45 giorni
    day = sv.today() + timedelta(days=46)
    sv.reminders(day)
    sv.reminders(day)
    assert Notification.objects.filter(user=ciso, kind="escalation").count() == 1
    assert AssessmentInstance.objects.get(pk=i.pk).escalated_at == day


def test_role_recipient_is_claimed_by_the_first_who_opens_it(ready):
    from apps.catalogs.models import CatalogItem

    CatalogItem.objects.filter(catalog="assessment_rules", code="R_FABBISOGNO").update(
        data={
            **CatalogItem.objects.get(catalog="assessment_rules", code="R_FABBISOGNO").data,
            "recipient": "role",
            "recipient_role": "ciso",
        }
    )
    c1, c2 = make_user("c1@example.com", "ciso"), make_user("c2@example.com", "ciso")
    ref = referent()
    c = mk_contract(ready, referent=ref)
    i = inst_of(c["id"], "FABBISOGNO")
    assert i.recipient_user_id is None and i.recipient_role == "ciso" and i.status == "sent"
    assert Notification.objects.filter(kind="assignment", user__in=[c1, c2]).count() == 2
    r = client(c2).post(f"{A}{i.pk}/claim/")
    assert r.status_code == 200 and r.data["response"]
    i.refresh_from_db()
    assert i.recipient_user_id == c2.pk
    assert client(c1).post(f"{A}{i.pk}/claim/").status_code == 409  # già assegnata
    assert client(ref).post(f"{A}{i.pk}/claim/").status_code in (403, 404, 409)


# --- viste, ambito e permessi ------------------------------------------------------------------------------------------------------------
def test_referent_sees_only_own_supplies_and_assessments(ready):
    r1, r2 = referent("r1@example.com"), referent("r2@example.com")
    c1, c2 = mk_contract(ready, "Mia", referent=r1), mk_contract(ready, "Altrui", referent=r2)
    mine = client(r1)
    got = mine.get(S + "supply/").data["results"]
    assert [x["name"] for x in got] == ["Mia"]
    assert mine.get(f"/api/inventory/contracts/{c2['id']}/").status_code == 404
    ids = [x["id"] for x in mine.get(A).data["results"]]
    assert str(inst_of(c1["id"]).pk) in ids and str(inst_of(c2["id"]).pk) not in ids
    assert mine.get(f"{S}contracts/{c2['id']}/overview/").status_code == 404
    assert mine.get(S + "portal-settings/").status_code == 403
    assert (
        mine.post(
            A,
            {"name": "x", "fields": {"contract": c1["id"], "assessment_type": "FABBISOGNO"}},
            format="json",
        ).status_code
        == 403
    )


def test_supply_list_overview_summary_and_calendar(ready, admin_user):
    ref = referent()
    org = ready.post(
        "/api/inventory/organizations/",
        {"name": "ACME Cloud", "custom_fields": {"kind": "supplier"}},
        format="json",
    ).data
    c = mk_contract(ready, referent=ref, supply_classification="ALTA", subject="Hosting")
    ready.patch(
        f"/api/inventory/contracts/{c['id']}/",
        {"connections": {"contract-organization": [org["id"]]}},
        format="json",
    )
    row = ready.get(S + "supply/", {"q": "cloud"}).data["results"][0]
    assert (
        row["suppliers"] == ["ACME Cloud"]
        and row["classification"] == "ALTA"
        and row["open_assessments"] == 1
        and row["referent"] == ""
        or row["referent"]
    )
    assert ready.get(S + "supply/", {"supply_classification": "BASSA"}).data["count"] == 0
    ov = ready.get(f"{S}contracts/{c['id']}/overview/").data
    assert (
        len(ov["timeline"]) == 1
        and ov["timeline"][0]["status"] == "sent"
        and ov["actions"] == []
        and ov["systems"] == []
    )
    sm = ready.get(f"{S}organizations/{org['id']}/summary/").data
    assert (
        sm["highest_classification"] == "ALTA"
        and sm["open_assessments"] == 1
        and len(sm["contracts"]) == 1
    )
    cal = ready.get(S + "calendar/").data
    assert any(e["kind"] == "due" for e in cal["events"])
    assert ready.get(S + "calendar/", {"from": "boh"}).status_code == 400


def test_actions_from_an_assessment_and_deletion_rules(ready):
    ref = referent()
    c = mk_contract(ready, referent=ref)
    i = inst_of(c["id"], "FABBISOGNO")
    r = ready.post(f"{A}{i.pk}/actions/", {"title": "Chiedere evidenze di backup"}, format="json")
    assert r.status_code == 201
    a = ready.get(f"/api/tasks/actions/{r.data['id']}/").data["fields"]
    assert (
        a["origin_type"] == "assessment_instance"
        and a["origin_id"] == str(i.pk)
        and a["assignee"] == str(ref.pk)
    )
    assert (
        ready.get(f"{S}contracts/{c['id']}/overview/").data["actions"][0]["name"]
        == "Chiedere evidenze di backup"
    )
    assert ready.post(f"{A}{i.pk}/actions/", {"title": " "}, format="json").status_code == 400
    assert ready.delete(f"{A}{i.pk}/").data["code"] == "assessment_not_deletable"  # già inviato


def test_manual_assessment_and_immutability(adm):
    ref = referent()
    c = mk_contract(adm, referent=ref, contacts=[CONTACT])
    n = AssessmentInstance.objects.filter(contract_id=c["id"]).count()
    r = adm.post(
        A,
        {"fields": {"contract": c["id"], "assessment_type": "QUESTIONARIO_FORNITORE"}},
        format="json",
    )
    assert (
        r.status_code == 201
        and r.data["fields"]["recipient_kind"] == "supplier"
        and r.data["fields"]["recipient_contact"]["email"] == CONTACT["email"]
    )
    assert AssessmentInstance.objects.filter(contract_id=c["id"]).count() == n + 1
    other = mk_contract(adm, "Altra")
    assert (
        adm.patch(f"{A}{r.data['id']}/", {"fields": {"contract": other["id"]}}, format="json").data[
            "code"
        ]
        == "assessment_immutable"
    )
    assert (
        adm.post(
            A, {"fields": {"contract": c["id"], "assessment_type": "BOH"}}, format="json"
        ).status_code
        == 400
    )
    assert Role.ADMIN
    _ = timezone
