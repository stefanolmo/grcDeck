"""Creazione e invio delle notifiche (in-app, email immediata, riepilogo periodico)."""

from __future__ import annotations

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection
from django.utils import timezone

from apps.accounts import crypto
from apps.core.exceptions import ApiError
from apps.jobs.registry import PermanentJobError, job
from apps.jobs.runner import enqueue

from .kinds import get_kind
from .models import Notification, NotificationPreference, SmtpSettings, UserDigest


def _pick(texts: dict, lang: str) -> str:
    return texts.get(lang) or texts.get("it") or next(iter(texts.values()), "")


def _abs(link: str) -> str:
    return f"{settings.PUBLIC_URL}{link}" if link.startswith("/") else link


def effective_prefs(user, kind_key: str) -> tuple[bool, str]:
    """(in_app, email_mode) effettivi per utente e tipo; le notifiche obbligatorie non si disattivano."""
    kind = get_kind(kind_key)
    if kind is None:
        return True, "none"
    pref = NotificationPreference.objects.filter(user=user, kind=kind_key).first()
    in_app = True if kind.mandatory or pref is None else pref.in_app
    wants_email = True if kind.mandatory or pref is None else pref.email
    mode = kind.default_email if wants_email else "none"
    return in_app, mode


def notify(
    user, kind_key: str, *, title: dict, body: dict | None = None, link: str = ""
) -> Notification | None:
    """Crea una notifica per un utente rispettando le sue preferenze. Ritorna None se non si invia nulla."""
    if not user.is_active:
        return None
    in_app, mode = effective_prefs(user, kind_key)
    if not in_app and mode == "none":
        return None
    if mode != "none":
        # senza indirizzo non c'è email; il riepilogo vale solo se l'utente non l'ha disattivato
        if not user.email:
            mode = "none"
        elif mode == "digest" and _digest_frequency(user) == UserDigest.Frequency.NONE:
            mode = "none"
    n = Notification.objects.create(
        user=user,
        kind=kind_key,
        title=title,
        body=body or {},
        link=link,
        in_app=in_app,
        email_mode=mode,
    )
    if mode == "immediate":
        enqueue("notifications.send_notification", {"id": str(n.pk)})
    return n


def _digest_frequency(user) -> str:
    d = UserDigest.objects.filter(user=user).first()
    return d.frequency if d else UserDigest.Frequency.WEEKLY


# --- SMTP ------------------------------------------------------------------------------
def smtp_connection(cfg: SmtpSettings | None = None):
    cfg = cfg or SmtpSettings.load()
    if not (cfg.enabled and cfg.host and cfg.from_email):
        raise PermanentJobError("smtp_not_configured")
    return get_connection(
        backend="django.core.mail.backends.smtp.EmailBackend",
        host=cfg.host,
        port=cfg.port,
        username=cfg.username or None,
        password=crypto.decrypt(cfg.password_enc) or None,
        use_tls=cfg.security == SmtpSettings.Security.STARTTLS,
        use_ssl=cfg.security == SmtpSettings.Security.SSL,
        timeout=15,
    )


def send_email(
    to: list[str], subject: str, text: str, html: str | None = None, cfg: SmtpSettings | None = None
):
    cfg = cfg or SmtpSettings.load()
    conn = smtp_connection(cfg)
    sender = f"{cfg.from_name} <{cfg.from_email}>" if cfg.from_name else cfg.from_email
    msg = EmailMultiAlternatives(subject, text, sender, to, connection=conn)
    if html:
        msg.attach_alternative(html, "text/html")
    msg.send()


def _render_one(n: Notification, lang: str) -> tuple[str, str]:
    title, body = _pick(n.title, lang), _pick(n.body, lang)
    text = "\n".join(p for p in (title, body, _abs(n.link)) if p)
    return title, text


@job("notifications.send_notification")
def send_notification_job(payload):
    n = Notification.objects.select_related("user").filter(pk=payload["id"]).first()
    if n is None or n.emailed_at is not None:
        return
    lang = getattr(n.user, "language", "it") or "it"
    title, text = _render_one(n, lang)
    send_email([n.user.email], f"[GRaCe] {title}", text)
    Notification.objects.filter(pk=n.pk).update(emailed_at=timezone.now())


@job("system.send_email")
def send_email_job(payload):
    send_email(payload["to"], payload["subject"], payload["text"], payload.get("html"))


# --- Riepilogo periodico -----------------------------------------------------------------
@job("notifications.digest")
def digest_job(payload):
    """Ogni ora: invia il riepilogo agli utenti per cui è il momento (giorno/ora da NotificationSettings)."""
    from zoneinfo import ZoneInfo

    from apps.accounts.models import User

    from .models import NotificationSettings

    cfg = NotificationSettings.load()
    now = timezone.now()
    local = now.astimezone(ZoneInfo(settings.TIME_ZONE))
    if local.hour != cfg.digest_hour:
        return
    for user in User.objects.filter(is_active=True).exclude(email=""):
        freq = _digest_frequency(user)
        if freq == UserDigest.Frequency.NONE:
            continue
        if freq == UserDigest.Frequency.WEEKLY and local.weekday() != cfg.digest_weekday:
            continue
        send_digest(user, now)


def send_digest(user, now) -> int:
    pending = list(
        Notification.objects.filter(
            user=user, email_mode="digest", emailed_at__isnull=True
        ).order_by("created_at")
    )
    if not pending:
        return 0
    lang = getattr(user, "language", "it") or "it"
    lines = []
    for n in pending:
        title = _pick(n.title, lang)
        lines.append(f"- {title}" + (f" — {_abs(n.link)}" if n.link else ""))
    head = "Riepilogo delle notifiche:" if lang == "it" else "Notification summary:"
    send_email(
        [user.email],
        "[GRaCe] " + ("Riepilogo" if lang == "it" else "Summary"),
        head + "\n\n" + "\n".join(lines),
    )
    Notification.objects.filter(pk__in=[n.pk for n in pending]).update(emailed_at=now)
    UserDigest.objects.update_or_create(user=user, defaults={"last_sent_at": now})
    return len(pending)


def require_smtp_ready(cfg: SmtpSettings):
    if not (cfg.enabled and cfg.host and cfg.from_email):
        raise ApiError("smtp_not_configured", 409)
