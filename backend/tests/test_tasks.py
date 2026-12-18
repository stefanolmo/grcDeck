from datetime import date, timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from apps.entities.models import Revision
from apps.entities.registry import get_spec
from apps.jobs import runner
from apps.notifications.models import Notification, NotificationSettings
from apps.tasks import actions as logic
from apps.tasks.models import Action
from tests.conftest import make_user

pytestmark = pytest.mark.django_db
A = "/api/tasks/actions/"
HW = "/api/inventory/hardware/"
ORG = "/api/inventory/organizations/"


@pytest.fixture
def adm(api, admin_user):
    api.force_authenticate(admin_user)
    return api


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def new(c, name="Fare qualcosa", **fields):
    r = c.post(A, {"name": name, "fields": fields}, format="json")
    assert r.status_code == 201, r.data
    return r.data


def go(c, aid, to, note=""):
    return c.post(f"{A}{aid}/transition/", {"to": to, "note": note}, format="json")


def status(c, aid):
    return c.get(f"{A}{aid}/").data["fields"]["status"]


# --- calcoli puri -------------------------------------------------------------------------
def test_add_months_clamps_to_end_of_shorter_months():
    assert logic.add_months(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert logic.add_months(date(2028, 1, 31), 1) == date(2028, 2, 29)
    assert logic.add_months(date(2027, 11, 15), 3) == date(2028, 2, 15)
    assert logic.add_months(date(2027, 3, 10), 12) == date(2028, 3, 10)


def test_next_due_keeps_the_rhythm_and_skips_past_dates():
    today = date(2027, 6, 1)
    assert logic.next_due_date(date(2027, 5, 10), 3, today) == date(2027, 8, 10)
    assert logic.next_due_date(date(2026, 1, 10), 3, today) == date(
        2027, 7, 10
    )  # in ritardo di anni: salta al futuro
    assert logic.next_due_date(date(2027, 3, 1), 3, today) == date(
        2027, 9, 1
    )  # 1 giugno non è futuro (== oggi)


# --- creazione e campi --------------------------------------------------------------------------
def test_create_defaults_code_and_validation(adm):
    a = new(adm)
    assert (
        a["code"] == "AZ-0001"
        and a["fields"]["status"] == "open"
        and a["fields"]["action_type"] == "generica"
    )
    assert new(adm, "b")["code"] == "AZ-0002"
    assert (
        adm.post(A, {"name": "x", "fields": {"progress": 120}}, format="json").data["reason"]
        == "out_of_range"
    )
    assert (
        adm.post(A, {"name": "x", "fields": {"action_type": "BOH"}}, format="json").status_code
        == 400
    )
    assert (
        adm.post(A, {"name": "x", "fields": {"status": "verified"}}, format="json").data["code"]
        == "field_readonly"
    )
    assert (
        adm.post(A, {"name": "x", "fields": {"origin_type": "hardware"}}, format="json").data[
            "code"
        ]
        == "field_readonly"
    )
    assert (
        adm.post(A, {"name": "x", "fields": {"recurrence_months": 0}}, format="json").status_code
        == 400
    )


# --- stati e guard ------------------------------------------------------------------------------
def test_normal_lifecycle_with_completion_guard(adm):
    a = new(adm)
    assert go(adm, a["id"], "in_progress").status_code == 200
    r = go(adm, a["id"], "completed")
    assert r.data["code"] == "action_needs_evidence_or_note"
    r = go(adm, a["id"], "completed", "fatto, vedi ticket")
    assert r.status_code == 200 and r.data["fields"]["progress"] == 100
    assert r.data["fields"]["completed_at"] == timezone.localdate().isoformat()
    # stesso passaggio e valori calcolati in un'unica versione
    rev = Revision.objects.get(entity_type="action", entity_id=a["id"], version=r.data["version"])
    assert (
        rev.action == "transition"
        and "fields.progress" in rev.changes
        and "fields.completed_at" in rev.changes
    )


def test_completion_accepts_evidence_instead_of_note(adm):
    f = adm.post(
        "/api/files/", {"file": SimpleUploadedFile("prova.txt", b"contenuto")}, format="multipart"
    ).data
    a = new(adm)
    r = adm.patch(f"{A}{a['id']}/", {"fields": {"evidence": [f["id"]]}}, format="json")
    assert r.data["fields"]["evidence"][0]["name"] == "prova.txt"
    assert go(adm, a["id"], "completed").status_code == 200
    assert adm.patch(
        f"{A}{a['id']}/", {"fields": {"evidence": ["non-un-uuid"]}}, format="json"
    ).status_code in (400, 409)


def test_suspend_resume_cancel_needs_note(adm):
    a = new(adm)
    assert (
        go(adm, a["id"], "suspended").status_code == 200
        and go(adm, a["id"], "in_progress").status_code == 200
    )
    assert go(adm, a["id"], "cancelled").data["code"] == "transition_note_required"
    assert go(adm, a["id"], "cancelled", "non più necessaria").status_code == 200
    assert go(adm, a["id"], "completed", "x").data["code"] == "transition_not_allowed"


def test_verifier_cannot_be_the_assignee(adm, admin_user):
    worker = make_user("w@example.com", "contributor")
    a = new(adm, assignee=str(worker.pk))
    go(adm, a["id"], "completed", "ok")
    c = client(type(worker).objects.get(pk=worker.pk))
    adm.put(
        "/api/roles/contributor/permissions/",
        {"permissions": {"action": ["view", "edit", "transition"]}},
        format="json",
    )
    c = client(type(worker).objects.get(pk=worker.pk))
    assert go(c, a["id"], "verified").data["code"] == "action_verifier_is_assignee"
    r = go(adm, a["id"], "verified")  # un altro (l'admin) può
    assert r.status_code == 200
    assert r.data["fields"]["verified_by"] == str(admin_user.pk) and r.data["fields"]["verified_at"]


def test_verified_and_cancelled_are_locked_but_diary_still_works(adm):
    a = new(adm)
    go(adm, a["id"], "completed", "ok")
    go(adm, a["id"], "verified")
    r = adm.patch(f"{A}{a['id']}/", {"name": "nuovo nome"}, format="json")
    assert r.status_code == 409 and r.data["code"] == "entity_locked"
    r = adm.post(
        f"{A}{a['id']}/updates/", {"text": "verifica archiviata", "progress": 10}, format="json"
    )
    assert r.status_code == 201
    assert (
        adm.get(f"{A}{a['id']}/").data["fields"]["progress"] == 100
    )  # l'avanzamento non si tocca su azione bloccata


def test_reopen_needs_note_and_the_approve_permission(adm):
    a = new(adm)
    go(adm, a["id"], "completed", "ok")
    go(adm, a["id"], "verified")
    contributor = client(make_user("c@example.com", "contributor"))
    adm.put(
        "/api/roles/contributor/permissions/",
        {"permissions": {"action": ["view", "edit", "transition"]}},
        format="json",
    )
    contributor = client(make_user("c2@example.com", "contributor"))
    assert go(contributor, a["id"], "in_progress", "riapro").status_code == 403  # manca `approve`
    assert go(adm, a["id"], "in_progress").data["code"] == "transition_note_required"
    ciso = client(make_user("ciso@example.com", "ciso"))
    r = go(ciso, a["id"], "in_progress", "emerso un difetto")
    assert (
        r.status_code == 200
        and r.data["fields"]["verified_by"] is None
        and r.data["fields"]["completed_at"] is None
    )
    # annullata → riaperta (aperta), stessa autorizzazione
    b = new(adm, "b")
    go(adm, b["id"], "cancelled", "errore")
    assert go(adm, b["id"], "open").data["code"] == "transition_note_required"
    assert (
        go(client(make_user("c3@example.com", "contributor")), b["id"], "open", "x").status_code
        == 403
    )
    assert go(ciso, b["id"], "open", "serve ancora").status_code == 200


# --- ricorrenza ---------------------------------------------------------------------------------
def test_recurring_action_generates_the_next_occurrence_on_completion(adm):
    org = adm.post(ORG, {"name": "IT", "custom_fields": {"kind": "department"}}, format="json").data
    u = make_user("resp@example.com")
    due = (timezone.localdate() + timedelta(days=5)).isoformat()
    a = adm.post(
        A,
        {
            "name": "Revisione periodica",
            "fields": {
                "action_type": "adempimento_normativo",
                "assignee": str(u.pk),
                "due_date": due,
                "recurrence_months": 3,
                "priority": "ALTA",
            },
            "connections": {"action-organization": [org["id"]]},
        },
        format="json",
    ).data
    go(adm, a["id"], "completed", "fatto")
    items = adm.get(A).data["results"]
    assert len(items) == 2
    nxt = next(x for x in items if x["id"] != a["id"])
    expected = logic.next_due_date(date.fromisoformat(due), 3, timezone.localdate()).isoformat()
    f = nxt["fields"]
    assert f["due_date"] == expected and f["status"] == "open" and f["recurrence_of"] == a["code"]
    assert (
        f["assignee"] == str(u.pk)
        and f["priority"] == "ALTA"
        and f["evidence"] == []
        and f["progress"] is None
    )
    assert f["recurrence_months"] == 3 and f["completed_at"] is None
    assert nxt["connections"]["action-organization"] == [org["id"]]
    go(adm, nxt["id"], "completed", "ancora")
    assert adm.get(A).data["count"] == 3  # la catena continua


def test_no_next_occurrence_without_recurrence_or_due_date(adm):
    a = new(adm, due_date="2027-01-01")
    go(adm, a["id"], "completed", "ok")
    b = new(adm, recurrence_months=6)  # ricorrenza senza scadenza: nessuna occorrenza
    go(adm, b["id"], "completed", "ok")
    assert adm.get(A).data["count"] == 2


# --- origine ----------------------------------------------------------------------------------------
def test_create_from_origin_sets_read_only_origin_and_shows_it_in_relations(adm, admin_user):
    hw = adm.post(HW, {"name": "Server X"}, format="json").data
    act = logic.create_from_origin(
        admin_user,
        origin_type="hardware",
        origin_id=hw["id"],
        title="Aggiorna firmware",
        action_type="misura_trattamento",
        priority="ALTA",
        due_date="2027-05-01",
    )
    d = adm.get(f"{A}{act.pk}/").data
    assert (
        d["fields"]["origin_type"] == "hardware"
        and d["fields"]["origin_label"] == "HW-001 Server X"
    )
    assert (
        d["fields"]["priority_source"] == "manual"
        and d["fields"]["action_type"] == "misura_trattamento"
    )
    rel = adm.get(f"{A}{act.pk}/relations/").data
    origin = next(r for r in rel if r["key"] == "origin")
    assert (
        origin["items"][0]["name"] == "Server X"
        and origin["items"][0]["path"] == "/inventory/hardware"
    )
    assert origin["items"][0]["id"] == hw["id"]
    from apps.core.exceptions import ApiError

    with pytest.raises(ApiError):
        logic.create_from_origin(admin_user, origin_type="nope", origin_id=hw["id"], title="x")
    import uuid

    with pytest.raises(ApiError):
        logic.create_from_origin(
            admin_user, origin_type="hardware", origin_id=uuid.uuid4(), title="x"
        )


def test_custom_origin_types_can_be_registered(adm, admin_user):
    from apps.entities import origins

    origins.register_origin(
        "treatment_item",
        lambda i: {"label": "Riga di piano", "code": "TI-1", "path": "/risk/plans"},
    )
    act = logic.create_from_origin(
        admin_user,
        origin_type="treatment_item",
        origin_id="11111111-1111-1111-1111-111111111111",
        title="m",
    )
    rel = adm.get(f"{A}{act.pk}/relations/").data
    assert rel[0]["items"][0]["code"] == "TI-1"


# --- priorità --------------------------------------------------------------------------------------------
def test_priority_source_manual_vs_inherited(adm, admin_user):
    a = new(adm)
    assert a["fields"]["priority_source"] is None
    d = adm.patch(f"{A}{a['id']}/", {"fields": {"priority": "MEDIA"}}, format="json").data
    assert d["fields"]["priority_source"] == "manual"
    obj = Action.objects.get(pk=a["id"])
    logic.set_inherited_priority(obj, "BASSA")
    assert (
        adm.get(f"{A}{a['id']}/").data["fields"]["priority"] == "MEDIA"
    )  # la scelta manuale prevale
    b = Action.objects.get(pk=new(adm, "b")["id"])
    logic.set_inherited_priority(b, "ALTA")
    f = adm.get(f"{A}{b.pk}/").data["fields"]
    assert f["priority"] == "ALTA" and f["priority_source"] == "inherited"


# --- ambito, filtri, calendario ----------------------------------------------------------------------------
def test_assigned_scope_and_mine_filters(adm):
    me = make_user("me@example.com", "contributor")
    other = make_user("other@example.com", "contributor")
    adm.put(
        "/api/roles/contributor/permissions/",
        {
            "permissions": {"action": ["view", "edit"]},
            "scopes": {"action": {"view": "assigned", "edit": "assigned"}},
        },
        format="json",
    )
    mine = new(adm, "mia", assignee=str(me.pk))
    new(adm, "altrui", assignee=str(other.pk))
    new(adm, "nessuno")
    c = client(type(me).objects.get(pk=me.pk))
    assert [x["name"] for x in c.get(A).data["results"]] == [
        "mia"
    ]  # «assegnati a me» include l'assegnatario
    assert c.patch(f"{A}{mine['id']}/", {"name": "mia2"}, format="json").status_code == 200
    assert [x["name"] for x in adm.get(A, {"assigned_to": "me"}).data["results"]] == []
    c2 = client(type(other).objects.get(pk=other.pk))
    assert [x["name"] for x in c2.get(A, {"assigned_to": "me"}).data["results"]] == ["altrui"]


def test_unit_filter_and_scope_via_action_organization(adm):
    org = adm.post(ORG, {"name": "IT", "custom_fields": {"kind": "department"}}, format="json").data
    me = make_user("unit@example.com", "owner")
    adm.post(
        "/api/inventory/people/",
        {
            "name": "Io",
            "fields": {"user": str(me.pk)},
            "connections": {"person-organization": [org["id"]]},
        },
        format="json",
    )
    a = adm.post(
        A,
        {"name": "della mia unità", "connections": {"action-organization": [org["id"]]}},
        format="json",
    ).data
    new(adm, "senza unità")
    c = client(type(me).objects.get(pk=me.pk))
    assert [x["name"] for x in c.get(A, {"unit": "mine"}).data["results"]] == ["della mia unità"]
    # ruolo seed «owner»: vede tutto ma modifica solo la propria articolazione
    assert c.get(A).data["count"] == 2
    assert c.patch(f"{A}{a['id']}/", {"name": "x"}, format="json").status_code == 200
    other = adm.get(A, {"search": "senza"}).data["results"][0]["id"]
    assert c.patch(f"{A}{other}/", {"name": "x"}, format="json").status_code == 403


def test_date_range_and_status_in_filters(adm):
    new(adm, "a", due_date="2027-03-05")
    new(adm, "b", due_date="2027-03-20")
    done = new(adm, "c", due_date="2027-03-10")
    go(adm, done["id"], "completed", "ok")
    r = adm.get(A, {"f.due_date__gte": "2027-03-01", "f.due_date__lte": "2027-03-15"})
    assert sorted(x["name"] for x in r.data["results"]) == ["a", "c"]
    r = adm.get(A, {"f.status__in": "open,in_progress,suspended", "f.due_date__lte": "2027-03-31"})
    assert sorted(x["name"] for x in r.data["results"]) == ["a", "b"]
    assert adm.get(A, {"f.status__bad": "x"}).data["code"] == "invalid_filter"
    assert adm.get(A, {"f.action_type__gte": "x"}).data["code"] == "invalid_filter"


# --- diario ----------------------------------------------------------------------------------------------------------
def test_diary_assignee_without_edit_permission_can_add_and_updates_progress(adm):
    worker = make_user("wk@example.com", "viewer")
    a = new(adm, assignee=str(worker.pk))
    adm.put("/api/roles/viewer/permissions/", {"permissions": {"action": ["view"]}}, format="json")
    c = client(type(worker).objects.get(pk=worker.pk))
    assert c.patch(f"{A}{a['id']}/", {"name": "x"}, format="json").status_code == 403
    r = c.post(f"{A}{a['id']}/updates/", {"text": "iniziato", "progress": 30}, format="json")
    assert r.status_code == 201 and r.data["author"] == "wk@example.com"
    assert adm.get(f"{A}{a['id']}/").data["fields"]["progress"] == 30
    stranger = client(make_user("st@example.com", "viewer"))
    assert (
        stranger.post(f"{A}{a['id']}/updates/", {"text": "intruso"}, format="json").status_code
        == 403
    )
    assert stranger.get(f"{A}{a['id']}/updates/").status_code == 200  # lettura: chi vede l'azione
    adm.post(f"{A}{a['id']}/updates/", {"text": "secondo"}, format="json")
    assert [u["text"] for u in adm.get(f"{A}{a['id']}/updates/").data] == ["secondo", "iniziato"]


def test_diary_validation(adm):
    a = new(adm)
    assert (
        adm.post(f"{A}{a['id']}/updates/", {"text": "  "}, format="json").data["code"]
        == "invalid_update_text"
    )
    assert (
        adm.post(f"{A}{a['id']}/updates/", {"text": "x", "progress": 150}, format="json").data[
            "code"
        ]
        == "invalid_progress"
    )
    import uuid

    assert adm.get(f"{A}{uuid.uuid4()}/updates/").status_code == 404


# --- notifiche e scadenze -----------------------------------------------------------------------------------------------
def test_assignment_and_state_change_notify_the_right_people(adm, admin_user):
    u = make_user("ass@example.com")
    a = new(adm, assignee=str(u.pk))
    n = Notification.objects.filter(user=u, kind="assignment")
    assert (
        n.count() == 1
        and "AZ-0001" in n[0].title["it"]
        and n[0].link == f"/tasks/actions?open={a['id']}"
    )
    adm.patch(f"{A}{a['id']}/", {"name": "rinominata"}, format="json")
    assert n.count() == 1  # nessun nuovo avviso se l'assegnatario non cambia
    new(adm, "mia", assignee=str(admin_user.pk))
    assert not Notification.objects.filter(
        user=admin_user, kind="assignment"
    ).exists()  # non ci si notifica da soli
    go(adm, a["id"], "in_progress")
    assert Notification.objects.filter(user=u, kind="state_change").count() == 1


def test_deadline_job_notifies_once_and_skips_closed_actions(adm):
    NotificationSettings.objects.update_or_create(pk=1, defaults={"default_reminder_days": 7})
    u = make_user("dl@example.com")
    today = timezone.localdate()
    soon = new(
        adm, "in scadenza", assignee=str(u.pk), due_date=(today + timedelta(days=3)).isoformat()
    )
    late = new(adm, "scaduta", assignee=str(u.pk), due_date=(today - timedelta(days=2)).isoformat())
    far = new(adm, "lontana", assignee=str(u.pk), due_date=(today + timedelta(days=60)).isoformat())
    done = new(adm, "chiusa", assignee=str(u.pk), due_date=(today - timedelta(days=9)).isoformat())
    go(adm, done["id"], "completed", "ok")
    Notification.objects.all().delete()
    from apps.tasks.actions import deadlines_job

    deadlines_job({})
    kinds = sorted(Notification.objects.filter(user=u).values_list("kind", flat=True))
    assert kinds == ["due_soon", "overdue"]
    deadlines_job({})  # una sola volta
    assert Notification.objects.filter(user=u).count() == 2
    assert Action.objects.get(pk=far["id"]).due_notified_at is None
    assert (
        Action.objects.get(pk=soon["id"]).due_notified_at == today
        and Action.objects.get(pk=late["id"]).overdue_notified_at == today
    )


def test_deadlines_job_is_scheduled_daily():
    from apps.jobs.models import Schedule

    runner.ensure_default_schedules()
    s = Schedule.objects.get(key="tasks.deadlines")
    assert s.at_time.hour == 7 and s.kind == "tasks.deadlines"


# --- import/export ---------------------------------------------------------------------------------------------------------
def test_action_import_export_roundtrip(adm):
    u = make_user("imp@example.com")
    text = (
        "nome,campo:action_type,campo:assignee,campo:priority,campo:due_date,campo:recurrence_months\n"
        "Controllo log,adempimento_normativo,imp@example.com,ALTA,15/06/2027,6\n"
    )
    f = SimpleUploadedFile("a.csv", text.encode())
    r = adm.post("/api/importexport/entity:action/preview/", {"file": f}, format="multipart")
    assert r.data["summary"]["created"] == 1, r.data["results"]
    adm.post(f"/api/importexport/jobs/{r.data['id']}/confirm/", {}, format="json")
    d = adm.get(A).data["results"][0]
    assert (
        d["fields"]["assignee"] == str(u.pk)
        and d["fields"]["due_date"] == "2027-06-15"
        and d["fields"]["status"] == "open"
    )
    exp = adm.get("/api/importexport/entity:action/export/", {"fmt": "xlsx"})
    r2 = adm.post(
        "/api/importexport/entity:action/preview/",
        {"file": SimpleUploadedFile("e.xlsx", exp.content)},
        format="multipart",
    )
    assert r2.data["summary"]["unchanged"] == 1 and r2.data["summary"]["error"] == 0
    bad = adm.post(
        "/api/importexport/entity:action/preview/",
        {"file": SimpleUploadedFile("b.csv", b"nome,campo:status\nx,verified\n")},
        format="multipart",
    )
    assert (
        bad.data["code"] == "import_unknown_columns"
    )  # lo stato non si importa: si cambia con le transizioni


def test_meta_exposes_action_machine_fields_and_unit_support(adm):
    m = next(e for e in adm.get("/api/meta").data["entities"] if e["key"] == "action")
    assert m["module"] == "tasks" and m["unit_supported"] and "approve" in m["permissions"]
    assert m["list_fields"][:2] == ["action_type", "status"] and get_spec(
        "action"
    ).assigned_fields == ("assignee",)
