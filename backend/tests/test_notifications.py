import pytest
from django.core import mail
from rest_framework.test import APIClient

from apps.accounts import crypto
from apps.jobs import runner
from apps.jobs.models import Job
from apps.notifications import services
from apps.notifications.models import Notification, NotificationPreference, SmtpSettings, UserDigest
from tests.conftest import make_user

pytestmark = pytest.mark.django_db
N = "/api/notifications/"


@pytest.fixture(autouse=True)
def _locmem(monkeypatch):
    """Le email partono sul backend in memoria, ma la logica SMTP (config, abilitazione) resta quella vera."""
    from django.core.mail import get_connection as real

    monkeypatch.setattr(
        services,
        "get_connection",
        lambda **kw: real(backend="django.core.mail.backends.locmem.EmailBackend"),
    )
    mail.outbox.clear()
    Job.objects.all().delete()


@pytest.fixture
def smtp():
    s = SmtpSettings.load()
    s.enabled, s.host, s.from_email = True, "smtp.example.com", "grace@example.com"
    s.save()
    return s


@pytest.fixture
def adm(api, admin_user):
    api.force_authenticate(admin_user)
    return api


def T(it="Titolo", en="Title"):
    return {"it": it, "en": en}


def test_in_app_notification_and_immediate_email_job(smtp):
    u = make_user("a@example.com")
    n = services.notify(
        u, "assignment", title=T("Nuova azione", "New action"), link="/tasks/actions?open=1"
    )
    assert n.in_app and n.email_mode == "immediate"
    assert Job.objects.filter(kind="notifications.send_notification").count() == 1
    runner.run_due()
    assert len(mail.outbox) == 1
    m = mail.outbox[0]
    assert (
        m.to == ["a@example.com"]
        and "Nuova azione" in m.subject
        and "/tasks/actions?open=1" in m.body
    )
    assert Notification.objects.get().emailed_at is not None
    runner.enqueue("notifications.send_notification", {"id": str(n.pk)})
    runner.run_due()
    assert len(mail.outbox) == 1  # già inviata: nessun doppione


def test_email_follows_user_language(smtp):
    u = make_user("en@example.com")
    u.language = "en"
    u.save()
    services.notify(u, "assignment", title=T("Ciao", "Hello"))
    runner.run_due()
    assert "Hello" in mail.outbox[0].subject


def test_preferences_disable_optional_but_not_mandatory(smtp):
    u = make_user("p@example.com")
    NotificationPreference.objects.create(user=u, kind="assignment", in_app=False, email=False)
    assert services.notify(u, "assignment", title=T()) is None
    NotificationPreference.objects.create(
        user=u, kind="incident_deadline", in_app=False, email=False
    )
    n = services.notify(u, "incident_deadline", title=T("Scadenza", "Deadline"))
    assert (
        n is not None and n.in_app and n.email_mode == "immediate"
    )  # obbligatoria: ignora le preferenze


def test_in_app_off_email_on_still_sends_email(smtp):
    u = make_user("q@example.com")
    NotificationPreference.objects.create(user=u, kind="assignment", in_app=False, email=True)
    n = services.notify(u, "assignment", title=T())
    assert n is not None and not n.in_app and n.email_mode == "immediate"


def test_digest_collects_and_sends_once(smtp):
    from django.utils import timezone

    u = make_user("d@example.com")
    services.notify(u, "due_soon", title=T("Scade domani", "Due tomorrow"))
    services.notify(u, "due_soon", title=T("Scade tra 3 giorni", "Due in 3 days"))
    assert Job.objects.count() == 0  # nessuna email immediata
    assert services.send_digest(u, timezone.now()) == 2
    assert (
        len(mail.outbox) == 1
        and "Scade domani" in mail.outbox[0].body
        and "Scade tra 3 giorni" in mail.outbox[0].body
    )
    assert services.send_digest(u, timezone.now()) == 0 and len(mail.outbox) == 1


def test_digest_none_means_no_digest_email(smtp):
    u = make_user("n@example.com")
    UserDigest.objects.create(user=u, frequency="none")
    n = services.notify(u, "due_soon", title=T())
    assert n.email_mode == "none" and n.in_app


def test_digest_job_runs_at_configured_hour_and_weekday(smtp, monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from apps.notifications.models import NotificationSettings

    u = make_user("w@example.com")
    services.notify(u, "due_soon", title=T("X", "X"))
    NotificationSettings.objects.update_or_create(
        pk=1, defaults={"digest_weekday": 0, "digest_hour": 8}
    )
    rome = ZoneInfo("Europe/Rome")

    class FakeNow:
        @staticmethod
        def at(dt):
            monkeypatch.setattr("django.utils.timezone.now", lambda: dt.astimezone(ZoneInfo("UTC")))

    FakeNow.at(datetime(2027, 3, 9, 8, 5, tzinfo=rome))  # martedì: non è il giorno
    services.digest_job({})
    assert not mail.outbox
    FakeNow.at(datetime(2027, 3, 8, 9, 5, tzinfo=rome))  # lunedì ma ore 9: non è l'ora
    services.digest_job({})
    assert not mail.outbox
    FakeNow.at(datetime(2027, 3, 8, 8, 5, tzinfo=rome))  # lunedì 08:05
    services.digest_job({})
    assert len(mail.outbox) == 1 and mail.outbox[0].to == ["w@example.com"]


def test_smtp_not_configured_fails_job_without_retries():
    u = make_user("s@example.com")
    services.notify(u, "assignment", title=T())
    runner.run_due()
    j = Job.objects.get(kind="notifications.send_notification")
    assert j.status == "failed" and j.attempts == 1 and "smtp_not_configured" in j.last_error


def test_bell_list_unread_count_and_mark_read():
    u = make_user("b@example.com")
    services.notify(u, "state_change", title=T("Uno", "One"))
    services.notify(u, "state_change", title=T("Due", "Two"))
    c = APIClient()
    c.force_authenticate(u)
    r = c.get(N).data
    assert r["unread"] == 2 and [i["title"] for i in r["items"]] == ["Due", "Uno"]
    assert c.post(f"{N}read/", {"ids": [r["items"][0]["id"]]}, format="json").data["marked"] == 1
    r = c.get(N).data
    assert r["unread"] == 1 and r["items"][0]["title"] == "Uno"  # non lette per prime
    assert c.post(f"{N}read/", {"all": True}, format="json").data["marked"] == 1
    assert c.post(f"{N}read/", {}, format="json").status_code == 400
    other = APIClient()
    other.force_authenticate(make_user("o@example.com"))
    assert other.get(N).data["items"] == []  # ognuno vede solo le proprie


def test_preferences_api_roundtrip_and_mandatory_locked():
    u = make_user("pr@example.com")
    c = APIClient()
    c.force_authenticate(u)
    d = c.get(f"{N}preferences/").data
    kinds = {k["kind"]: k for k in d["kinds"]}
    assert (
        d["digest"] == "weekly"
        and kinds["incident_deadline"]["mandatory"]
        and "glpi_sync_failed" not in kinds
    )
    r = c.put(
        f"{N}preferences/",
        {
            "digest": "daily",
            "kinds": [
                {"kind": "assignment", "in_app": True, "email": False},
                {"kind": "incident_deadline", "in_app": False, "email": False},
            ],
        },
        format="json",
    )
    k = {x["kind"]: x for x in r.data["kinds"]}
    assert r.data["digest"] == "daily" and k["assignment"]["email"] is False
    assert (
        k["incident_deadline"]["in_app"] and k["incident_deadline"]["email"]
    )  # obbligatoria: invariata
    assert c.put(f"{N}preferences/", {"digest": "mai"}, format="json").status_code == 400
    assert c.put(f"{N}preferences/", {"kinds": [{"kind": "boh"}]}, format="json").status_code == 400


def test_smtp_settings_admin_only_password_encrypted_and_never_returned(adm):
    r = adm.put(
        f"{N}admin/smtp/",
        {
            "host": "smtp.x.it",
            "port": 465,
            "security": "ssl",
            "username": "u",
            "password": "segretissima",
            "from_email": "g@x.it",
            "enabled": True,
        },
        format="json",
    )
    assert r.status_code == 200 and r.data["password_set"] is True and "password" not in r.data
    assert "segretissima" not in str(adm.get(f"{N}admin/smtp/").data)
    s = SmtpSettings.load()
    assert s.password_enc != "segretissima" and crypto.decrypt(s.password_enc) == "segretissima"
    adm.put(f"{N}admin/smtp/", {"port": 25}, format="json")  # senza password: invariata
    assert crypto.decrypt(SmtpSettings.load().password_enc) == "segretissima"
    assert adm.put(f"{N}admin/smtp/", {"port": 99999}, format="json").status_code == 400
    assert adm.put(f"{N}admin/smtp/", {"security": "boh"}, format="json").status_code == 400
    adm.put(f"{N}admin/smtp/", {"clear_password": True}, format="json")
    assert SmtpSettings.load().password_enc == ""
    other = APIClient()
    other.force_authenticate(make_user("x@example.com"))
    assert other.get(f"{N}admin/smtp/").status_code == 403


def test_smtp_test_email(adm, smtp):
    r = adm.post(f"{N}admin/smtp/test/", {"to": "dest@example.com"}, format="json")
    assert r.status_code == 200 and mail.outbox[0].to == ["dest@example.com"]


def test_smtp_test_without_config_is_409(adm):
    assert adm.post(f"{N}admin/smtp/test/", {}, format="json").data["code"] == "smtp_not_configured"


def test_notification_settings_validation(adm):
    assert (
        adm.put(f"{N}admin/settings/", {"digest_hour": 7, "digest_weekday": 4}, format="json").data[
            "digest_hour"
        ]
        == 7
    )
    assert adm.put(f"{N}admin/settings/", {"digest_hour": 24}, format="json").status_code == 400
    assert adm.put(f"{N}admin/settings/", {"digest_weekday": "x"}, format="json").status_code == 400


def test_system_status_endpoint(adm):
    runner.beat()
    d = adm.get("/api/jobs/status/").data
    assert d["worker_alive"] is True and "notifications.digest" in [
        s["key"] for s in d["schedules"]
    ]
    other = APIClient()
    other.force_authenticate(make_user("y@example.com"))
    assert other.get("/api/jobs/status/").status_code == 403


def test_backend_certificate_verification_is_optional():
    import ssl

    strict = services.GraceSmtpBackend(host="x", port=25)
    lax = services.GraceSmtpBackend(host="x", port=25, verify_certificate=False)
    assert strict.ssl_context.verify_mode == ssl.CERT_REQUIRED and strict.ssl_context.check_hostname
    assert lax.ssl_context.verify_mode == ssl.CERT_NONE and not lax.ssl_context.check_hostname


def test_smtp_settings_expose_verify_flag(adm):
    assert adm.get(f"{N}admin/smtp/").data["verify_certificate"] is True
    r = adm.put(f"{N}admin/smtp/", {"verify_certificate": False}, format="json")
    assert r.data["verify_certificate"] is False and SmtpSettings.load().verify_certificate is False


def _fake_smtp(starttls: bool):
    """Mini server SMTP in chiaro su una porta locale: banner 220 e risposta a EHLO (con o senza STARTTLS)."""
    import socket
    import threading

    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)

    def serve():
        srv.settimeout(5)
        try:
            while True:
                conn, _ = srv.accept()
                conn.settimeout(3)
                try:
                    conn.sendall(b"220 fake ESMTP\r\n")
                    while True:
                        line = conn.recv(1024)
                        if not line:
                            break
                        cmd = line.strip().upper()
                        if cmd.startswith(b"EHLO"):
                            feats = (
                                b"250-fake\r\n"
                                + (b"250-STARTTLS\r\n" if starttls else b"")
                                + b"250 AUTH LOGIN\r\n"
                            )
                            conn.sendall(feats)
                        elif cmd.startswith(b"QUIT"):
                            conn.sendall(b"221 bye\r\n")
                            break
                        else:
                            conn.sendall(b"502 no\r\n")
                except OSError:
                    pass
                finally:
                    conn.close()
        except OSError:
            pass

    threading.Thread(target=serve, daemon=True).start()
    return srv, srv.getsockname()[1]


def test_diagnose_detects_starttls_and_plain_servers(adm):
    srv, port = _fake_smtp(starttls=True)
    d = adm.post(
        f"{N}admin/smtp/diagnose/", {"host": "127.0.0.1", "port": port}, format="json"
    ).data
    by = {s["step"]: s for s in d["steps"]}
    assert (
        by["tcp"]["ok"]
        and by["plain"]["ok"]
        and by["starttls_offered"]["ok"]
        and by["auth_offered"]["ok"]
    )
    assert not by["implicit_tls"]["ok"] and d["recommended"] == "starttls"
    srv.close()
    srv, port = _fake_smtp(starttls=False)
    d = adm.post(
        f"{N}admin/smtp/diagnose/", {"host": "127.0.0.1", "port": port}, format="json"
    ).data
    assert d["recommended"] == "none"
    srv.close()


def test_diagnose_reports_unreachable_host_and_missing_host(adm):
    d = adm.post(f"{N}admin/smtp/diagnose/", {"host": "127.0.0.1", "port": 1}, format="json").data
    assert d["steps"][0]["step"] == "tcp" and not d["steps"][0]["ok"] and d["recommended"] is None
    assert (
        adm.post(f"{N}admin/smtp/diagnose/", {}, format="json").data["steps"][0]["detail"]
        == "host_missing"
    )
