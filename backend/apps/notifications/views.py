from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import crypto
from apps.core.exceptions import ApiError
from apps.core.permissions import IsAdminRole

from . import services
from .kinds import all_kinds
from .models import (
    Notification,
    NotificationPreference,
    NotificationSettings,
    SmtpSettings,
    UserDigest,
)


def _n(n: Notification, lang: str) -> dict:
    return {
        "id": str(n.pk),
        "kind": n.kind,
        "title": services._pick(n.title, lang),
        "body": services._pick(n.body, lang),
        "link": n.link,
        "created_at": n.created_at,
        "read": n.read_at is not None,
    }


class NotificationListView(APIView):
    """Campanella: le proprie notifiche in-app (non lette per prime) e il conteggio."""

    def get(self, request):
        lang = getattr(request.user, "language", "it") or "it"
        mine = Notification.objects.filter(user=request.user, in_app=True)
        unread = mine.filter(read_at__isnull=True)
        items = list(unread.order_by("-created_at")[:30])
        if len(items) < 30:
            items += list(
                mine.filter(read_at__isnull=False).order_by("-created_at")[: 30 - len(items)]
            )
        return Response({"unread": unread.count(), "items": [_n(n, lang) for n in items]})


class NotificationReadView(APIView):
    def post(self, request):
        qs = Notification.objects.filter(user=request.user, read_at__isnull=True)
        ids = request.data.get("ids")
        if not request.data.get("all"):
            if not isinstance(ids, list):
                raise ApiError("invalid_request", 400)
            qs = qs.filter(pk__in=ids)
        return Response({"marked": qs.update(read_at=timezone.now())})


class PreferencesView(APIView):
    def get(self, request):
        prefs = {p.kind: p for p in NotificationPreference.objects.filter(user=request.user)}
        d = UserDigest.objects.filter(user=request.user).first()
        return Response(
            {
                "digest": d.frequency if d else UserDigest.Frequency.WEEKLY,
                "kinds": [
                    {
                        "kind": k.key,
                        "mandatory": k.mandatory,
                        "in_app": True
                        if k.mandatory
                        else (prefs[k.key].in_app if k.key in prefs else True),
                        "email": True
                        if k.mandatory
                        else (prefs[k.key].email if k.key in prefs else True),
                    }
                    for k in all_kinds()
                    if not k.admin_only or request.user.is_admin
                ],
            }
        )

    def put(self, request):
        d = request.data
        if "digest" in d:
            if d["digest"] not in UserDigest.Frequency.values:
                raise ApiError("invalid_request", 400)
            UserDigest.objects.update_or_create(
                user=request.user, defaults={"frequency": d["digest"]}
            )
        valid = {k.key: k for k in all_kinds()}
        for row in d.get("kinds") or []:
            k = valid.get(row.get("kind"))
            if k is None:
                raise ApiError("invalid_request", 400)
            if k.mandatory:
                continue  # non disattivabili
            NotificationPreference.objects.update_or_create(
                user=request.user,
                kind=k.key,
                defaults={
                    "in_app": bool(row.get("in_app", True)),
                    "email": bool(row.get("email", True)),
                },
            )
        return self.get(request)


class SmtpView(APIView):
    permission_classes = [IsAdminRole]

    @staticmethod
    def _present(c: SmtpSettings):
        return {
            "enabled": c.enabled,
            "host": c.host,
            "port": c.port,
            "security": c.security,
            "username": c.username,
            "verify_certificate": c.verify_certificate,
            "password_set": bool(c.password_enc),  # la password non esce mai
            "from_email": c.from_email,
            "from_name": c.from_name,
        }

    def get(self, request):
        return Response(self._present(SmtpSettings.load()))

    def put(self, request):
        c, d = SmtpSettings.load(), request.data
        if "security" in d and d["security"] not in SmtpSettings.Security.values:
            raise ApiError("invalid_request", 400)
        for f in ("host", "username", "from_email", "from_name"):
            if f in d:
                setattr(c, f, str(d[f] or "").strip())
        if "port" in d:
            try:
                c.port = int(d["port"])
            except (TypeError, ValueError) as exc:
                raise ApiError("invalid_request", 400) from exc
            if not 1 <= c.port <= 65535:
                raise ApiError("invalid_request", 400)
        for f in ("security", "enabled", "verify_certificate"):
            if f in d:
                setattr(c, f, d[f])
        if d.get("password"):  # vuota = invariata
            c.password_enc = crypto.encrypt(str(d["password"]))
        if d.get("clear_password"):
            c.password_enc = ""
        c.updated_at = timezone.now()
        c.save()
        return Response(self._present(c))


class SmtpTestView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request):
        to = str(request.data.get("to") or request.user.email).strip()
        if "@" not in to:
            raise ApiError("invalid_request", 400)
        cfg = SmtpSettings.load()
        services.require_smtp_ready(cfg)
        try:
            services.send_email(
                [to],
                "[GRaCe] Email di prova / Test email",
                "Se leggi questo messaggio, la configurazione SMTP di GRaCe funziona.\n"
                "If you can read this message, GRaCe's SMTP configuration works.",
                cfg=cfg,
            )
        except Exception as exc:  # noqa: BLE001 — l'errore di rete/SMTP si mostra all'admin
            raise ApiError(
                "smtp_test_failed", 502, detail=f"{type(exc).__name__}: {exc}"[:300]
            ) from exc
        return Response({"sent_to": to})


class SmtpDiagnoseView(APIView):
    """Prova la connessione (senza inviare né autenticarsi) con host e porta salvati, o con quelli passati nel corpo."""

    permission_classes = [IsAdminRole]

    def post(self, request):
        cfg = SmtpSettings.load()
        host = str(request.data.get("host") or cfg.host).strip()
        try:
            port = int(request.data.get("port") or cfg.port)
        except (TypeError, ValueError) as exc:
            raise ApiError("invalid_request", 400) from exc
        probe = SmtpSettings(host=host, port=port)
        return Response(services.diagnose(probe))


class SettingsView(APIView):
    permission_classes = [IsAdminRole]

    @staticmethod
    def _present(s):
        return {
            "digest_weekday": s.digest_weekday,
            "digest_hour": s.digest_hour,
            "default_reminder_days": s.default_reminder_days,
            "ack_reminder_days": s.ack_reminder_days,
        }

    def get(self, request):
        return Response(self._present(NotificationSettings.load()))

    def put(self, request):
        s, d = NotificationSettings.load(), request.data
        bounds = {
            "digest_weekday": (0, 6),
            "digest_hour": (0, 23),
            "default_reminder_days": (0, 90),
            "ack_reminder_days": (1, 90),
        }
        for f, (lo, hi) in bounds.items():
            if f in d:
                try:
                    v = int(d[f])
                except (TypeError, ValueError) as exc:
                    raise ApiError("invalid_request", 400) from exc
                if not lo <= v <= hi:
                    raise ApiError("invalid_request", 400)
                setattr(s, f, v)
        s.updated_at = timezone.now()
        s.save()
        return Response(self._present(s))
