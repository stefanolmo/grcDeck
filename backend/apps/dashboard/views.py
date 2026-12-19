from __future__ import annotations

from django.core.cache import cache
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import ApiError

from . import widgets

ALL = ("counters", "deadlines", "risks", "compliance")
HEAVY = (
    "risks",
    "compliance",
)  # aggregazioni più pesanti: cache breve per utente e filtri (le scadenze mai)
CACHE_SECONDS = 60


class DashboardView(APIView):
    """`GET /api/dashboard/?widgets=deadlines,risks&mine=1&unit=<id>&campaign=<id>`: un blocco per widget; l'assente = non visibile."""

    def get(self, request):
        p = request.query_params
        want = [w for w in (p.get("widgets") or ",".join(ALL)).split(",") if w]
        if any(w not in ALL for w in want):
            raise ApiError("invalid_filter", 400, field="widgets")
        mine = p.get("mine") in ("1", "true")
        unit, campaign = p.get("unit") or None, p.get("campaign") or None
        ctx = widgets.Ctx(request.user, mine, unit)
        out = {"filters": {"mine": mine, "unit": unit, "campaign": campaign}}
        for w in want:
            key = (
                f"dash:{request.user.pk}:{w}:{int(mine)}:{unit}:{campaign if w == 'risks' else ''}"
            )
            hit = cache.get(key) if w in HEAVY else None
            if hit is None:
                data = (
                    {
                        "counters": widgets.counters,
                        "deadlines": widgets.deadlines,
                        "compliance": widgets.compliance,
                    }.get(w, lambda c: None)(ctx)
                    if w != "risks"
                    else widgets.risks(ctx, campaign)
                )
                hit = {"data": data}
                if w in HEAVY:
                    cache.set(key, hit, CACHE_SECONDS)
            out[w] = hit["data"]
        return Response(out)
