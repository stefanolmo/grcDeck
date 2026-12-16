import logging

from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from rest_framework.response import Response
from rest_framework.views import APIView

from .modules import MODULES, role_at_least

logger = logging.getLogger(__name__)


def csrf_failure(request, reason=""):
    """403 JSON con il motivo reale (cookie mancante, origine non fidata...) anche nei log."""
    logger.warning(
        "CSRF rifiutato: %s | origin=%s host=%s cookie=%s",
        reason,
        request.META.get("HTTP_ORIGIN"),
        request.get_host(),
        "csrftoken" in request.COOKIES,
    )
    return JsonResponse({"code": "csrf_failed", "reason": reason}, status=403)


def health(request):
    """Liveness/readiness per Docker e reverse proxy."""
    try:
        with connection.cursor() as cur:
            cur.execute("SELECT 1")
    except Exception:
        return JsonResponse({"status": "error"}, status=503)
    return JsonResponse({"status": "ok"})


class ModulesView(APIView):
    """Sezioni visibili all'utente corrente: il frontend costruisce il menu da qui."""

    def get(self, request):
        user = request.user
        disabled = settings.DISABLED_MODULES
        items = [
            {"key": m.key, "icon": m.icon, "group": m.group, "path": f"/{m.key}"}
            for m in MODULES
            if m.key not in disabled and (user.is_admin or role_at_least(user.role, m.min_role))
        ]
        return Response(items)
