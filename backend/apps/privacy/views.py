from __future__ import annotations

import io

from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Font
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import ApiError
from apps.entities import scoping
from apps.entities import services as entity_services
from apps.entities.registry import get_spec

from . import services
from .models import DataBreach


def _get(key, pk, user, action="view"):
    spec = get_spec(key)
    obj = scoping.restrict(spec.model.objects.filter(pk=pk), spec, user, action).first()
    if obj is None:
        raise ApiError("not_found", 404)
    return obj


def _need(user, resource, action):
    if not user.can(resource, action):
        raise ApiError("permission_denied", 403)


class ChecksView(APIView):
    """Controlli di coerenza del trattamento: avvisi, non blocchi."""

    def get(self, request, pk):
        p = _get("processing_activity", pk, request.user)
        dpias = [{"id": str(d.pk), "status": d.status} for d in p.dpias.all()]
        return Response({"checks": services.checks(p), "dpias": dpias})


class DpiaOverviewView(APIView):
    def get(self, request, pk):
        d = _get("dpia", pk, request.user)
        lv = services.levels()
        aspec = get_spec("action")
        acts = []
        if request.user.can("action", "view"):
            qs = scoping.restrict(
                aspec.model.objects.filter(origin_type="dpia", origin_id=str(d.pk)),
                aspec,
                request.user,
                "view",
            )
            acts = [
                {
                    "id": str(a.pk),
                    "code": aspec.code(a.incremental_id),
                    "name": a.name,
                    "status": a.status,
                }
                for a in qs
            ]
        resp = d.response
        return Response(
            {
                "levels": [
                    {"code": c, "value": v} for c, v in sorted(lv.items(), key=lambda kv: kv[1])
                ],
                "risks": [
                    {
                        "id": str(r.pk),
                        "name": r.name,
                        "score": r.score,
                        "band": r.band,
                        "residual_score": r.residual_score,
                        "residual_band": r.residual_band,
                    }
                    for r in d.risks.order_by("incremental_id")
                ],
                "questionnaire": {
                    "id": str(resp.pk),
                    "status": resp.status,
                    "score": resp.score,
                    "max_score": resp.max_score,
                    "outcome": resp.outcome,
                }
                if resp
                else None,
                "actions": acts,
            }
        )


class DpiaQuestionnaireView(APIView):
    def post(self, request, pk):
        d = _get("dpia", pk, request.user, "edit")
        _need(request.user, "questionnaire_response", "create")
        if d.status == "concluded":
            raise ApiError("entity_locked", 409)
        resp = services.start_questionnaire(
            d, str(request.data.get("template") or ""), request.user
        )
        return Response({"response": str(resp.pk)}, status=201)


class DpiaActionsView(APIView):
    def post(self, request, pk):
        d = _get("dpia", pk, request.user, "edit")
        _need(request.user, "action", "create")
        if d.status == "concluded":
            raise ApiError("entity_locked", 409)
        title = str(request.data.get("title") or "").strip()
        if not title:
            raise ApiError("invalid_field", 400, field="title", reason="required")
        a = services.create_dpia_action(
            request.user,
            d,
            title[:300],
            description=str(request.data.get("description") or ""),
            assignee=request.data.get("assignee") or None,
            due_date=request.data.get("due_date") or None,
        )
        return Response({"id": str(a.pk)}, status=201)


class BreachOverviewView(APIView):
    """Violazione: countdown GDPR dell'incidente collegato (nessun conteggio duplicato) e trattamenti candidati."""

    def get(self, request, pk):
        b = _get("data_breach", pk, request.user)
        step = services.gdpr_step(b)
        row = None
        if step is not None:
            from apps.incidents import services as isv
            from apps.incidents.views import _notification_row

            row = _notification_row(step, {i.code: i for i in isv.steps()}, timezone.now())
        inc = b.incident
        return Response(
            {
                "incident": {"id": str(inc.pk), "name": inc.name}
                if inc and request.user.can("incident", "view")
                else None,
                "gdpr_step": row,
            }
        )


class BreachRegisterExportView(APIView):
    """Registro delle violazioni (art. 33.5), anche quelle non notificate: Excel, opzionalmente per anno."""

    def get(self, request):
        _need(request.user, "data_breach", "export")
        spec = get_spec("data_breach")
        qs = scoping.restrict(DataBreach.objects.all(), spec, request.user, "view").order_by(
            "awareness_at", "incremental_id"
        )
        year = request.query_params.get("year")
        if year:
            try:
                qs = qs.filter(awareness_at__year=int(year))
            except ValueError as exc:
                raise ApiError("invalid_filter", 400, field="year") from exc
        wb = Workbook()
        ws = wb.active
        ws.title = "Violazioni"
        headers = [
            "Codice",
            "Titolo",
            "Conoscenza",
            "Stato",
            "Interessati",
            "Registrazioni",
            "Conseguenze",
            "Rischio",
            "Decisione Garante",
            "Motivazione",
            "Notificata il",
            "Protocollo",
            "Decisione interessati",
            "Motivazione interessati",
        ]
        ws.append(headers)
        for c in ws[1]:
            c.font = Font(bold=True)
        for b in qs:
            ws.append(
                [
                    "" if v is None else v
                    for v in [
                        spec.code(b.incremental_id),
                        b.name,
                        b.awareness_at.replace(tzinfo=None) if b.awareness_at else None,
                        b.status,
                        b.subjects_count,
                        b.records_count,
                        b.consequences,
                        b.risk_level,
                        b.authority_decision,
                        b.authority_rationale,
                        b.notified_at.replace(tzinfo=None) if b.notified_at else None,
                        b.authority_protocol,
                        b.subjects_decision,
                        b.subjects_rationale,
                    ]
                ]
            )
        for i in range(1, len(headers) + 1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = 22
        ws.freeze_panes = "A2"
        buf = io.BytesIO()
        wb.save(buf)
        resp = HttpResponse(
            buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = (
            f'attachment; filename="registro-violazioni{"-" + year if year else ""}.xlsx"'
        )
        resp["X-Content-Type-Options"] = "nosniff"
        return resp


class RequestExtendView(APIView):
    """Proroga motivata (una sola, fino a 2 mesi oltre il termine di 1 mese)."""

    def post(self, request, pk):
        r = _get("data_subject_request", pk, request.user, "edit")
        _need(request.user, "data_subject_request", "transition")
        r = services.extend_request(r, str(request.data.get("reason") or ""))
        return Response({"due_date": r.due_date})


_ = entity_services
