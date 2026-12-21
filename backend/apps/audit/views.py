from __future__ import annotations

import io
from collections import Counter

from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.styles import Font
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import ApiError
from apps.entities import scoping
from apps.entities.registry import get_spec

from . import services
from .models import Audit, AuditChecklistItem, Finding, InspectionRequest


def _get(key, pk, user, action="view"):
    spec = get_spec(key)
    obj = scoping.restrict(spec.model.objects.filter(pk=pk), spec, user, action).first()
    if obj is None:
        raise ApiError("not_found", 404)
    return obj


def _need(user, resource, action):
    if not user.can(resource, action):
        raise ApiError("permission_denied", 403)


class OverviewView(APIView):
    """Riepilogo dell'audit: checklist per esito, rilievi per tipo e stato, richieste dell'ispettore."""

    def get(self, request, pk):
        a = _get("audit", pk, request.user)
        fspec = get_spec("finding")
        findings = scoping.restrict(Finding.objects.filter(audit=a), fspec, request.user, "view")
        by_type = Counter(findings.values_list("finding_type", flat=True))
        by_state = Counter(findings.values_list("status", flat=True))
        reqs = InspectionRequest.objects.filter(audit=a)
        return Response(
            {
                "checklist": services.checklist_summary(a),
                "checklist_total": AuditChecklistItem.objects.filter(audit=a).count(),
                "findings": {
                    "total": findings.count(),
                    "by_type": dict(by_type),
                    "by_state": dict(by_state),
                },
                "requests": {"total": reqs.count(), "open": reqs.filter(status="open").count()},
                "scope": {
                    k: len(services.linked(f"audit-{k}", a.pk))
                    for k in (
                        "framework",
                        "requirement",
                        "process",
                        "system",
                        "contract",
                        "organization",
                    )
                },
            }
        )


class GenerateChecklistView(APIView):
    def post(self, request, pk):
        a = _get("audit", pk, request.user, "edit")
        _need(request.user, "audit_checklist_item", "create")
        d = request.data
        return Response(
            services.generate_checklist(
                a,
                source=str(d.get("source") or "requirements"),
                framework=d.get("framework") or None,
                function=str(d.get("function") or ""),
                category=str(d.get("category") or ""),
                template=str(d.get("template") or ""),
            ),
            status=201,
        )


class FindingActionsView(APIView):
    def post(self, request, pk):
        f = _get("finding", pk, request.user)
        _need(request.user, "action", "create")
        _need(request.user, "finding", "edit")
        if f.status == "closed":
            raise ApiError("entity_locked", 409)
        title = str(request.data.get("title") or "").strip()
        if not title:
            raise ApiError("invalid_field", 400, field="title", reason="required")
        a = services.create_action(
            request.user,
            f,
            title[:300],
            description=str(request.data.get("description") or ""),
            assignee=request.data.get("assignee") or None,
            due_date=request.data.get("due_date") or None,
        )
        return Response({"id": str(a.pk)}, status=201)


class FindingOverviewView(APIView):
    """Rilievo: azioni di rimedio con avanzamento, requisiti con proposta di stato."""

    def get(self, request, pk):
        f = _get("finding", pk, request.user)
        aspec = get_spec("action")
        acts = []
        if request.user.can("action", "view"):
            qs = scoping.restrict(services.finding_actions(f), aspec, request.user, "view")
            acts = [
                {
                    "id": str(a.pk),
                    "code": aspec.code(a.incremental_id),
                    "name": a.name,
                    "status": a.status,
                    "due_date": a.due_date,
                    "assignee": str(a.assignee_id) if a.assignee_id else None,
                }
                for a in qs
            ]
        active = services.active_actions(f)
        return Response(
            {
                "actions": acts,
                "progress": {
                    "total": len(active),
                    "verified": sum(1 for a in active if a.status == "verified"),
                },
                "suggested_state": services.SUGGESTED_STATE.get(f.finding_type),
                "needs_remediation": f.finding_type in services.NEEDS_REMEDIATION,
            }
        )


class ExportView(APIView):
    """Rapporto dell'audit in Excel: testata, ambito, checklist con esiti ed evidenze, rilievi con azioni, richieste."""

    def get(self, request, pk):
        a = _get("audit", pk, request.user)
        _need(request.user, "audit", "export")
        spec = get_spec("audit")
        wb = Workbook()

        def sheet(ws, headers, rows):
            ws.append(headers)
            for c in ws[1]:
                c.font = Font(bold=True)
            for r in rows:
                ws.append(["" if v is None else v for v in r])
            for i in range(1, len(headers) + 1):
                ws.column_dimensions[ws.cell(1, i).column_letter].width = 24
            ws.freeze_panes = "A2"

        ws = wb.active
        ws.title = "Audit"
        sheet(
            ws,
            ["Campo", "Valore"],
            [
                ["Codice", a.code],
                ["Titolo", a.name],
                ["Tipo", a.audit_type],
                ["Stato", a.status],
                ["Inizio previsto", a.planned_start],
                ["Fine prevista", a.planned_end],
                ["Inizio", a.start_date],
                ["Fine", a.end_date],
                [
                    "Auditor interni",
                    ", ".join(u.full_name or u.email for u in a.responsible_users.all()),
                ],
                ["Auditor esterni", ", ".join(a.external_auditors or [])],
                ["Nessun rilievo", "sì" if a.no_findings else "no"],
                ["Motivazione", a.no_findings_reason],
                ["Descrizione", a.description],
            ],
        )
        sheet(
            wb.create_sheet("Checklist"),
            ["N.", "Origine", "Voce", "Esito", "Note", "Evidenze"],
            [
                [i.position, i.source, i.question, i.result, i.notes, len(i.evidence or [])]
                for i in AuditChecklistItem.objects.filter(audit=a).order_by(
                    "position", "incremental_id"
                )
            ],
        )
        fspec, aspec = get_spec("finding"), get_spec("action")
        rows = []
        for f in Finding.objects.filter(audit=a).order_by("incremental_id"):
            acts = list(services.finding_actions(f))
            rows.append(
                [
                    fspec.code(f.incremental_id),
                    f.finding_type,
                    f.name,
                    f.description,
                    f.status,
                    f.due_date,
                    ", ".join(aspec.code(x.incremental_id) + " " + x.status for x in acts),
                    f.closure_note,
                ]
            )
        sheet(
            wb.create_sheet("Rilievi"),
            [
                "Codice",
                "Tipo",
                "Titolo",
                "Descrizione",
                "Stato",
                "Scadenza",
                "Azioni",
                "Nota di chiusura",
            ],
            rows,
        )
        if a.audit_type == "external":
            sheet(
                wb.create_sheet("Richieste"),
                ["Richiesta", "Data", "Scadenza", "Stato", "Consegnata il", "Documenti", "Note"],
                [
                    [
                        r.name,
                        r.requested_at,
                        r.due_date,
                        r.status,
                        r.delivered_at,
                        len(r.delivered or []),
                        r.notes,
                    ]
                    for r in InspectionRequest.objects.filter(audit=a).order_by("incremental_id")
                ],
            )
        buf = io.BytesIO()
        wb.save(buf)
        resp = HttpResponse(
            buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="{a.code}.xlsx"'
        resp["X-Content-Type-Options"] = "nosniff"
        _ = spec
        return resp


_ = Audit
