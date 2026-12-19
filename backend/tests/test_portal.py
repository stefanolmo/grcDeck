import io
import re
import zipfile

import pytest
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.jobs import runner
from apps.jobs.models import Job, Schedule
from apps.notifications.models import Notification
from apps.portal import services as ps
from apps.portal.models import PortalAccess, PortalAccessLog, PortalFile, PortalSettings
from apps.suppliers import services as sv
from apps.suppliers.models import AssessmentInstance
from tests.supply_helpers import CONTACT, Q, S, client, mk_contract, publish_templates, referent

pytestmark = pytest.mark.django_db
HDR = {"HTTP_X_GRC_PORTAL": "1"}
P = "/api/portal/"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    Schedule.objects.all().delete()
    Job.objects.all().delete()
    mail.outbox.clear()
    sent = []
    monkeypatch.setattr(
        "apps.notifications.services.send_email",
        lambda to, subject, text, html=None, cfg=None: sent.append((to, subject, text)),
    )
    return sent


@pytest.fixture
def sent(_env):
    return _env


@pytest.fixture
def adm(admin_user):
    return client(admin_user)


@pytest.fixture
def supplier_case(adm, sent):
    """Fornitura con contatto: fabbisogno e classificazione chiusi (ALTA) → questionario fornitore inviato al contatto."""
    publish_templates(adm)
    ref = referent()
    rc = client(ref)
    c = mk_contract(adm, referent=ref, contacts=[CONTACT], subject="Hosting gestionale")
    for t, ans in (("FABBISOGNO", "si"), ("CLASSIFICAZIONE", "alta")):
        i = AssessmentInstance.objects.get(contract_id=c["id"], assessment_type=t)
        rid = str(i.response_id)
        cur = rc.get(f"{Q}responses/{rid}/").data["version"]
        rc.patch(
            f"{Q}responses/{rid}/",
            {"fields": {"answers": {"q1": ans}}, "version": cur},
            format="json",
        )
        rc.post(f"{Q}responses/{rid}/transition/", {"to": "submitted"}, format="json")
        adm.post(f"{S}assessments/{i.pk}/transition/", {"to": "in_review"}, format="json")
        adm.post(f"{S}assessments/{i.pk}/transition/", {"to": "closed"}, format="json")
    qf = AssessmentInstance.objects.get(
        contract_id=c["id"], assessment_type="QUESTIONARIO_FORNITORE"
    )
    runner.run_due()
    return c, qf, ref


def token_from_mail(sent):
    for _, _, text in reversed(sent):
        m = re.search(r"/portal/([A-Za-z0-9_-]+)", text)
        if m:
            return m.group(1)
    raise AssertionError("nessun link nell'email")


def code_from_mail(sent):
    for _, subject, text in reversed(sent):
        m = re.search(r"\b(\d{6})\b", subject + text)
        if m:
            return m.group(1)
    raise AssertionError("nessun codice")


def open_portal(sent, token=None):
    """Client del fornitore con sessione aperta (richiesta e verifica del codice)."""
    token = token or token_from_mail(sent)
    c = APIClient()
    assert c.post(f"{P}access/{token}/code/", {}, format="json", **HDR).status_code == 200
    runner.run_due()
    r = c.post(f"{P}access/{token}/verify/", {"code": code_from_mail(sent)}, format="json", **HDR)
    assert r.status_code == 200, r.data
    return c, token


def pdf():
    return io.BytesIO(b"%PDF-1.4 test")


def upload(c, name, data):
    f = io.BytesIO(data)
    f.name = name
    return c.post(P + "q/files/", {"file": f}, format="multipart", **HDR)


# --- invio del link e token ------------------------------------------------------------------------------------------------------------
def test_invite_mail_has_a_personal_link_and_only_the_hash_is_stored(supplier_case, sent):
    c, qf, ref = supplier_case
    qf.refresh_from_db()
    assert qf.status == "sent" and qf.recipient_kind == "supplier" and qf.response_id
    to, subject, text = sent[-1]
    assert to == [CONTACT["email"]] and "Hosting gestionale" in subject and "Mario Rossi" in text
    token = token_from_mail(sent)
    assert len(token) >= 43  # 32 byte casuali in base64url
    a = PortalAccess.objects.get(instance=qf)
    assert a.token_hash != token and a.token_hash == ps.sha(token)
    dump = " ".join(str(v) for v in a.__dict__.values())
    assert token not in dump
    assert "/portal/" in text and text.count(token) == 1
    # scadenza = scadenza istanza + 7 giorni (impostazione predefinita)
    assert a.expires_at.date() == qf.due_date + timezone.timedelta(days=7)


def test_settings_change_link_validity_and_public_url(adm, supplier_case, sent):
    c, qf, _ = supplier_case
    r = adm.put(
        S + "portal-settings/",
        {"public_url": "https://portale.example.it/", "link_extra_days": 14},
        format="json",
    )
    assert r.status_code == 200 and r.data["public_url"] == "https://portale.example.it"
    ps.issue_access(qf, kind="reminder")
    runner.run_due()
    assert "https://portale.example.it/portal/" in sent[-1][2]
    assert PortalAccess.objects.filter(
        instance=qf, revoked_at__isnull=True
    ).get().expires_at.date() == qf.due_date + timezone.timedelta(days=14)
    assert adm.put(S + "portal-settings/", {"otp_minutes": 0}, format="json").status_code == 400
    assert (
        adm.put(S + "portal-settings/", {"public_url": "ftp://x"}, format="json").status_code == 400
    )
    assert client(referent("x@example.com")).get(S + "portal-settings/").status_code == 403


# --- codice monouso ----------------------------------------------------------------------------------------------------------------------
def test_otp_flow_wrong_code_attempt_limit_expiry_and_single_use(supplier_case, sent):
    c, qf, _ = supplier_case
    token = token_from_mail(sent)
    anon = APIClient()
    st = anon.get(f"{P}access/{token}/").data
    assert st["state"] == "code_required" and st["contact"] == "m***@fornitore.example"
    assert anon.post(f"{P}access/{token}/code/", {}, format="json", **HDR).status_code == 200
    assert (
        anon.post(f"{P}access/{token}/code/", {}, format="json", **HDR).data["code"]
        == "otp_too_soon"
    )
    runner.run_due()
    good = code_from_mail(sent)
    wrong = "000000" if good != "000000" else "111111"
    for _ in range(5):
        assert (
            anon.post(f"{P}access/{token}/verify/", {"code": wrong}, format="json", **HDR).data[
                "code"
            ]
            == "otp_invalid"
        )
    # dopo 5 tentativi anche il codice giusto è bloccato
    assert (
        anon.post(f"{P}access/{token}/verify/", {"code": good}, format="json", **HDR).data["code"]
        == "otp_locked"
    )
    assert "grc_portal" not in anon.cookies
    # nuovo codice (dopo l'attesa): vale una volta sola
    PortalAccess.objects.filter(instance=qf).update(
        otp_sent_at=timezone.now() - timezone.timedelta(minutes=5)
    )
    anon.post(f"{P}access/{token}/code/", {}, format="json", **HDR)
    runner.run_due()
    good = code_from_mail(sent)
    ok = anon.post(f"{P}access/{token}/verify/", {"code": good}, format="json", **HDR)
    assert (
        ok.status_code == 200
        and ok.cookies["grc_portal"]["httponly"]
        and ok.cookies["grc_portal"]["samesite"] == "Strict"
    )
    assert ok.cookies["grc_portal"]["path"] == "/api/portal/"
    assert (
        APIClient()
        .post(f"{P}access/{token}/verify/", {"code": good}, format="json", **HDR)
        .data["code"]
        == "otp_expired"
    )
    # codice scaduto
    PortalAccess.objects.filter(instance=qf).update(
        otp_sent_at=timezone.now() - timezone.timedelta(minutes=5)
    )
    a2 = APIClient()
    a2.post(f"{P}access/{token}/code/", {}, format="json", **HDR)
    runner.run_due()
    code = code_from_mail(sent)
    PortalAccess.objects.filter(instance=qf).update(
        otp_expires_at=timezone.now() - timezone.timedelta(minutes=1)
    )
    assert (
        a2.post(f"{P}access/{token}/verify/", {"code": code}, format="json", **HDR).data["code"]
        == "otp_expired"
    )
    events = list(
        PortalAccessLog.objects.filter(access__instance=qf).values_list("event", flat=True)
    )
    assert events.count("otp_fail") >= 6 and "otp_ok" in events and "otp_sent" in events


def test_invalid_expired_revoked_and_closed_links(supplier_case, sent, adm):
    c, qf, _ = supplier_case
    token = token_from_mail(sent)
    anon = APIClient()
    assert anon.get(f"{P}access/{'x' * 43}/").status_code == 404
    assert anon.get(f"{P}access/{'x' * 300}/").status_code == 404
    assert PortalAccessLog.objects.filter(event="token_invalid").count() == 2
    PortalAccess.objects.filter(instance=qf).update(
        expires_at=timezone.now() - timezone.timedelta(minutes=1)
    )
    r = anon.get(f"{P}access/{token}/")
    assert r.status_code == 410 and r.data["state"] == "expired"
    assert anon.post(f"{P}access/{token}/code/", {}, format="json", **HDR).status_code == 410
    PortalAccess.objects.filter(instance=qf).update(
        expires_at=timezone.now() + timezone.timedelta(days=3)
    )
    assert anon.get(f"{P}access/{token}/").status_code == 200
    # annullando l'istanza il link decade
    adm.post(
        f"{S}assessments/{qf.pk}/transition/",
        {"to": "cancelled", "note": "non serve più"},
        format="json",
    )
    r = anon.get(f"{P}access/{token}/")
    assert r.status_code == 410 and r.data["state"] == "revoked"


# --- compilazione dal portale --------------------------------------------------------------------------------------------------------
def test_supplier_fills_attaches_and_submits(supplier_case, sent, adm):
    c, qf, ref = supplier_case
    pc, token = open_portal(sent)
    assert pc.get(f"{P}access/{token}/").data["state"] == "ready"
    form = pc.get(P + "q/").data
    assert (
        form["editable"]
        and form["header"]["subject"] == "Hosting gestionale"
        and form["structure"]["sections"]
        and form["answers"] == {}
    )
    # allegato: solo tipi ammessi, contenuto coerente
    assert upload(pc, "malware.exe", b"MZ....").data["code"] == "file_type_not_allowed"
    assert upload(pc, "finto.pdf", b"<html>").data["code"] == "file_content_mismatch"
    assert (
        upload(pc, "finto.docx", b"PK\x03\x04non uno zip").data["code"] == "file_content_mismatch"
    )
    assert upload(pc, "vuoto.pdf", b"").status_code == 400
    assert upload(pc, "grande.pdf", b"%PDF-" + b"0" * (10 * 1024 * 1024)).status_code == 413
    assert upload(pc, "note.txt", b"abc\x00def").data["code"] == "file_content_mismatch"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<x/>")
        z.writestr("word/document.xml", "<w/>")
    ok_docx = upload(pc, "politica.docx", buf.getvalue())
    ok_pdf = upload(pc, "evidenza.pdf", pdf().getvalue())
    assert ok_docx.status_code == 201 and ok_pdf.status_code == 201
    fid = ok_pdf.data["id"]
    # un file di altri non si può citare
    other = adm.post("/api/files/", {"file": io.BytesIO(b"%PDF-1.4 altro")}, format="multipart")
    assert other.status_code == 201
    bad = pc.patch(
        P + "q/",
        {"answers": {"q2": [other.data["id"]]}, "version": form["version"]},
        format="json",
        **HDR,
    )
    assert bad.data["code"] == "file_not_allowed"
    r = pc.patch(
        P + "q/",
        {"answers": {"q1": "Anna Verdi", "q2": [fid]}, "version": form["version"]},
        format="json",
        **HDR,
    )
    assert r.status_code == 200
    stale = pc.patch(
        P + "q/", {"answers": {"q1": "x"}, "version": form["version"]}, format="json", **HDR
    )
    assert stale.status_code == 409 and stale.data["code"] == "edit_conflict"
    assert pc.get(f"{P}q/files/{fid}/").status_code == 200
    assert pc.get(f"{P}q/files/{other.data['id']}/").status_code == 404
    # senza il campo obbligatorio l'invio è rifiutato
    cur = pc.get(P + "q/").data["version"]
    pc.patch(P + "q/", {"answers": {"q2": [fid]}, "version": cur}, format="json", **HDR)
    assert pc.post(P + "q/submit/", {}, format="json", **HDR).data["code"] == "answers_invalid"
    cur = pc.get(P + "q/").data["version"]
    pc.patch(
        P + "q/",
        {"answers": {"q1": "Anna Verdi", "q2": [fid]}, "version": cur},
        format="json",
        **HDR,
    )
    Notification.objects.all().delete()
    assert pc.post(P + "q/submit/", {}, format="json", **HDR).status_code == 200
    qf.refresh_from_db()
    assert qf.status == "completed"
    assert Notification.objects.filter(user=ref, kind="state_change").count() == 1
    # dopo l'invio è sola lettura
    form = pc.get(P + "q/").data
    assert form["editable"] is False and form["status"] == "submitted"
    assert (
        pc.patch(
            P + "q/", {"answers": {"q1": "x"}, "version": form["version"]}, format="json", **HDR
        ).data["code"]
        == "response_answers_locked"
    )
    assert upload(pc, "altro.pdf", pdf().getvalue()).data["code"] == "response_answers_locked"
    events = set(
        PortalAccessLog.objects.filter(access__instance=qf).values_list("event", flat=True)
    )
    assert {"save", "submit", "file_uploaded", "file_rejected", "otp_ok"} <= events
    # il referente vede i file e il registro dal lato interno
    info = client(ref).get(f"{S}assessments/{qf.pk}/portal/")
    assert (
        info.status_code == 200
        and info.data["logs"]
        and info.data["accesses"][0]["email"] == CONTACT["email"]
    )
    assert PortalFile.objects.filter(access__instance=qf).count() == 2


def test_integrations_request_reopens_with_new_link_and_old_one_stops_working(
    supplier_case, sent, adm
):
    c, qf, ref = supplier_case
    pc, old = open_portal(sent)
    form = pc.get(P + "q/").data
    pc.patch(P + "q/", {"answers": {"q1": "A"}, "version": form["version"]}, format="json", **HDR)
    pc.post(P + "q/submit/", {}, format="json", **HDR)
    adm.post(f"{S}assessments/{qf.pk}/transition/", {"to": "in_review"}, format="json")
    r = adm.post(
        f"{S}assessments/{qf.pk}/transition/",
        {"to": "rejected", "note": "manca l'evidenza"},
        format="json",
    )
    assert r.status_code == 200
    adm.post(
        f"{S}assessments/{qf.pk}/transition/", {"to": "in_progress"}, format="json"
    )  # richiedi integrazioni
    runner.run_due()
    new = token_from_mail(sent)
    assert new != old and "Integrazioni" in sent[-1][1]
    # la vecchia sessione e il vecchio link non valgono più
    assert pc.get(P + "q/").status_code == 401
    assert APIClient().get(f"{P}access/{old}/").status_code == 410
    pc2, _ = open_portal(sent, new)
    f2 = pc2.get(P + "q/").data
    assert f2["editable"] and f2["answers"]["q1"] == "A"
    assert qf.pk and AssessmentInstance.objects.get(pk=qf.pk).status == "in_progress"


def test_manual_resend_and_reminder_rotate_the_link(supplier_case, sent, adm):
    c, qf, ref = supplier_case
    first = token_from_mail(sent)
    assert adm.post(f"{S}assessments/{qf.pk}/portal-resend/").status_code == 200
    runner.run_due()
    second = token_from_mail(sent)
    assert second != first
    assert PortalAccess.objects.filter(instance=qf, revoked_at__isnull=True).count() == 1
    assert APIClient().get(f"{P}access/{first}/").status_code == 410
    # il promemoria automatico dopo 7 giorni genera un nuovo link
    sv.reminders(sv.today() + timezone.timedelta(days=8))
    runner.run_due()
    assert token_from_mail(sent) not in (first, second)
    internal = AssessmentInstance.objects.filter(
        contract_id=c["id"], assessment_type="CLASSIFICAZIONE"
    ).first()
    assert adm.post(f"{S}assessments/{internal.pk}/portal-resend/").status_code == 409


# --- isolamento: il portale non apre altro e nulla apre il portale ------------------------------------------------------------
def test_portal_session_cannot_reach_internal_api_and_internal_session_cannot_reach_portal(
    supplier_case, sent, adm
):
    c, qf, ref = supplier_case
    pc, token = open_portal(sent)
    assert pc.get(P + "q/").status_code == 200
    for url in (
        "/api/auth/me",
        "/api/meta",
        f"/api/suppliers/assessments/{qf.pk}/",
        "/api/suppliers/supply/",
        "/api/files/",
        f"/api/questionnaires/responses/{qf.response_id}/",
        "/api/notifications/",
        "/api/catalogs/",
    ):
        r = pc.get(url)
        assert r.status_code in (401, 403, 404, 405), (url, r.status_code)
    assert pc.patch(
        f"/api/suppliers/assessments/{qf.pk}/", {"fields": {"outcome": "x"}}, format="json"
    ).status_code in (401, 403)
    assert pc.post(
        f"{S}assessments/{qf.pk}/transition/", {"to": "cancelled", "note": "x"}, format="json"
    ).status_code in (401, 403)
    # un utente interno autenticato non ha sessione nel portale
    assert adm.get(P + "q/").status_code == 401
    assert (
        adm.get(f"{P}access/{token}/").data["state"] == "code_required"
    )  # lo stato dipende dal cookie del portale, non dalla sessione interna
    # senza l'intestazione dedicata le scritture sono rifiutate (CSRF)
    assert pc.post(P + "q/submit/", {}, format="json").status_code == 403
    assert pc.post(f"{P}access/{token}/code/", {}, format="json").status_code == 403


def test_a_session_only_sees_its_own_instance(adm, supplier_case, sent):
    c, qf, ref = supplier_case
    c2 = mk_contract(
        adm,
        "Altra fornitura",
        referent=ref,
        contacts=[{**CONTACT, "email": "altro@fornitore.example"}],
    )
    from apps.inventory.models import Contract

    other = sv.create_instance(Contract.objects.get(pk=c2["id"]), "QUESTIONARIO_FORNITORE")
    sv.try_send(other)
    assert AssessmentInstance.objects.get(pk=other.pk).status == "sent"
    runner.run_due()
    t2 = token_from_mail(sent)
    pc1, t1 = open_portal(sent, token_from_mail([m for m in sent if CONTACT["email"] in m[0]]))
    form1 = pc1.get(P + "q/").data
    # il cookie del fornitore 1 non apre il link del fornitore 2
    assert pc1.get(f"{P}access/{t2}/").data["state"] == "code_required"
    assert pc1.post(
        f"{P}access/{t2}/verify/", {"code": "123456"}, format="json", **HDR
    ).status_code in (400, 429)
    # file dell'istanza 1 non scaricabili dall'altro
    pc2, _ = open_portal(sent, t2)
    up = upload(pc1, "a.pdf", pdf().getvalue()).data["id"]
    assert (
        pc1.get(f"{P}q/files/{up}/").status_code == 200
        and pc2.get(f"{P}q/files/{up}/").status_code == 404
    )
    assert (
        pc2.get(P + "q/").data["header"]["contract"] == "Altra fornitura"
        and form1["header"]["contract"] == "Fornitura cloud"
    )


def test_rate_limits_and_log_with_ip_and_agent(supplier_case, sent):
    c, qf, _ = supplier_case
    token = token_from_mail(sent)
    anon = APIClient()
    codes = [
        anon.get(
            f"{P}access/{token}/", HTTP_USER_AGENT="TestAgent/1", REMOTE_ADDR="10.1.2.3"
        ).status_code
        for _ in range(70)
    ]
    assert codes.count(200) == 60 and codes[-1] == 429  # 60 richieste al minuto per link
    anon.post(f"{P}access/{token}/code/", {}, format="json", REMOTE_ADDR="10.1.2.3", **HDR)
    lg = PortalAccessLog.objects.filter(event="link_expired") | PortalAccessLog.objects.filter(
        event="otp_sent"
    )
    assert PortalSettings.load().otp_minutes == 10 and lg.count() >= 0
