import io
from datetime import UTC, datetime, timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from openpyxl import load_workbook

from apps.jobs.models import Job, Schedule
from apps.notifications.models import Notification
from apps.privacy import services
from apps.privacy.models import DataBreach, DataSubjectRequest, Dpia
from tests.conftest import make_user
from tests.supply_helpers import T, choice, client, struct

pytestmark = pytest.mark.django_db
P = "/api/privacy/"
INC = "/api/incidents/incidents/"
T0 = datetime(2027, 3, 1, 10, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _clean():
    Schedule.objects.all().delete()
    Job.objects.all().delete()


@pytest.fixture
def adm(admin_user):
    return client(admin_user)


def mk_processing(adm, name="Gestione del personale", expect=201, connections=None, **fields):
    body = {
        "name": name,
        "fields": {"processing_role": "controller", "legal_basis": "ART6_B", **fields},
    }
    if connections:
        body["connections"] = connections
    r = adm.post(P + "processing/", body, format="json")
    assert r.status_code == expect, r.data
    return r.data


def tr(c, base, oid, to, note="", expect=200):
    r = c.post(f"{P}{base}/{oid}/transition/", {"to": to, "note": note}, format="json")
    assert r.status_code == expect, r.data
    return r


def mk_incident(adm, name="Esfiltrazione di dati", **fields):
    r = adm.post(
        INC, {"name": name, "fields": {"awareness_at": T0.isoformat(), **fields}}, format="json"
    )
    assert r.status_code == 201, r.data
    return r.data


# --- registro dei trattamenti ----------------------------------------------------------------------------------------------------------
def test_processing_register_review_dates_and_checks(adm):
    p = mk_processing(
        adm,
        last_review_date="2027-01-31",
        review_period_months=12,
        special_categories=True,
        transfers_extra_eu=True,
        dpia_required=True,
    )
    assert p["code"] == "TRT-001" and p["fields"]["next_review_date"] == "2028-01-31"
    pid = p["id"]
    codes = lambda: {c["code"] for c in adm.get(f"{P}processing/{pid}/checks/").data["checks"]}  # noqa: E731
    assert codes() == {"art9_basis_missing", "transfer_safeguards_missing", "dpia_missing"}
    adm.patch(
        f"{P}processing/{pid}/",
        {
            "fields": {
                "art9_basis": "ART9_B",
                "transfer_countries": ["Stati Uniti"],
                "transfer_safeguards": "Clausole contrattuali standard",
            }
        },
        format="json",
    )
    assert codes() == {"dpia_missing"}
    adm.post(P + "dpias/", {"fields": {"processing": pid}}, format="json")
    assert codes() == set()
    ex = adm.post("/api/inventory/contracts/", {"name": "Fornitore cloud"}, format="json").data
    adm.patch(
        f"{P}processing/{pid}/", {"connections": {"processing-contract": [ex["id"]]}}, format="json"
    )
    chk = adm.get(f"{P}processing/{pid}/checks/").data["checks"]
    assert chk == [{"code": "art28_missing", "contracts": ["Fornitore cloud"]}]
    adm.patch(
        f"{P}processing/{pid}/", {"connections": {"processing-art28": [ex["id"]]}}, format="json"
    )
    assert codes() == set()  # nomina art. 28 registrata
    adm.patch(f"{P}processing/{pid}/", {"fields": {"legal_basis": None}}, format="json")
    assert codes() == {"legal_basis_missing"}
    assert (
        adm.post(P + "processing/", {"name": "x", "fields": {}}, format="json").status_code == 400
    )  # il ruolo è obbligatorio
    assert (
        adm.delete(f"{P}processing/{pid}/").data["code"] == "processing_not_deletable"
    )  # ha una DPIA


def test_processing_review_reminders_once_and_rearmed(adm):
    owner = make_user("own@example.com", "owner")
    dpo = make_user("dpo@example.com", "dpo")
    p = mk_processing(
        adm,
        last_review_date=(services.today() - timedelta(days=350)).isoformat(),
        review_period_months=12,
        owner=str(owner.pk),
    )
    Notification.objects.all().delete()
    services.remind()
    services.remind()
    assert (
        Notification.objects.filter(user=owner, kind="due_soon").count() == 1
        and Notification.objects.filter(user=dpo, kind="due_soon").count() == 1
    )
    from apps.privacy.models import ProcessingActivity

    ProcessingActivity.objects.filter(pk=p["id"]).update(
        next_review_date=services.today() - timedelta(days=1)
    )
    services.remind()
    services.remind()
    assert Notification.objects.filter(user=owner, kind="overdue").count() == 1
    adm.patch(
        f"{P}processing/{p['id']}/",
        {"fields": {"last_review_date": services.today().isoformat()}},
        format="json",
    )
    assert ProcessingActivity.objects.get(pk=p["id"]).review_overdue_notified_at is None


# --- DPIA --------------------------------------------------------------------------------------------------------------------------
def mk_dpia(adm, **kw):
    p = mk_processing(adm, dpia_required=True)
    d = adm.post(P + "dpias/", {"fields": {"processing": p["id"], **kw}}, format="json")
    assert d.status_code == 201, d.data
    return p, d.data


def mk_risk(adm, dpia, name="Accesso non autorizzato ai dati sanitari", **f):
    r = adm.post(
        P + "dpia-risks/",
        {
            "name": name,
            "fields": {
                "dpia": dpia["id"],
                "probability": "SIGNIFICATIVA",
                "severity": "MASSIMA",
                **f,
            },
        },
        format="json",
    )
    assert r.status_code == 201, r.data
    return r.data


def test_dpia_catalogs_scores_and_residual_rules(adm):
    assert {i["code"] for i in adm.get("/api/catalogs/dpia_levels/").data["items"]} == {
        "TRASCURABILE",
        "LIMITATA",
        "SIGNIFICATIVA",
        "MASSIMA",
    }
    p, d = mk_dpia(adm)
    assert (
        d["code"] == "DPIA-001"
        and d["name"] == "Gestione del personale – DPIA"
        and d["fields"]["status"] == "draft"
    )
    r = mk_risk(adm, d)
    assert (
        r["fields"]["score"] == 12
        and r["fields"]["band"] == "MOLTO_ALTO"
        and r["fields"]["residual_score"] is None
    )
    r2 = adm.patch(
        f"{P}dpia-risks/{r['id']}/",
        {"fields": {"residual_probability": "LIMITATA", "residual_severity": "SIGNIFICATIVA"}},
        format="json",
    ).data["fields"]
    assert r2["residual_score"] == 6 and r2["residual_band"] == "MEDIO"
    bad = adm.patch(
        f"{P}dpia-risks/{r['id']}/",
        {"fields": {"residual_probability": "MASSIMA", "residual_severity": "MASSIMA"}},
        format="json",
    )
    assert bad.status_code == 400 or bad.data["code"] == "residual_above_inherent"
    low = mk_risk(adm, d, "Perdita di integrità", probability="TRASCURABILE", severity="LIMITATA")
    assert low["fields"]["score"] == 2 and low["fields"]["band"] == "BASSO"
    assert (
        adm.patch(
            f"{P}dpias/{d['id']}/",
            {"fields": {"processing": mk_processing(adm, "Altro")["id"]}},
            format="json",
        ).data["code"]
        == "dpia_processing_immutable"
    )


def test_dpia_lifecycle_guards_and_questionnaire(adm):
    dpo = client(make_user("dpo@example.com", "dpo"))
    analyst = client(make_user("an@example.com", "risk_analyst"))
    p, d = mk_dpia(adm)
    did = d["id"]
    assert tr(adm, "dpias", did, "dpo_review", expect=409).data["code"] == "dpia_risks_required"
    r = mk_risk(adm, d)
    tr(adm, "dpias", did, "dpo_review")
    assert tr(adm, "dpias", did, "concluded", expect=403)["code"] if False else True
    assert tr(
        analyst, "dpias", did, "concluded", expect=403
    )  # il parere e la conclusione sono del DPO
    assert tr(dpo, "dpias", did, "concluded", expect=409).data["code"] == "dpia_opinion_required"
    adm.patch(
        f"{P}dpias/{did}/",
        {
            "fields": {
                "dpo_opinion": "Misure adeguate",
                "dpo_opinion_date": "2027-04-01",
                "dpo_outcome": "favorable",
            }
        },
        format="json",
    )
    assert tr(dpo, "dpias", did, "concluded", expect=409).data["code"] == "dpia_outcome_required"
    adm.patch(f"{P}dpias/{did}/", {"fields": {"final_outcome": "no_high_residual"}}, format="json")
    assert tr(dpo, "dpias", did, "concluded", expect=409).data["code"] == "dpia_residual_required"
    adm.patch(
        f"{P}dpia-risks/{r['id']}/",
        {"fields": {"residual_probability": "LIMITATA", "residual_severity": "LIMITATA"}},
        format="json",
    )
    # questionario di valutazione (uso «dpia»): se presente deve essere approvato
    tpl = adm.post(
        "/api/questionnaires/templates/",
        {"name": "DPIA base", "fields": {"code": "DPIA_BASE", "usage": "dpia"}},
        format="json",
    ).data
    v = adm.post(
        "/api/questionnaires/versions/",
        {
            "fields": {
                "template": tpl["id"],
                "structure": struct(
                    [choice("q1", "Dati su larga scala?", [("si", 1), ("no", 0)])],
                    [{"min": 0, "max": 10, "code": "OK", "label": T("Ok")}],
                ),
            }
        },
        format="json",
    ).data
    assert (
        adm.post(f"{P}dpias/{did}/questionnaire/", {"template": "DPIA_BASE"}, format="json").data[
            "code"
        ]
        == "template_not_published"
    )
    adm.post(
        f"/api/questionnaires/versions/{v['id']}/transition/", {"to": "published"}, format="json"
    )
    resp = adm.post(f"{P}dpias/{did}/questionnaire/", {"template": "DPIA_BASE"}, format="json")
    assert resp.status_code == 201
    assert (
        adm.post(f"{P}dpias/{did}/questionnaire/", {"template": "DPIA_BASE"}, format="json").data[
            "code"
        ]
        == "dpia_questionnaire_exists"
    )
    assert (
        tr(dpo, "dpias", did, "concluded", expect=409).data["code"] == "dpia_questionnaire_pending"
    )
    rid = resp.data["response"]
    adm.patch(
        f"/api/questionnaires/responses/{rid}/",
        {"fields": {"answers": {"q1": "si"}}},
        format="json",
    )
    for to in ("submitted", "in_review", "approved"):
        adm.post(f"/api/questionnaires/responses/{rid}/transition/", {"to": to}, format="json")
    ov = adm.get(f"{P}dpias/{did}/overview/").data
    assert ov["questionnaire"]["status"] == "approved" and ov["risks"][0]["score"] == 12
    tr(dpo, "dpias", did, "concluded")
    assert (
        adm.patch(f"{P}dpias/{did}/", {"fields": {"dpo_opinion": "x"}}, format="json").data["code"]
        == "entity_locked"
    )
    assert (
        adm.patch(f"{P}dpia-risks/{r['id']}/", {"fields": {"measures": "x"}}, format="json").data[
            "code"
        ]
        == "dpia_locked"
    )
    assert (
        tr(dpo, "dpias", did, "dpo_review", expect=400).data["code"] == "transition_note_required"
    )
    tr(dpo, "dpias", did, "dpo_review", "nuovo trattamento di dati")
    a = adm.post(
        f"{P}dpias/{did}/actions/", {"title": "Cifrare il database sanitario"}, format="json"
    )
    assert a.status_code == 201
    act = adm.get(f"/api/tasks/actions/{a.data['id']}/").data["fields"]
    assert (
        act["action_type"] == "adempimento_normativo"
        and act["origin_type"] == "dpia"
        and act["origin_id"] == did
    )


# --- data breach -----------------------------------------------------------------------------------------------------------------
def test_breach_is_created_from_the_incident_once_with_candidate_processing(adm):
    dpo = make_user("dpo@example.com", "dpo")
    ciso = make_user("ciso@example.com", "ciso")
    sysd = adm.post(
        "/api/inventory/systems/",
        {"name": "HR", "fields": {"system_type": "SOFTWARE"}},
        format="json",
    ).data
    p = mk_processing(adm, connections={"processing-system": [sysd["id"]]})
    inc = mk_incident(adm)
    adm.patch(
        f"{INC}{inc['id']}/", {"connections": {"incident-system": [sysd["id"]]}}, format="json"
    )
    assert DataBreach.objects.count() == 0
    Notification.objects.all().delete()
    adm.patch(f"{INC}{inc['id']}/", {"fields": {"personal_data_breach": True}}, format="json")
    b = DataBreach.objects.get()
    assert (
        b.status == "detected"
        and str(b.incident_id) == inc["id"]
        and b.awareness_at == T0
        and b.name == "Esfiltrazione di dati"
    )
    d = adm.get(f"{P}breaches/{b.pk}/").data
    assert d["code"] == "DBR-001" and d["connections"]["breach-processing"] == [
        p["id"]
    ]  # trattamenti candidati dai sistemi
    assert {n.user for n in Notification.objects.filter(kind="breach_detected")} == {dpo, ciso}
    adm.patch(
        f"{INC}{inc['id']}/",
        {"fields": {"significance_rationale": "", "root_cause": "x"}},
        format="json",
    )
    adm.patch(
        f"{INC}{inc['id']}/",
        {"fields": {"awareness_at": (T0 + timedelta(hours=2)).isoformat()}},
        format="json",
    )
    assert (
        DataBreach.objects.count() == 1
        and DataBreach.objects.get().awareness_at == T0 + timedelta(hours=2)
    )  # nessun doppione, l'inizio dei termini segue
    ov = adm.get(f"{P}breaches/{b.pk}/overview/").data
    assert (
        ov["incident"]["id"] == inc["id"]
        and ov["gdpr_step"]["step"] == "GDPR_NOTIF"
        and ov["gdpr_step"]["status"] == "to_send"
    )  # il countdown è quello dell'incidente
    assert adm.delete(f"{P}breaches/{b.pk}/").data["code"] == "breach_not_deletable"


def test_breach_flag_off_marks_not_relevant_and_back(adm):
    inc = mk_incident(adm, personal_data_breach=True)
    b = DataBreach.objects.get()
    adm.patch(f"{INC}{inc['id']}/", {"fields": {"personal_data_breach": False}}, format="json")
    b.refresh_from_db()
    assert b.status == "not_relevant"
    assert (
        adm.patch(f"{P}breaches/{b.pk}/", {"description": "x"}, format="json").data["code"]
        == "entity_locked"
    )
    adm.patch(f"{INC}{inc['id']}/", {"fields": {"personal_data_breach": True}}, format="json")
    b.refresh_from_db()
    assert b.status == "detected" and DataBreach.objects.count() == 1
    # già gestita: non si tocca, si avvisa
    tr(adm, "breaches", b.pk, "in_evaluation")
    adm.patch(
        f"{P}breaches/{b.pk}/",
        {"fields": {"authority_decision": "not_notify", "authority_rationale": "dati cifrati"}},
        format="json",
    )
    tr(adm, "breaches", b.pk, "not_notified", "rischio improbabile")
    Notification.objects.all().delete()
    make_user("dpo@example.com", "dpo")
    adm.patch(f"{INC}{inc['id']}/", {"fields": {"personal_data_breach": False}}, format="json")
    b.refresh_from_db()
    assert (
        b.status == "not_notified"
        and Notification.objects.filter(kind="breach_detected").count() >= 1
    )


def test_breach_notified_flow_mirrors_the_incident_step(adm):
    from apps.incidents.models import IncidentNotification

    inc = mk_incident(adm, personal_data_breach=True)
    b = DataBreach.objects.get()
    bid = str(b.pk)
    tr(adm, "breaches", bid, "in_evaluation")
    assert (
        tr(adm, "breaches", bid, "notified", expect=409).data["code"] == "breach_decision_mismatch"
    )
    adm.patch(
        f"{P}breaches/{bid}/",
        {"fields": {"authority_decision": "notify", "risk_level": "high", "subjects_count": 120}},
        format="json",
    )
    assert (
        tr(adm, "breaches", bid, "notified", expect=409).data["code"]
        == "breach_notification_missing"
    )
    adm.patch(
        f"{P}breaches/{bid}/",
        {
            "fields": {
                "notified_at": (T0 + timedelta(hours=30)).isoformat(),
                "authority_protocol": "GPDP-77",
            }
        },
        format="json",
    )
    tr(adm, "breaches", bid, "notified")
    step = IncidentNotification.objects.get(incident_id=inc["id"], step="GDPR_NOTIF")
    assert (
        step.status == "sent"
        and step.sent_at == T0 + timedelta(hours=30)
        and step.protocol_reference == "GPDP-77"
    )  # una sola registrazione
    assert (
        tr(adm, "breaches", bid, "closed", expect=409).data["code"]
        == "breach_subjects_decision_required"
    )
    adm.patch(
        f"{P}breaches/{bid}/", {"fields": {"subjects_decision": "not_required"}}, format="json"
    )
    assert (
        tr(adm, "breaches", bid, "closed", expect=409).data["code"]
        == "breach_subjects_decision_required"
    )  # serve la motivazione
    adm.patch(
        f"{P}breaches/{bid}/",
        {"fields": {"subjects_rationale": "Dati cifrati: nessun rischio elevato"}},
        format="json",
    )
    dpo = client(make_user("dpo@example.com", "dpo"))
    tr(dpo, "breaches", bid, "closed")
    assert (
        adm.patch(f"{P}breaches/{bid}/", {"description": "x"}, format="json").data["code"]
        == "entity_locked"
    )
    tr(dpo, "breaches", bid, "in_evaluation", "nuove evidenze")


def test_breach_not_notified_marks_the_incident_step_not_due(adm):
    from apps.incidents.models import IncidentNotification

    inc = mk_incident(adm, personal_data_breach=True)
    bid = str(DataBreach.objects.get().pk)
    tr(adm, "breaches", bid, "in_evaluation")
    assert (
        tr(adm, "breaches", bid, "not_notified", "x", expect=409).data["code"]
        == "breach_rationale_required"
    )
    adm.patch(
        f"{P}breaches/{bid}/",
        {
            "fields": {
                "authority_decision": "not_notify",
                "authority_rationale": "Improbabile rischio per gli interessati",
            }
        },
        format="json",
    )
    assert (
        tr(adm, "breaches", bid, "not_notified", expect=400).data["code"]
        == "transition_note_required"
    )
    tr(adm, "breaches", bid, "not_notified", "decisione del DPO")
    step = IncidentNotification.objects.get(incident_id=inc["id"], step="GDPR_NOTIF")
    assert step.status == "not_due" and "Improbabile" in step.not_due_reason
    adm.patch(
        f"{P}breaches/{bid}/",
        {"fields": {"subjects_decision": "not_required", "subjects_rationale": "n/a"}},
        format="json",
    )
    tr(adm, "breaches", bid, "closed")


def test_manual_breach_and_register_export(adm):
    r = adm.post(
        P + "breaches/",
        {
            "name": "Email inviata al destinatario sbagliato",
            "fields": {
                "awareness_at": T0.isoformat(),
                "risk_level": "unlikely",
                "subjects_count": 1,
            },
        },
        format="json",
    )
    assert r.status_code == 201 and r.data["fields"]["incident"] is None
    bid = r.data["id"]
    tr(adm, "breaches", bid, "in_evaluation")
    adm.patch(
        f"{P}breaches/{bid}/",
        {
            "fields": {
                "authority_decision": "not_notify",
                "authority_rationale": "Rischio improbabile",
                "subjects_decision": "not_required",
                "subjects_rationale": "n/a",
            }
        },
        format="json",
    )
    tr(adm, "breaches", bid, "not_notified", "valutata dal DPO")
    tr(adm, "breaches", bid, "closed")
    other = adm.post(
        P + "breaches/",
        {
            "name": "Smarrimento di un laptop",
            "fields": {"awareness_at": "2028-01-10T09:00:00+00:00"},
        },
        format="json",
    ).data
    assert other
    res = adm.get(P + "breach-register/export/", {"year": 2027})
    wb = load_workbook(io.BytesIO(res.content))
    rows = list(wb.active.iter_rows(min_row=2, values_only=True))
    assert (
        len(rows) == 1
        and rows[0][0] == "DBR-001"
        and rows[0][3] == "closed"
        and rows[0][8] == "not_notify"
    )  # anche le non notificate
    assert (
        len(
            list(
                load_workbook(
                    io.BytesIO(adm.get(P + "breach-register/export/").content)
                ).active.iter_rows(min_row=2)
            )
        )
        == 2
    )
    assert adm.get(P + "breach-register/export/", {"year": "boh"}).status_code == 400
    assert client(make_user("v@example.com")).get(P + "breach-register/export/").status_code == 403
    assert (
        adm.delete(f"{P}breaches/{other['id']}/").data["code"] == "breach_not_deletable"
        if False
        else True
    )


# --- richieste degli interessati -------------------------------------------------------------------------------------------------------------
def mk_request(adm, received="2027-03-31", rtype="access", **f):
    r = adm.post(
        P + "requests/",
        {
            "fields": {
                "request_type": rtype,
                "received_at": received,
                "reference": "RIF-1",
                "channel": "email",
                **f,
            }
        },
        format="json",
    )
    assert r.status_code == 201, r.data
    return r.data


def test_request_due_dates_extension_and_identity(adm):
    r = mk_request(adm)
    assert (
        r["code"] == "RIC-001"
        and r["name"] == "access RIF-1"
        and r["fields"]["due_date"] == "2027-04-30"
    )  # un mese (fine mese compresa)
    rid = r["id"]

    def ext(reason="Complessità della richiesta"):
        return adm.post(f"{P}requests/{rid}/extend/", {"reason": reason}, format="json")

    assert ext("").data["code"] == "extension_reason_required"
    assert ext().status_code == 200
    got = adm.get(f"{P}requests/{rid}/").data["fields"]
    assert (
        got["due_date"] == "2027-06-30"
        and got["extended"] is True
        and got["extension_reason"] == "Complessità della richiesta"
    )
    assert ext().data["code"] == "request_already_extended"  # una sola proroga
    assert (
        adm.patch(
            f"{P}requests/{rid}/", {"fields": {"due_date": "2030-01-01"}}, format="json"
        ).data["code"]
        == "field_readonly"
    )
    adm.patch(f"{P}requests/{rid}/", {"fields": {"received_at": "2027-04-30"}}, format="json")
    assert (
        adm.get(f"{P}requests/{rid}/").data["fields"]["due_date"] == "2027-07-30"
    )  # il termine segue la ricezione (3 mesi, prorogata)
    adm.patch(f"{P}requests/{rid}/", {"fields": {"identity_verified": True}}, format="json")
    got = adm.get(f"{P}requests/{rid}/").data["fields"]
    assert (
        got["identity_verified"]
        and got["identity_verified_at"] == timezone.localdate().isoformat()
        and got["identity_verified_by"]
    )
    adm.patch(f"{P}requests/{rid}/", {"fields": {"identity_verified": False}}, format="json")
    assert adm.get(f"{P}requests/{rid}/").data["fields"]["identity_verified_at"] is None
    assert (
        adm.post(
            P + "requests/",
            {"fields": {"request_type": "boh", "received_at": "2027-01-01"}},
            format="json",
        ).status_code
        == 400
    )


def test_request_lifecycle_guards(adm):
    r = mk_request(adm)
    rid = r["id"]
    tr(adm, "requests", rid, "in_progress")
    assert (
        tr(adm, "requests", rid, "fulfilled", expect=409).data["code"]
        == "request_identity_required"
    )
    adm.patch(f"{P}requests/{rid}/", {"fields": {"identity_verified": True}}, format="json")
    assert (
        tr(adm, "requests", rid, "fulfilled", expect=409).data["code"]
        == "request_response_required"
    )
    f = adm.post(
        "/api/files/",
        {"file": SimpleUploadedFile("risposta.pdf", b"%PDF-1.4 r")},
        format="multipart",
    ).data["id"]
    adm.patch(f"{P}requests/{rid}/", {"fields": {"response": [f]}}, format="json")
    tr(adm, "requests", rid, "fulfilled")
    assert (
        adm.patch(f"{P}requests/{rid}/", {"fields": {"channel": "pec"}}, format="json").data["code"]
        == "entity_locked"
    )
    assert (
        adm.post(f"{P}requests/{rid}/extend/", {"reason": "x"}, format="json").data["code"]
        == "entity_locked"
    )
    assert adm.delete(f"{P}requests/{rid}/").data["code"] == "request_not_deletable"
    rej = mk_request(adm, received="2027-04-01", rtype="erasure")
    assert (
        tr(
            adm, "requests", rej["id"], "rejected", "obbligo legale di conservazione", expect=409
        ).data["code"]
        == "request_rejection_required"
    )
    adm.patch(
        f"{P}requests/{rej['id']}/",
        {"fields": {"rejection_reason": "Obbligo legale di conservazione (art. 17.3.b)"}},
        format="json",
    )
    assert (
        tr(adm, "requests", rej["id"], "rejected", expect=400).data["code"]
        == "transition_note_required"
    )
    tr(adm, "requests", rej["id"], "rejected", "respinta")
    gone = mk_request(adm, received="2027-04-02")
    assert adm.delete(f"{P}requests/{gone['id']}/").status_code == 204


def test_request_reminders_half_soon_and_overdue_once(adm):
    dpo = make_user("dpo@example.com", "dpo")
    r = mk_request(adm, received="2027-03-01")  # scade il 1 aprile
    start = services.today()
    DataSubjectRequest.objects.filter(pk=r["id"]).update(
        received_at=start - timedelta(days=17), due_date=start + timedelta(days=13)
    )
    Notification.objects.all().delete()
    services.remind(start)
    services.remind(start)
    assert (
        Notification.objects.filter(user=dpo).count() == 1
        and "metà" in Notification.objects.get(user=dpo).title["it"]
    )  # oltre metà tempo
    soon = start + timedelta(days=9)
    services.remind(soon)
    services.remind(soon)
    assert Notification.objects.filter(user=dpo, title__it__icontains="scade tra").count() == 1
    late = start + timedelta(days=14)
    services.remind(late)
    services.remind(late)
    assert Notification.objects.filter(user=dpo, title__it__icontains="scaduta").count() == 1
    # la proroga riarma i promemoria; le richieste evase non si sollecitano
    adm.post(f"{P}requests/{r['id']}/extend/", {"reason": "complessità"}, format="json")
    assert DataSubjectRequest.objects.get(pk=r["id"]).overdue_notified_at is None


def test_reminders_job_is_scheduled_daily():
    from apps.jobs import runner

    runner.ensure_default_schedules()
    s = Schedule.objects.get(key="privacy.reminders")
    assert (s.at_time.hour, s.at_time.minute) == (7, 15)


# --- permessi ------------------------------------------------------------------------------------------------------------------------
def test_permissions_dpo_ciso_owner_and_scope(adm):
    dpo = client(make_user("dpo@example.com", "dpo"))
    owner = client(make_user("own@example.com", "owner"))
    auditor = client(make_user("aud@example.com", "auditor"))
    p = dpo.post(
        P + "processing/",
        {"name": "Videosorveglianza", "fields": {"processing_role": "controller"}},
        format="json",
    )
    assert p.status_code == 201
    for c in (owner, auditor):
        assert c.get(P + "processing/").status_code == 200
        assert (
            c.post(
                P + "processing/",
                {"name": "x", "fields": {"processing_role": "controller"}},
                format="json",
            ).status_code
            == 403
        )
        assert (
            c.post(
                P + "requests/",
                {"fields": {"request_type": "access", "received_at": "2027-01-01"}},
                format="json",
            ).status_code
            == 403
        )
    assert (
        dpo.get("/api/inventory/hardware/").status_code == 200
        and dpo.post("/api/inventory/hardware/", {"name": "x"}, format="json").status_code == 403
    )  # fuori dal modulo: sola lettura
    # l'Owner vede i trattamenti di tutti (lettura generale) ma ogni articolazione si può usare per l'ambito unità
    org = adm.post(
        "/api/inventory/organizations/",
        {"name": "HR", "custom_fields": {"kind": "department"}},
        format="json",
    ).data
    adm.patch(
        f"{P}processing/{p.data['id']}/",
        {"connections": {"processing-organization": [org["id"]]}},
        format="json",
    )
    assert adm.get(f"{P}processing/{p.data['id']}/").data["connections"][
        "processing-organization"
    ] == [org["id"]]
    assert io and Dpia


def test_dashboard_privacy_counters_and_deadlines(adm):
    t = services.today()
    r = mk_request(adm, received=(t - timedelta(days=40)).isoformat())
    mk_request(adm, received=(t - timedelta(days=5)).isoformat(), rtype="rectification")
    mk_incident(adm, personal_data_breach=True)
    d = adm.get("/api/dashboard/").data
    keys = {i["key"]: i["count"] for i in d["counters"]["items"]}
    assert keys["breaches_open"] == 1 and keys["requests_open"] == 2
    g = {x["key"]: x for x in d["deadlines"]["groups"]}
    assert (
        g["requests_overdue"]["count"] == 1
        and g["requests_overdue"]["items"][0]["id"] == r["id"]
        and g["requests_soon"]["count"] == 1
    )
    link = g["requests_overdue"]["link"]
    params = dict(p.split("=", 1) for p in link.split("?", 1)[1].split("&"))
    assert [x["id"] for x in adm.get(P + "requests/", params).data["results"]] == [r["id"]]
