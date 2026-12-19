"""Portale fornitori (§9.6): link con token, codice monouso, sessione limitata, file, registro degli accessi."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.accounts import crypto
from apps.core.exceptions import ApiError
from apps.jobs.registry import job
from apps.jobs.runner import enqueue

from .models import PortalAccess, PortalAccessLog, PortalSession, PortalSettings

MAX_OTP_ATTEMPTS = 5
OTP_RESEND_SECONDS = 60
COOKIE = "grc_portal"


def sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def public_base() -> str:
    return (PortalSettings.load().public_url or settings.PUBLIC_URL).rstrip("/")


def log(access, request_meta: dict | None, event: str, detail: str = ""):
    m = request_meta or {}
    PortalAccessLog.objects.create(
        access=access,
        ip=(m.get("ip") or "")[:64],
        user_agent=(m.get("ua") or "")[:300],
        event=event,
        detail=detail[:200],
    )


# --- limitazione di frequenza (per IP e per link) ---------------------------------------------------------------------------
def hit(key: str, limit: int, window: int = 60) -> bool:
    """True se la richiesta è ammessa. Contatore a finestra fissa nella cache."""
    k = f"portal:rl:{key}"
    if cache.add(k, 1, window):
        return True
    try:
        return cache.incr(k) <= limit
    except ValueError:
        cache.set(k, 1, window)
        return True


# --- accesso ----------------------------------------------------------------------------------------------------------------------------
def revoke(instance, reason: str = "revoked") -> None:
    now = timezone.now()
    for a in PortalAccess.objects.filter(instance=instance, revoked_at__isnull=True):
        PortalAccess.objects.filter(pk=a.pk).update(revoked_at=now, revoked_reason=reason)
        PortalSession.objects.filter(access=a).delete()


def issue_access(instance, *, kind: str = "invite") -> str:
    """Nuovo link per il contatto dell'istanza (i precedenti decadono: il token si salva solo come hash, quindi per un sollecito se ne emette uno nuovo)."""
    contact = instance.recipient_contact or {}
    email = str(contact.get("email", "")).strip()
    if not email:
        raise ApiError("recipient_missing", 409)
    cfg = PortalSettings.load()
    revoke(instance, reason="replaced")
    token = secrets.token_urlsafe(32)  # 32 byte casuali
    base = instance.due_date or timezone.localdate()
    base = max(base, timezone.localdate())
    expires = timezone.make_aware(
        datetime.combine(
            base + timedelta(days=cfg.link_extra_days), datetime.max.time().replace(microsecond=0)
        )
    )
    access = PortalAccess.objects.create(
        instance=instance,
        contact_email=email[:254],
        contact_name=str(contact.get("name", ""))[:200],
        language=contact.get("language") if contact.get("language") in ("it", "en") else "it",
        token_hash=sha(token),
        expires_at=expires,
    )
    log(access, None, f"link_{kind}")
    enqueue(
        "portal.send_mail",
        {"access": str(access.pk), "kind": kind, "secret": crypto.encrypt(token)},
    )
    return token


def find_access(token: str) -> PortalAccess | None:
    if not token or len(token) > 100:
        return None
    return (
        PortalAccess.objects.select_related("instance__contract")
        .filter(token_hash=sha(token))
        .first()
    )


def access_state(access: PortalAccess) -> str:
    """valid | expired | revoked | closed (istanza chiusa/annullata)."""
    if access.revoked_at is not None:
        return "revoked"
    if access.expires_at < timezone.now():
        return "expired"
    if access.instance.status in ("closed", "cancelled"):
        return "closed"
    return "valid"


def request_code(access: PortalAccess, meta: dict) -> None:
    now = timezone.now()
    if access.otp_sent_at and (now - access.otp_sent_at).total_seconds() < OTP_RESEND_SECONDS:
        raise ApiError("otp_too_soon", 429)
    code = f"{secrets.randbelow(1_000_000):06d}"
    cfg = PortalSettings.load()
    PortalAccess.objects.filter(pk=access.pk).update(
        otp_hash=sha(f"{access.pk}:{code}"),
        otp_expires_at=now + timedelta(minutes=cfg.otp_minutes),
        otp_attempts=0,
        otp_sent_at=now,
    )
    log(access, meta, "otp_sent")
    enqueue(
        "portal.send_mail",
        {"access": str(access.pk), "kind": "otp", "secret": crypto.encrypt(code)},
    )


def verify_code(access: PortalAccess, code: str, meta: dict) -> str:
    """Controlla il codice monouso e apre la sessione; ritorna la chiave di sessione (da mettere nel cookie)."""
    access.refresh_from_db()
    now = timezone.now()
    if not access.otp_hash or access.otp_expires_at is None or access.otp_expires_at < now:
        log(access, meta, "otp_fail", "expired")
        raise ApiError("otp_expired", 400)
    if access.otp_attempts >= MAX_OTP_ATTEMPTS:
        log(access, meta, "otp_fail", "locked")
        raise ApiError("otp_locked", 429)
    PortalAccess.objects.filter(pk=access.pk).update(otp_attempts=access.otp_attempts + 1)
    ok = hmac.compare_digest(access.otp_hash, sha(f"{access.pk}:{str(code).strip()}"))
    if not ok:
        log(access, meta, "otp_fail", "wrong")
        raise ApiError("otp_invalid", 400)
    PortalAccess.objects.filter(pk=access.pk).update(
        otp_hash="", otp_expires_at=None, otp_attempts=0
    )  # monouso
    key = secrets.token_urlsafe(32)
    cfg = PortalSettings.load()
    PortalSession.objects.create(
        key_hash=sha(key),
        access=access,
        expires_at=min(now + timedelta(minutes=cfg.session_minutes), access.expires_at),
    )
    log(access, meta, "otp_ok")
    return key


def session_access(key: str | None) -> PortalAccess | None:
    """Accesso valido per la chiave di sessione del cookie; la sessione scorre fino alla scadenza del link."""
    if not key:
        return None
    s = (
        PortalSession.objects.select_related("access__instance__contract")
        .filter(key_hash=sha(key))
        .first()
    )
    if s is None or s.expires_at < timezone.now() or access_state(s.access) != "valid":
        return None
    cfg = PortalSettings.load()
    new_exp = min(timezone.now() + timedelta(minutes=cfg.session_minutes), s.access.expires_at)
    if new_exp > s.expires_at:
        PortalSession.objects.filter(pk=s.pk).update(expires_at=new_exp)
    return s.access


def logout(key: str | None) -> None:
    if key:
        PortalSession.objects.filter(key_hash=sha(key)).delete()


# --- email -------------------------------------------------------------------------------------------------------------------------------
TEXTS = {
    "invite": (
        {
            "it": "Questionario di sicurezza da compilare: {subject}",
            "en": "Security questionnaire to complete: {subject}",
        },
        {
            "it": "Buongiorno {name},\n\nè stato richiesto di compilare un questionario relativo a: {subject}.\nScadenza: {due}.\n\nApri il questionario (il link è personale, non inoltrarlo):\n{link}\n\nAll'apertura riceverai un codice di accesso monouso a questo indirizzo.\n",
            "en": "Hello {name},\n\nyou are asked to complete a questionnaire about: {subject}.\nDue date: {due}.\n\nOpen the questionnaire (the link is personal, do not forward it):\n{link}\n\nWhen you open it you will receive a one-time access code at this address.\n",
        },
    ),
    "otp": (
        {"it": "Codice di accesso: {code}", "en": "Access code: {code}"},
        {
            "it": "Il tuo codice di accesso monouso è: {code}\nÈ valido {minutes} minuti. Se non l'hai richiesto, ignora questo messaggio.\n",
            "en": "Your one-time access code is: {code}\nIt is valid for {minutes} minutes. If you did not request it, please ignore this message.\n",
        },
    ),
}
TEXTS["reminder"] = (
    {
        "it": "Promemoria: questionario da completare – {subject}",
        "en": "Reminder: questionnaire to complete – {subject}",
    },
    TEXTS["invite"][1],
)
TEXTS["reopen"] = (
    {
        "it": "Integrazioni richieste: {subject}",
        "en": "Additional information requested: {subject}",
    },
    {
        "it": "Buongiorno {name},\n\nsono richieste integrazioni al questionario relativo a: {subject}.\nNuova scadenza: {due}.\n\nApri il questionario (link personale):\n{link}\n",
        "en": "Hello {name},\n\nadditional information is requested for the questionnaire about: {subject}.\nNew due date: {due}.\n\nOpen the questionnaire (personal link):\n{link}\n",
    },
)


@job("portal.send_mail")
def send_mail_job(payload):
    from apps.notifications.services import send_email

    access = (
        PortalAccess.objects.select_related("instance__contract")
        .filter(pk=payload["access"])
        .first()
    )
    if access is None or access.revoked_at is not None:
        return
    secret = crypto.decrypt(payload["secret"])
    lang = access.language
    kind = payload["kind"]
    inst = access.instance
    subject_text = (inst.contract.subject or inst.contract.name or "")[:200]
    due = (
        inst.due_date.strftime("%d/%m/%Y" if lang == "it" else "%Y-%m-%d") if inst.due_date else "—"
    )
    ctx = {
        "name": access.contact_name or "",
        "subject": subject_text,
        "due": due,
        "link": f"{public_base()}/portal/{secret}" if kind != "otp" else "",
        "code": secret if kind == "otp" else "",
        "minutes": PortalSettings.load().otp_minutes,
    }
    title, body = TEXTS[kind]
    send_email([access.contact_email], title[lang].format(**ctx), body[lang].format(**ctx))
