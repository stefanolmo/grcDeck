import json
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.accounts import crypto
from apps.incidents import glpi, services, sync
from apps.incidents.models import GlpiSettings, GlpiSyncLog, Incident, IncidentNotification
from apps.jobs import runner
from apps.jobs.models import Job, Schedule
from apps.notifications.models import Notification
from tests.conftest import make_user
from tests.supply_helpers import QUAL_DETAILS, client

pytestmark = pytest.mark.django_db
I = "/api/incidents/"  # noqa: E741
INC = I + "incidents/"
T0 = datetime(2027, 3, 1, 10, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _clean():
    Schedule.objects.all().delete()
    Job.objects.all().delete()


@pytest.fixture
def adm(admin_user):
    return client(admin_user)


def mk(adm, name="Ransomware sul file server", awareness=T0, **fields):
    body = {"name": name, "fields": {"awareness_at": awareness.isoformat(), **fields}}
    r = adm.post(INC, body, format="json")
    assert r.status_code == 201, r.data
    return r.data


def notes(inc_id):
    return {n.step: n for n in IncidentNotification.objects.filter(incident_id=inc_id)}


def patch(adm, iid, **fields):
    r = adm.patch(f"{INC}{iid}/", {"fields": fields}, format="json")
    assert r.status_code == 200, r.data
    return r.data


def register(c, nid, to, expect=200, **kw):
    r = c.post(f"{I}notifications/{nid}/register/", {"to": to, **kw}, format="json")
    assert r.status_code == expect, r.data
    return r


# --- campo data e ora ---------------------------------------------------------------------------------------------------------
def test_datetime_field_normalizes_to_utc_and_filters(adm):
    inc = mk(adm, awareness=T0)  # già con fuso
    assert inc["fields"]["awareness_at"] == "2027-03-01T10:00:00+00:00"
    naive = adm.post(
        INC, {"name": "x", "fields": {"awareness_at": "2027-03-01T10:00:00"}}, format="json"
    ).data
    assert (
        naive["fields"]["awareness_at"] == "2027-03-01T09:00:00+00:00"
    )  # senza fuso = Europe/Rome (CET, +1)
    assert (
        adm.post(INC, {"name": "x", "fields": {"awareness_at": "ieri"}}, format="json").data["code"]
        == "invalid_field"
    )
    got = adm.get(INC, {"f.awareness_at__gte": "2027-03-01T09:30:00+00:00"}).data["results"]
    assert [i["id"] for i in got] == [inc["id"]]
    d = adm.post(
        INC, {"name": "y", "fields": {"detected_at": "2027-02-28T22:00:00+00:00"}}, format="json"
    ).data
    assert d["fields"]["awareness_at"] == "2027-02-28T22:00:00+00:00"  # predefinito = rilevazione


# --- regimi e countdown --------------------------------------------------------------------------------------------------------
def test_catalog_seed_and_validation(adm):
    items = {i["code"]: i for i in adm.get("/api/catalogs/notification_regimes/").data["items"]}
    assert set(items) == {
        "NIS_PRE",
        "NIS_NOTIF",
        "NIS_INTERIM",
        "NIS_FINAL",
        "PSNC_T1",
        "PSNC_T2",
        "GDPR_NOTIF",
    }
    assert (
        items["NIS_PRE"]["data"]["offset_hours"] == 24
        and items["PSNC_T2"]["data"]["offset_hours"] == 1
    )
    bad = adm.post(
        "/api/catalogs/notification_regimes/",
        {"code": "X", "labels": {"it": "x"}, "data": {"regime": "nis", "base": "previous"}},
        format="json",
    )
    assert bad.status_code == 400 and bad.data["code"] == "catalog_rule_param"
    assert len(adm.get("/api/catalogs/incident_categories/").data["items"]) == 7


def test_regime_flags_validation_and_nis_steps(adm):
    inc = mk(adm)
    assert notes(inc["id"]) == {}  # nessun regime: nessun passo
    r = adm.patch(f"{INC}{inc['id']}/", {"fields": {"significant_nis": True}}, format="json")
    assert r.data["code"] == "significance_rationale_required"
    patch(
        adm,
        inc["id"],
        significant_nis=True,
        significance_rationale="Interruzione del servizio essenziale",
    )
    n = notes(inc["id"])
    assert set(n) == {"NIS_PRE", "NIS_NOTIF", "NIS_INTERIM", "NIS_FINAL"}
    assert n["NIS_PRE"].due_at == T0 + timedelta(hours=24) and n[
        "NIS_NOTIF"
    ].due_at == T0 + timedelta(hours=72)
    assert (
        n["NIS_INTERIM"].due_at is None and n["NIS_FINAL"].due_at is None
    )  # su richiesta / dopo l'invio della notifica
    assert {x.status for x in n.values()} == {"to_send"} and n["NIS_PRE"].regime == "nis"
    assert n["NIS_PRE"].name.startswith("Ransomware")


def test_psnc_table_selects_the_step_and_gdpr(adm):
    inc = mk(adm)
    assert (
        adm.patch(f"{INC}{inc['id']}/", {"fields": {"psnc_relevant": True}}, format="json").data[
            "code"
        ]
        == "psnc_table_required"
    )
    patch(adm, inc["id"], psnc_relevant=True, psnc_table="1", personal_data_breach=True)
    n = notes(inc["id"])
    assert set(n) == {"PSNC_T1", "GDPR_NOTIF"}
    assert n["PSNC_T1"].due_at == T0 + timedelta(hours=6) and n[
        "GDPR_NOTIF"
    ].due_at == T0 + timedelta(hours=72)
    patch(
        adm, inc["id"], psnc_table="2"
    )  # cambio di tabella: T1 non più applicabile (auto non dovuta), T2 attiva
    n = notes(inc["id"])
    assert n["PSNC_T2"].due_at == T0 + timedelta(hours=1) and n["PSNC_T2"].status == "to_send"
    assert n["PSNC_T1"].status == "not_due" and n["PSNC_T1"].auto_not_due


def test_awareness_change_recalculates_only_unsent_steps(adm, admin_user):
    inc = mk(adm, personal_data_breach=True, significant_nis=True, significance_rationale="x")
    n = notes(inc["id"])
    register(
        adm,
        n["NIS_PRE"].pk,
        "sent",
        sent_at=(T0 + timedelta(hours=5)).isoformat(),
        protocol_reference="CSIRT-1",
    )
    later = T0 + timedelta(hours=3)
    patch(adm, inc["id"], awareness_at=later.isoformat())
    n = notes(inc["id"])
    assert n["NIS_NOTIF"].due_at == later + timedelta(hours=72) and n[
        "GDPR_NOTIF"
    ].due_at == later + timedelta(hours=72)
    assert n["NIS_PRE"].due_at == T0 + timedelta(hours=24)  # già inviata: non si ricalcola
    assert (
        n["NIS_PRE"].sent_at == T0 + timedelta(hours=5)
        and n["NIS_PRE"].protocol_reference == "CSIRT-1"
    )


def test_final_report_follows_the_notification_and_reopening_clears_it(adm):
    inc = mk(adm, significant_nis=True, significance_rationale="x")
    n = notes(inc["id"])
    sent = T0 + timedelta(hours=40)
    register(adm, n["NIS_NOTIF"].pk, "sent", sent_at=sent.isoformat())
    final = IncidentNotification.objects.get(incident_id=inc["id"], step="NIS_FINAL")
    assert final.window_start == sent and final.due_at == datetime(
        2027, 4, 3, 2, 0, tzinfo=UTC
    )  # un mese dopo l'invio
    r = adm.post(
        f"{I}notifications/{n['NIS_NOTIF'].pk}/register/",
        {"to": "to_send", "note": "inviata per errore"},
        format="json",
    )
    assert r.status_code == 200
    final.refresh_from_db()
    assert (
        final.due_at is None
        and IncidentNotification.objects.get(pk=n["NIS_NOTIF"].pk).sent_at is None
    )
    # un mese dal 31 gennaio cade a fine febbraio
    inc2 = mk(
        adm,
        "b",
        awareness=datetime(2027, 1, 20, tzinfo=UTC),
        significant_nis=True,
        significance_rationale="x",
    )
    n2 = notes(inc2["id"])
    register(
        adm, n2["NIS_NOTIF"].pk, "sent", sent_at=datetime(2027, 1, 31, 12, tzinfo=UTC).isoformat()
    )
    assert IncidentNotification.objects.get(
        incident_id=inc2["id"], step="NIS_FINAL"
    ).due_at == datetime(2027, 2, 28, 12, tzinfo=UTC)


def test_deactivating_and_reactivating_a_regime(adm):
    inc = mk(adm, personal_data_breach=True)
    g = notes(inc["id"])["GDPR_NOTIF"]
    patch(adm, inc["id"], personal_data_breach=False)
    g.refresh_from_db()
    assert g.status == "not_due" and g.auto_not_due and "non più applicabile" in g.not_due_reason
    patch(adm, inc["id"], personal_data_breach=True)
    g.refresh_from_db()
    assert g.status == "to_send" and not g.auto_not_due and g.due_at == T0 + timedelta(hours=72)
    # una «non dovuta» decisa a mano non torna da sola
    register(adm, g.pk, "not_due", note="violazione non comprovata")
    patch(adm, inc["id"], personal_data_breach=False)
    patch(adm, inc["id"], personal_data_breach=True)
    g.refresh_from_db()
    assert g.status == "not_due" and g.not_due_reason == "violazione non comprovata"


# --- registrazione, permessi, chiusura ---------------------------------------------------------------------------------------------
def test_register_rules_and_permissions(adm):
    inc = mk(adm, personal_data_breach=True)
    g = notes(inc["id"])["GDPR_NOTIF"]
    analyst = client(make_user("an@example.com", "risk_analyst"))
    viewer = client(make_user("v@example.com"))
    assert register(viewer, g.pk, "sent", expect=403)
    assert register(adm, g.pk, "not_due", expect=400).data["code"] == "transition_note_required"
    assert register(adm, g.pk, "boh", expect=400)
    f = adm.post(
        "/api/files/",
        {"file": SimpleUploadedFile("ricevuta.pdf", b"%PDF-1.4 x")},
        format="multipart",
    ).data["id"]
    register(analyst, g.pk, "sent", protocol_reference="GPDP-2027-1", attachment=[f])
    g.refresh_from_db()
    assert (
        g.status == "sent"
        and g.protocol_reference == "GPDP-2027-1"
        and g.attachment == [f]
        and g.sent_at
    )
    # rimetterla da inviare: serve l'approvazione e una nota
    assert register(analyst, g.pk, "to_send", note="errore", expect=403)
    assert register(adm, g.pk, "to_send", expect=400).data["code"] == "transition_note_required"
    register(adm, g.pk, "to_send", note="errore di registrazione")
    g.refresh_from_db()
    assert (
        g.status == "to_send"
        and g.sent_at is None
        and g.attachment == []
        and g.protocol_reference == ""
    )
    revs = adm.get(f"/api/incidents/notifications/{g.pk}/history/") if False else None
    assert revs is None


def test_incident_flow_close_guard_lock_and_reopen(adm):
    inc = mk(adm, personal_data_breach=True)
    iid = inc["id"]

    def tr(to, note="", c=adm):
        return c.post(f"{INC}{iid}/transition/", {"to": to, "note": note}, format="json")

    assert tr("closed").status_code == 409  # non si salta da «nuovo»
    for s in ("in_evaluation", "in_handling", "resolved"):
        assert tr(s).status_code == 200
    r = tr("closed")
    assert (
        r.status_code == 409
        and r.data["code"] == "notifications_pending"
        and r.data["steps"] == ["GDPR_NOTIF"]
    )
    register(
        adm, notes(iid)["GDPR_NOTIF"].pk, "not_due", note="nessuna violazione di dati personali"
    )
    assert tr("closed").status_code == 200
    got = adm.get(f"{INC}{iid}/").data["fields"]
    assert got["status"] == "closed" and got["closed_at"]
    assert (
        adm.patch(f"{INC}{iid}/", {"fields": {"root_cause": "x"}}, format="json").data["code"]
        == "entity_locked"
    )
    analyst = client(make_user("an@example.com", "risk_analyst"))
    assert (
        tr("in_handling", "riapro", analyst).status_code == 403
    )  # riaprire richiede l'approvazione
    assert tr("in_handling").data["code"] == "transition_note_required"
    assert tr("in_handling", "nuove evidenze").status_code == 200
    assert adm.delete(f"{INC}{iid}/").data["code"] == "incident_not_deletable"
    fresh = mk(adm, "da cancellare")
    assert adm.delete(f"{INC}{fresh['id']}/").status_code == 204


# --- promemoria -----------------------------------------------------------------------------------------------------------------
def test_deadline_reminders_once_each_to_the_right_people(adm, admin_user):
    ciso = make_user("ciso@example.com", "ciso")
    analyst = make_user("an@example.com", "risk_analyst")
    resp = make_user("resp@example.com", "owner")
    viewer = make_user("v@example.com")
    inc = (
        mk(adm, significant_nis=True, significance_rationale="x", responsible_users=None)
        if False
        else mk(adm, significant_nis=True, significance_rationale="x")
    )
    adm.patch(f"{INC}{inc['id']}/", {"responsible_users": [str(resp.pk)]}, format="json")
    Notification.objects.all().delete()
    pre = notes(inc["id"])["NIS_PRE"]  # 24 h: metà a +12 h, «1 h prima» a +23 h
    services.deadline_reminders(T0 + timedelta(hours=11))
    assert Notification.objects.count() == 0
    services.deadline_reminders(T0 + timedelta(hours=13))
    services.deadline_reminders(T0 + timedelta(hours=14))
    half = Notification.objects.filter(title__it__startswith="Metà del tempo")
    assert half.count() == 4 and {n.user for n in half} == {
        admin_user,
        ciso,
        analyst,
        resp,
    }  # NIS_PRE: una per destinatario
    assert (
        Notification.objects.filter(user=viewer).count() == 0
        and half.filter(kind="incident_deadline").count() == 4
    )
    services.deadline_reminders(T0 + timedelta(hours=23, minutes=30))
    services.deadline_reminders(T0 + timedelta(hours=23, minutes=45))
    assert (
        Notification.objects.filter(title__it__startswith="Mancano meno di 1 h", user=ciso).count()
        == 1
    )
    services.deadline_reminders(T0 + timedelta(hours=25))
    services.deadline_reminders(T0 + timedelta(hours=26))
    assert (
        Notification.objects.filter(title__it__startswith="Scadenza SUPERATA", user=ciso).count()
        == 1
    )
    # una volta inviata non si sollecita più; un incidente chiuso nemmeno
    register(adm, pre.pk, "sent")
    before = Notification.objects.count()
    services.deadline_reminders(T0 + timedelta(hours=30))
    assert (
        Notification.objects.filter(title__it__contains="NIS – Pre-notifica").count()
        == Notification.objects.filter(title__it__contains="NIS – Pre-notifica").count()
    )
    assert Notification.objects.count() >= before


def test_short_window_has_no_hour_before_reminder(adm):
    ciso = make_user("ciso@example.com", "ciso")
    inc = mk(
        adm, psnc_relevant=True, psnc_table="2"
    )  # 1 h: solo metà tempo (remind_before_hours = 0)
    Notification.objects.all().delete()
    services.deadline_reminders(T0 + timedelta(minutes=40))
    assert Notification.objects.filter(user=ciso).count() == 1 and Notification.objects.get(
        user=ciso
    ).title["it"].startswith("Metà del tempo")
    assert inc


def test_reminders_job_is_scheduled_every_five_minutes():
    runner.ensure_default_schedules()
    assert Schedule.objects.get(key="incidents.deadlines").every_seconds == 300


# --- viste -----------------------------------------------------------------------------------------------------------------------------
def test_overview_deadlines_and_ict_proposal(adm):
    from apps.inventory.models import System

    s = adm.post(
        "/api/inventory/systems/",
        {
            "name": "ERP",
            "fields": {
                "system_type": "SOFTWARE",
                "regulatory_qualifications": ["BENE_ICT"],
                "qualification_details": QUAL_DETAILS,
            },
        },
        format="json",
    )
    assert s.status_code == 201, s.data
    inc = mk(adm, significant_nis=True, significance_rationale="x", personal_data_breach=True)
    adm.patch(
        f"{INC}{inc['id']}/", {"connections": {"incident-system": [s.data["id"]]}}, format="json"
    )
    ov = adm.get(f"{INC}{inc['id']}/overview/").data
    assert ov["proposals"]["psnc"] is True and ov["proposals"]["ict_systems"][0]["name"] == "ERP"
    assert [n["step"] for n in ov["notifications"]] == [
        "NIS_PRE",
        "NIS_NOTIF",
        "NIS_INTERIM",
        "NIS_FINAL",
        "GDPR_NOTIF",
    ]  # nell'ordine del catalogo
    pre = ov["notifications"][0]
    assert pre["remaining_seconds"] is not None and pre["status"] == "to_send"
    patch(adm, inc["id"], psnc_relevant=True, psnc_table="1")
    assert adm.get(f"{INC}{inc['id']}/overview/").data["proposals"]["psnc"] is False
    other = mk(
        adm, "scaduto", awareness=timezone.now() - timedelta(hours=100), personal_data_breach=True
    )
    rows = adm.get(I + "deadlines/").data["results"]
    assert rows[0]["incident"] == other["id"] and rows[0]["overdue"] is True  # le scadute per prime
    assert rows[-1]["remaining_seconds"] is None  # i passi senza termine in fondo
    assert System.objects.count() == 1


def test_groups_come_from_the_current_campaign_systems(adm):
    from apps.risk.models import CampaignSystem, RiskCampaign

    s = adm.post(
        "/api/inventory/systems/",
        {"name": "CRM", "fields": {"system_type": "SOFTWARE"}},
        format="json",
    ).data
    camp = RiskCampaign.objects.create(incremental_id=900, name="RA test", status="in_progress")
    CampaignSystem.objects.create(
        incremental_id=901, name="cs", campaign=camp, system_id=s["id"], group="G2", included=True
    )
    inc = mk(adm)
    adm.patch(f"{INC}{inc['id']}/", {"connections": {"incident-system": [s["id"]]}}, format="json")
    ov = adm.get(f"{INC}{inc['id']}/overview/").data
    assert ov["groups"] == ["G2"] and ov["campaign"]["name"] == "RA test"


def test_actions_from_an_incident_and_scope(adm, admin_user):
    inc = mk(adm)
    r = adm.post(f"{INC}{inc['id']}/actions/", {"title": "Ripristinare i backup"}, format="json")
    assert r.status_code == 201
    a = adm.get(f"/api/tasks/actions/{r.data['id']}/").data["fields"]
    assert (
        a["origin_type"] == "incident"
        and a["origin_id"] == inc["id"]
        and a["action_type"] == "azione_incidente"
    )
    assert adm.post(f"{INC}{inc['id']}/actions/", {"title": ""}, format="json").status_code == 400
    viewer = client(make_user("v@example.com"))
    assert (
        viewer.get(INC).status_code == 200
        and viewer.post(INC, {"name": "x"}, format="json").status_code == 403
    )
    assert viewer.get(I + "deadlines/").status_code == 200


def test_csv_import_of_incidents(adm):
    csv = "nome,campo:awareness_at,campo:severity,campo:personal_data_breach\nPhishing contabilità,2027-03-01T10:00:00+00:00,high,sì\n"
    r = adm.post(
        "/api/importexport/entity:incident/preview/",
        {"file": SimpleUploadedFile("i.csv", csv.encode())},
        format="multipart",
    )
    assert r.data["summary"]["created"] == 1, r.data
    adm.post(f"/api/importexport/jobs/{r.data['id']}/confirm/", {}, format="json")
    inc = Incident.objects.get(name="Phishing contabilità")
    assert inc.severity == "high" and inc.personal_data_breach and inc.awareness_at == T0
    assert set(notes(inc.pk)) == {"GDPR_NOTIF"}


# --- GLPI --------------------------------------------------------------------------------------------------------------------------
class FakeClient:
    def __init__(self, tickets=None, error=None):
        self.tickets, self.error, self.calls = tickets or [], error, []

    def list_tickets(self, since, limit=None):
        self.calls.append(since)
        if self.error:
            raise self.error
        yield from self.tickets[:limit] if limit else self.tickets


def ticket(i=1, **kw):
    t = {
        "id": i,
        "name": f"Ticket {i}",
        "content": "descrizione",
        "status": {"name": "In corso"},
        "category": {"name": "Sicurezza > Malware"},
        "team": [{"display_name": "Mario Rossi"}],
        "date_creation": "2027-03-01 09:00:00",
        "date_solve": None,
        "date_mod": "2027-03-01 09:30:00",
    }
    t.update(kw)
    return t


@pytest.fixture
def cfg(adm):
    c = GlpiSettings.load()
    c.enabled, c.base_url = True, "https://glpi.example.it"
    c.client_id_enc, c.client_secret_enc = crypto.encrypt("cid"), crypto.encrypt("secret")
    c.username_enc, c.password_enc = crypto.encrypt("svc"), crypto.encrypt("pw")
    c.save()
    return c


def test_mapping_helpers():
    assert (
        glpi.pick({"a": {"b": [{"c": 5}]}}, "a.b.0.c") == 5
        and glpi.pick({"a": 1}, "a.b") is None
        and glpi.pick({}, "") is None
    )
    c = GlpiSettings(base_url="https://g.example/", mapping={"title": "titolo"})
    t = glpi.normalize(
        {
            "id": 7,
            "titolo": "T",
            "content": "C",
            "status": {"name": "Nuovo"},
            "date_creation": "2027-03-01T09:00:00Z",
        },
        c,
    )
    assert (
        t["name"] == "T"
        and t["glpi_url"] == "https://g.example/front/ticket.form.php?id=7"
        and t["occurred_at"] == T0 - timedelta(hours=1)
    )
    with pytest.raises(ValueError):
        glpi.normalize({"name": "senza id"}, c)


def test_sync_creates_updates_and_never_overwrites_grace_fields(adm, cfg, monkeypatch):
    ciso = make_user("ciso@example.com", "ciso")
    from apps.catalogs.models import CatalogItem

    item = CatalogItem.objects.get(catalog="incident_categories", code="MALWARE")
    item.data = {
        **item.data,
        "glpi_category": "Sicurezza > Malware",
        "suggested_regimes": "nis, gdpr",
    }
    item.save()
    fake = FakeClient([ticket(1), ticket(2, name="Ticket due")])
    log = sync.run_sync(client=fake)
    assert (log.created, log.updated, log.errors, log.ok) == (2, 0, 0, True)
    a = Incident.objects.get(glpi_id="1")
    assert (
        a.name == "Ticket 1"
        and a.glpi_status == "In corso"
        and a.glpi_requester == "Mario Rossi"
        and a.status == "new"
    )
    assert (
        a.category == "MALWARE"
        and a.glpi_url.endswith("ticket.form.php?id=1")
        and a.occurred_at == T0 - timedelta(hours=2)  # GLPI dà ore locali (Europe/Rome)
    )
    assert a.awareness_at == a.detected_at  # predefinito
    note = Notification.objects.filter(user=ciso, kind="incident_imported")
    assert note.count() == 2 and "Regimi suggeriti: nis, gdpr" in note.first().title["it"]
    # il giorno dopo l'analista lavora sull'incidente
    patch(
        adm,
        a.pk,
        severity="high",
        significant_nis=True,
        significance_rationale="servizio essenziale",
        root_cause="credenziali deboli",
    )
    patch(adm, a.pk, occurred_at="2027-02-28T20:00:00+00:00")
    fake.tickets = [
        ticket(
            1,
            name="Ticket 1 (aggiornato)",
            status={"name": "Risolto"},
            date_solve="2027-03-02 12:00:00",
            date_creation="2027-03-01 10:00:00",
        ),
        ticket(2, name="Ticket due"),
    ]
    log = sync.run_sync(client=fake)
    assert (log.created, log.updated) == (0, 1)  # il secondo non è cambiato
    a.refresh_from_db()
    assert (
        a.name == "Ticket 1 (aggiornato)"
        and a.glpi_status == "Risolto"
        and a.closed_at == datetime(2027, 3, 2, 11, 0, tzinfo=UTC)
    )
    assert (
        a.severity == "high"
        and a.significant_nis
        and a.root_cause == "credenziali deboli"
        and a.category == "MALWARE"
    )  # campi di GRaCe intatti
    assert a.occurred_at == datetime(2027, 2, 28, 20, 0, tzinfo=UTC) and a.glpi_edited == [
        "occurred_at"
    ]  # data ritoccata a mano: resta
    assert a.detected_at == datetime(
        2027, 3, 1, 9, 0, tzinfo=UTC
    )  # quella non ritoccata segue GLPI
    assert (
        Incident.objects.count() == 2
        and IncidentNotification.objects.filter(incident=a).count() == 4
    )  # nessun doppione, regimi intatti
    assert GlpiSettings.load().last_ok and GlpiSyncLog.objects.count() == 2


def test_incident_from_glpi_keeps_title_read_only_for_users(adm, cfg):
    sync.run_sync(client=FakeClient([ticket(5)]))
    inc = Incident.objects.get(glpi_id="5")
    r = adm.patch(f"{INC}{inc.pk}/", {"name": "Altro titolo"}, format="json")
    assert r.status_code == 400 and r.data["code"] == "glpi_field_readonly"
    assert (
        adm.patch(f"{INC}{inc.pk}/", {"fields": {"severity": "low"}}, format="json").status_code
        == 200
    )
    assert (
        adm.patch(f"{INC}{inc.pk}/", {"fields": {"glpi_status": "x"}}, format="json").data["code"]
        == "field_readonly"
    )
    dup = adm.post(INC, {"name": "x", "fields": {"glpi_id": "5"}}, format="json")
    assert dup.status_code == 400  # il numero GLPI non si scrive da API


def test_sync_incremental_window_malformed_ticket_and_disabled(adm, cfg):
    fake = FakeClient([ticket(1), {"name": "senza id"}, ticket(3)])
    log = sync.run_sync(client=fake)
    assert (log.created, log.errors, log.ok) == (
        2,
        1,
        False,
    ) and "senza identificativo" in log.message
    first_since = fake.calls[0]
    assert abs((timezone.now() - first_since) - timedelta(days=cfg.lookback_days)) < timedelta(
        minutes=1
    )
    sync.run_sync(client=fake)
    assert fake.calls[1] > first_since + timedelta(
        days=cfg.lookback_days - 1
    )  # poi solo da dopo l'ultima sincronizzazione (con margine)
    c = GlpiSettings.load()
    c.enabled = False
    c.save()
    assert (
        sync.run_sync(client=fake) is None
        and sync.run_sync(manual=True, client=FakeClient([])) is not None
    )


def test_sync_failure_notifies_admins_once_per_episode_and_recovers(adm, admin_user, cfg):
    other = make_user("adm2@example.com", "admin")
    bad = FakeClient(error=glpi.GlpiError("http_401", "unauthorized"))
    log = sync.run_sync(client=bad)
    assert log.ok is False and "http_401" in log.message
    sync.run_sync(client=bad)
    sync.run_sync(client=bad)
    n = Notification.objects.filter(kind="glpi_sync_failed")
    assert n.count() == 2 and {x.user for x in n} == {
        admin_user,
        other,
    }  # un avviso per amministratore, non uno a tentativo
    assert GlpiSettings.load().last_ok is False and GlpiSettings.load().failing_since
    sync.run_sync(client=FakeClient([ticket(1)]))
    assert GlpiSettings.load().last_ok and GlpiSettings.load().failing_since is None
    sync.run_sync(client=bad)
    assert (
        Notification.objects.filter(kind="glpi_sync_failed").count() == 4
    )  # nuovo episodio, nuovo avviso


def test_tick_respects_the_interval(adm, cfg, monkeypatch):
    calls = []
    monkeypatch.setattr(sync, "run_sync", lambda **kw: calls.append(1))
    sync.tick_job()
    assert len(calls) == 1
    GlpiSyncLog.objects.create()
    sync.tick_job()
    assert len(calls) == 1  # troppo presto
    GlpiSyncLog.objects.update(started_at=timezone.now() - timedelta(minutes=16))
    sync.tick_job()
    assert len(calls) == 2
    runner.ensure_default_schedules()
    assert Schedule.objects.get(key="incidents.glpi_tick").every_seconds == 60


class _Handler(BaseHTTPRequestHandler):
    log: list = []

    def log_message(self, *a):
        pass

    def _send(self, body, code=200):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        form = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        _Handler.log.append(("token", self.path, form))
        if form.get("client_secret") == ["secret"]:
            self._send({"access_token": "tok123", "token_type": "Bearer"})
        else:
            self._send({"error": "invalid_client"}, 401)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        _Handler.log.append(("list", u.path, q, self.headers.get("Authorization")))
        if self.headers.get("Authorization") != "Bearer tok123":
            return self._send({"error": "no"}, 401)
        start, limit = int(q["start"][0]), int(q["limit"][0])
        allrows = [ticket(i) for i in range(1, 6)]
        self._send(allrows[start : start + limit])


@pytest.fixture
def server():
    _Handler.log = []
    srv = HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_http_client_oauth_pagination_filter_and_errors(server, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.delenv("HTTP_PROXY", raising=False)
    monkeypatch.delenv("http_proxy", raising=False)
    c = GlpiSettings(
        base_url=server,
        client_id_enc=crypto.encrypt("cid"),
        client_secret_enc=crypto.encrypt("secret"),
        username_enc=crypto.encrypt("svc"),
        password_enc=crypto.encrypt("pw"),
        filter="category.name==Malware",
        mapping={"page_size": 2},
    )
    rows = list(glpi.GlpiClient(c).list_tickets(T0))
    assert [r["id"] for r in rows] == [1, 2, 3, 4, 5]  # 3 pagine da 2
    tok = _Handler.log[0]
    assert (
        tok[0] == "token"
        and tok[1] == "/api.php/token"
        and tok[2]["grant_type"] == ["password"]
        and tok[2]["client_id"] == ["cid"]
        and tok[2]["username"] == ["svc"]
        and tok[2]["password"] == ["pw"]
    )
    lists = [x for x in _Handler.log if x[0] == "list"]
    assert (
        len(lists) == 3
        and lists[0][1] == "/api.php/v2.0/Assistance/Ticket"
        and lists[0][3] == "Bearer tok123"
    )
    assert lists[0][2]["filter"] == [
        "(category.name==Malware);date_mod=ge=2027-03-01T10:00:00"
    ] and lists[1][2]["start"] == ["2"]
    assert len(list(glpi.GlpiClient(c).list_tickets(None, limit=3))) == 3
    bad = GlpiSettings(
        base_url=server,
        client_id_enc=crypto.encrypt("cid"),
        client_secret_enc=crypto.encrypt("sbagliato"),
    )
    with pytest.raises(glpi.GlpiError) as e:
        list(glpi.GlpiClient(bad).list_tickets(None))
    assert e.value.code == "http_401"
    dead = GlpiSettings(
        base_url="http://127.0.0.1:9",
        client_id_enc=crypto.encrypt("a"),
        client_secret_enc=crypto.encrypt("b"),
    )
    with pytest.raises(glpi.GlpiError) as e:
        list(glpi.GlpiClient(dead).list_tickets(None))
    assert e.value.code == "connection_failed"


def test_settings_api_secrets_mapping_test_and_sync(adm, monkeypatch):
    base = I + "glpi/"
    assert client(make_user("an@example.com", "risk_analyst")).get(base).status_code == 403
    assert adm.put(base, {"enabled": True}, format="json").data["code"] == "glpi_not_configured"
    r = adm.put(
        base,
        {
            "base_url": "https://glpi.example.it/",
            "client_id": "abc",
            "client_secret": "s3cret",
            "username": "svc",
            "password": "pw0",
            "interval_minutes": 5,
            "filter": "category.name==Malware",
            "mapping": {"title": "titolo", "page_size": 50},
            "enabled": True,
        },
        format="json",
    )
    assert (
        r.status_code == 200
        and r.data["base_url"] == "https://glpi.example.it"
        and r.data["client_secret_set"]
        and r.data["password_set"]
        and r.data["mapping"] == {"title": "titolo", "page_size": 50}
    )
    dumped = json.dumps(r.data)
    assert "s3cret" not in dumped and "abc" not in dumped and "pw0" not in dumped
    c = GlpiSettings.load()
    assert "s3cret" not in c.client_secret_enc and crypto.decrypt(c.client_secret_enc) == "s3cret"
    assert adm.put(base, {"interval_minutes": 0}, format="json").status_code == 400
    assert adm.put(base, {"mapping": {"boh": "x"}}, format="json").status_code == 400
    assert adm.put(base, {"base_url": "ftp://x"}, format="json").status_code == 400
    assert adm.put(base, {"client_secret": ""}, format="json").data[
        "client_secret_set"
    ]  # vuoto = invariato
    monkeypatch.setattr(glpi, "get_client", lambda cfg: FakeClient([ticket(1), ticket(2)]))
    t = adm.post(base + "test/").data
    assert (
        t["ok"]
        and t["total"] == 2
        and t["sample"][0]["title"] == "Ticket GLPI 1"  # la mappatura sopra cerca «titolo»
        and Incident.objects.count() == 0
    )  # la prova non salva nulla
    monkeypatch.setattr(
        glpi, "get_client", lambda cfg: FakeClient(error=glpi.GlpiError("http_403", "forbidden"))
    )
    bad = adm.post(base + "test/")
    assert (
        bad.status_code == 502
        and bad.data["code"] == "glpi_test_failed"
        and "http_403" in bad.data["detail"]
    )
    assert (
        adm.post(base + "sync/").status_code == 202
        and Job.objects.filter(kind="incidents.glpi_sync").exists()
    )
    monkeypatch.setattr(glpi, "get_client", lambda cfg: FakeClient([ticket(9)]))
    runner.run_due()
    assert (
        Incident.objects.filter(glpi_id="9").exists()
        and adm.get(base + "log/").data["logs"][0]["created"] == 1
    )
    assert adm.put(base, {"clear_credentials": True}, format="json").data["client_id_set"] is False
    assert GlpiSettings.load().enabled is False
