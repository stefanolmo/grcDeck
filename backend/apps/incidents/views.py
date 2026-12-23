from __future__ import annotations

from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import crypto
from apps.core.exceptions import ApiError
from apps.core.permissions import IsAdminRole
from apps.entities import scoping
from apps.entities import services as entity_services
from apps.entities.registry import get_spec
from apps.jobs.runner import enqueue

from . import glpi, rto, services, sync
from .models import GlpiSettings, GlpiSyncLog, Incident, IncidentNotification


def _get(key, pk, user, action="view"):
    spec = get_spec(key)
    obj = scoping.restrict(spec.model.objects.filter(pk=pk), spec, user, action).first()
    if obj is None:
        raise ApiError("not_found", 404)
    return obj


def _need(user, resource, action):
    if not user.can(resource, action):
        raise ApiError("permission_denied", 403)


def _notification_row(n: IncidentNotification, catalog: dict, at) -> dict:
    item = catalog.get(n.step)
    remaining = (n.due_at - at).total_seconds() if n.due_at and n.status == "to_send" else None
    return {
        "id": str(n.pk),
        "incident": str(n.incident_id),
        "regime": n.regime,
        "step": n.step,
        "label": item.labels if item else {"it": n.step},
        "base": (item.data.get("base") if item else None),
        "previous_step": (item.data.get("previous_step") if item else None),
        "due_at": n.due_at,
        "window_start": n.window_start,
        "status": n.status,
        "sent_at": n.sent_at,
        "protocol_reference": n.protocol_reference,
        "not_due_reason": n.not_due_reason,
        "attachment": n.attachment,
        "remaining_seconds": remaining,
        "overdue": bool(remaining is not None and remaining < 0),
    }


class OverviewView(APIView):
    """Scheda incidente: passi di notifica con countdown, proposte (Bene ICT → PSNC) e gruppi calcolati dai sistemi."""

    def get(self, request, pk):
        inc = _get("incident", pk, request.user)
        at = timezone.now()
        catalog = {i.code: i for i in services.steps()}
        order = {c: n for n, c in enumerate(catalog)}
        rows = [
            _notification_row(n, catalog, at)
            for n in IncidentNotification.objects.filter(incident=inc)
        ]
        rows.sort(key=lambda r: order.get(r["step"], 99))
        hints = services.system_hints(inc)
        return Response(
            {
                "now": at,
                "notifications": rows,
                "proposals": {
                    "psnc": bool(hints["ict_systems"]) and not inc.psnc_relevant,
                    "ict_systems": hints["ict_systems"],
                },
                "groups": hints["groups"],
                "campaign": hints["campaign"],
            }
        )


class RegisterView(APIView):
    """Registra l'invio di una notifica (data, protocollo, allegato) o la dichiara «non dovuta» con motivazione; o la rimette da inviare (approve)."""

    def post(self, request, pk):
        n = _get("incident_notification", pk, request.user)
        d = request.data
        to = str(d.get("to") or "")
        if to not in ("sent", "not_due", "to_send"):
            raise ApiError("invalid_request", 400)
        obj = entity_services.transition(
            get_spec("incident_notification"),
            n,
            request.user,
            to,
            str(d.get("note") or ""),
            data={
                "sent_at": d.get("sent_at"),
                "protocol_reference": d.get("protocol_reference"),
                "attachment": d.get("attachment") or [],
            },
        )
        return Response({"id": str(obj.pk), "status": obj.status})


class DeadlinesView(APIView):
    """Passi ancora da inviare in tutti gli incidenti visibili, dal più urgente (scadute prima, poi le prossime; senza termine in fondo)."""

    def get(self, request):
        _need(request.user, "incident_notification", "view")
        ispec = get_spec("incident")
        visible = scoping.restrict(
            Incident.objects.exclude(status="closed"), ispec, request.user, "view"
        )
        at = timezone.now()
        catalog = {i.code: i for i in services.steps()}
        qs = IncidentNotification.objects.filter(
            status="to_send", incident__in=visible
        ).select_related("incident")
        rows = []
        for n in qs:
            r = _notification_row(n, catalog, at)
            r["incident_name"] = n.incident.name
            r["incident_code"] = ispec.code(n.incident.incremental_id)
            rows.append(r)
        rows.sort(key=lambda r: (r["remaining_seconds"] is None, r["remaining_seconds"] or 0))
        return Response({"results": rows[:300], "count": len(rows)})


class ActionsView(APIView):
    def post(self, request, pk):
        inc = _get("incident", pk, request.user)
        _need(request.user, "action", "create")
        title = str(request.data.get("title") or "").strip()
        if not title:
            raise ApiError("invalid_field", 400, field="title", reason="required")
        a = services.create_action(
            request.user,
            inc,
            title[:300],
            description=str(request.data.get("description") or ""),
            assignee=request.data.get("assignee") or None,
            due_date=request.data.get("due_date") or None,
        )
        return Response({"id": str(a.pk)}, status=201)


# --- connettore GLPI (solo amministratori) ----------------------------------------------------------------------------------------
def _present(c: GlpiSettings) -> dict:
    return {
        "enabled": c.enabled,
        "base_url": c.base_url,
        "client_id_set": bool(c.client_id_enc),
        "client_secret_set": bool(c.client_secret_enc),
        "username_set": bool(c.username_enc),
        "password_set": bool(c.password_enc),
        "scope": c.scope,
        "verify_certificate": c.verify_certificate,
        "filter": c.filter,
        "interval_minutes": c.interval_minutes,
        "lookback_days": c.lookback_days,
        "mapping": c.mapping or {},
        "default_mapping": glpi.DEFAULT_MAPPING,
        "last_sync_at": c.last_sync_at,
        "last_ok": c.last_ok,
        "failing_since": c.failing_since,
    }


class GlpiSettingsView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        return Response(_present(GlpiSettings.load()))

    def put(self, request):
        c, d = GlpiSettings.load(), request.data
        if "base_url" in d:
            url = str(d["base_url"] or "").strip().rstrip("/")
            if url and not url.startswith(("https://", "http://")):
                raise ApiError("invalid_field", 400, field="base_url")
            c.base_url = url
        for f in ("scope", "filter"):
            if f in d:
                setattr(c, f, str(d[f] or "").strip()[:500])
        for f, lo, hi in (("interval_minutes", 1, 1440), ("lookback_days", 1, 3650)):
            if f in d:
                v = d[f]
                if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                    raise ApiError("invalid_field", 400, field=f)
                setattr(c, f, v)
        for f in ("enabled", "verify_certificate"):
            if f in d:
                setattr(c, f, bool(d[f]))
        if d.get("client_id"):
            c.client_id_enc = crypto.encrypt(str(d["client_id"]).strip())
        if d.get("client_secret"):  # vuoto = invariato
            c.client_secret_enc = crypto.encrypt(str(d["client_secret"]))
        if d.get("username"):
            c.username_enc = crypto.encrypt(str(d["username"]).strip())
        if d.get("password"):  # vuoto = invariato
            c.password_enc = crypto.encrypt(str(d["password"]))
        if d.get("clear_credentials"):
            c.client_id_enc = c.client_secret_enc = c.username_enc = c.password_enc = ""
            c.enabled = False
        if "mapping" in d:
            m = d["mapping"] or {}
            if not isinstance(m, dict) or any(k not in glpi.DEFAULT_MAPPING for k in m):
                raise ApiError("invalid_field", 400, field="mapping")
            clean = {}
            for k, v in m.items():
                if k in ("page_size", "max_pages"):
                    if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 500:
                        raise ApiError("invalid_field", 400, field=f"mapping.{k}")
                elif not isinstance(v, str) or len(v) > 200:
                    raise ApiError("invalid_field", 400, field=f"mapping.{k}")
                if v not in ("", None):
                    clean[k] = v
            c.mapping = clean
        if c.enabled:
            glpi.require_ready(c)
        c.save()
        return Response(_present(c))


class GlpiTestView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request):
        cfg = GlpiSettings.load()
        try:
            return Response(sync.test_connection(cfg))
        except glpi.GlpiError as exc:
            raise ApiError(
                "glpi_test_failed", 502, detail=f"{exc.code}: {exc.detail}"[:300]
            ) from exc


class GlpiSyncView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request):
        glpi.require_ready(GlpiSettings.load())
        enqueue("incidents.glpi_sync", {"manual": True})
        return Response({"queued": True}, status=202)


class GlpiLogView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        logs = [
            {
                "id": lg.pk,
                "started_at": lg.started_at,
                "finished_at": lg.finished_at,
                "created": lg.created,
                "updated": lg.updated,
                "errors": lg.errors,
                "ok": lg.ok,
                "message": lg.message,
                "manual": lg.manual,
            }
            for lg in GlpiSyncLog.objects.all()[:50]
        ]
        return Response({"logs": logs})


class ImpactSuggestionsView(APIView):
    """Attività e servizi proposti dai sistemi coinvolti nell'incidente (dipendenze a cascata)."""

    def get(self, request, pk):
        inc = _get("incident", pk, request.user)
        return Response({"results": rto.suggestions(inc)})


class RtoProposalView(APIView):
    """Conferma o scarta la proposta «incidente significativo» per il superamento dell'RTO."""

    def post(self, request, pk):
        inc = _get("incident", pk, request.user, "edit")
        if not request.user.can("incident", "edit"):
            raise ApiError("permission_denied", 403)
        action = request.data.get("action")
        if action == "apply":
            rto.apply_proposal(inc, request.user)
        elif action == "dismiss":
            rto.dismiss_proposal(inc)
        else:
            raise ApiError("invalid_request", 400)
        inc.refresh_from_db()
        return Response({"significant_nis": inc.significant_nis, "rto_proposal": inc.rto_proposal})
