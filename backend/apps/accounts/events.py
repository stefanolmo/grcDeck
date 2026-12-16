from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import AuthEvent


def client_ip(request) -> str | None:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded and settings.SECURE_PROXY_SSL_HEADER:  # fidati solo se dietro proxy dichiarato
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def record(request, kind, *, success, method="local", email="", user=None, reason=""):
    return AuthEvent.objects.create(
        kind=kind,
        success=success,
        method=method,
        email=(email or "")[:254].lower(),
        user=user,
        ip=client_ip(request),
        reason=reason,
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:300],
    )


def is_locked_out(email: str) -> bool:
    """True se ci sono troppi login locali falliti recenti, senza un successo in mezzo."""
    since = timezone.now() - timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
    qs = AuthEvent.objects.filter(
        kind=AuthEvent.Kind.LOGIN, method="local", email=email.lower(), created_at__gte=since
    ).order_by("-created_at")
    failures = 0
    for success in qs.values_list("success", flat=True)[: settings.LOGIN_MAX_FAILURES]:
        if success:
            return False
        failures += 1
    return failures >= settings.LOGIN_MAX_FAILURES
