from __future__ import annotations

import io

from django.http import HttpResponse
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import ApiError
from apps.entities import scoping
from apps.entities.registry import get_spec

from . import analysis, campaigns, continuity, derived, exports, records, services
from . import calculations as calc
from .models import BiaRecord, ContinuityTest


def _need(user, resource: str, action: str = "view"):
    if not user.can(resource, action):
        raise ApiError("permission_denied", 403)


def _visible(key: str, pk, user, action="view"):
    spec = get_spec(key)
    obj = scoping.restrict(spec.model.objects.filter(pk=pk), spec, user, action).first()
    if obj is None:
        raise ApiError("not_found", 404)
    return obj


class SystemBiaView(APIView):
    """«Come è calcolata» la criticità del sistema, più rilevanza, mitigazione e qualificazioni."""

    def get(self, request, pk):
        _need(request.user, "system")
        return Response(services.system_bia(_visible("system", pk, request.user)))


class HierarchyReportView(APIView):
    def get(self, request):
        _need(request.user, "process")
        return Response({"results": services.hierarchy_report()})


class CampaignOverviewView(APIView):
    def get(self, request, pk):
        _need(request.user, "bia_campaign")
        c = _visible("bia_campaign", pk, request.user)
        return Response(
            {
                "id": str(c.pk),
                "code": c.code,
                "status": c.status,
                "due_date": c.due_date,
                "start_date": c.start_date,
                "closed_at": c.closed_at,
                "coordinator": c.coordinator.full_name or c.coordinator.email
                if c.coordinator_id
                else None,
                "can_coordinate": request.user.can("bia_campaign", "approve"),
                **campaigns.progress(c, request.user),
            }
        )


class CampaignActivitiesView(APIView):
    """Aggiunge un'attività o servizio dalla pagina della campagna (crea l'attività in Inventario e, se la campagna è in corso, la scheda)."""

    def post(self, request, pk):
        _need(request.user, "bia_campaign", "edit")
        _need(request.user, "process", "create")
        c = _visible("bia_campaign", pk, request.user, "edit")
        name = str(request.data.get("name") or "").strip()
        if not name:
            raise ApiError("invalid_field", 400, field="name", reason="required")
        a = campaigns.add_activity(
            c,
            request.user,
            name=name,
            parent=request.data.get("parent") or None,
            kind=request.data.get("kind") or None,
            owner_unit=request.data.get("owner_unit") or None,
        )
        rec = BiaRecord.objects.filter(campaign=c, activity=a).first()
        return Response({"id": str(a.pk), "record": str(rec.pk) if rec else None}, status=201)


class CampaignSystemsView(APIView):
    def get(self, request, pk):
        _need(request.user, "bia_campaign")
        c = _visible("bia_campaign", pk, request.user)
        return Response(analysis.campaign_systems(c))


class CampaignCoherenceView(APIView):
    def get(self, request, pk):
        _need(request.user, "bia_campaign")
        c = _visible("bia_campaign", pk, request.user)
        return Response({"results": analysis.coherence(c)})


class CoherenceView(APIView):
    """Report «Coerenza BIA» generale (stato attuale)."""

    def get(self, request):
        _need(request.user, "bia_campaign")
        return Response(
            {"results": analysis.coherence(None), "hierarchy": services.hierarchy_report()}
        )


class CampaignExportView(APIView):
    def get(self, request, pk):
        _need(request.user, "bia_campaign", "export")
        c = _visible("bia_campaign", pk, request.user)
        wb = exports.campaign_workbook(c, request.query_params.get("unit") or None, request.user)
        return _xlsx(wb, f"{c.code}.xlsx")


class MacroAreasExportView(APIView):
    def get(self, request):
        _need(request.user, "process", "export")
        return _xlsx(exports.macro_areas_workbook(), "attivita-servizi-macro-aree.xlsx")


def _xlsx(wb, name):
    buf = io.BytesIO()
    wb.save(buf)
    r = HttpResponse(
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    r["Content-Disposition"] = f'attachment; filename="{name}"'
    return r


class RecordPreviewView(APIView):
    """Anteprima di una scheda con i valori in modifica (nulla viene salvato): RTO di riferimento, proposta e tabella adattata, errori di convalida."""

    def post(self, request, pk):
        _need(request.user, "bia_record")
        rec = _visible("bia_record", pk, request.user)
        d = request.data
        bands, scale = derived.bands(), derived.scale_order()
        sl = bool(d.get("sl_homogeneous", rec.sl_homogeneous))
        windows = (
            records.clean_windows(d.get("critical_windows", rec.critical_windows)) if not sl else []
        )
        single = d.get("rto_single", rec.rto_single) if sl else None
        rto = calc.reference_rto(sl, single, windows)
        proposal = calc.impact_proposal(rto, bands, scale)
        current = d.get("impact_table", rec.impact_table)
        if "impact_table" not in d:
            current, adapted_warnings = calc.adapt_impact_table(
                rec.impact_table, rec.rto_reference, rto, bands, scale
            )
        else:
            adapted_warnings = []
        errors = (
            calc.impact_errors(current, rto, bands, scale) if rto else [{"code": "rto_required"}]
        )
        return Response(
            {
                "rto_reference": rto,
                "proposal": proposal,
                "table": current or proposal,
                "warnings": adapted_warnings,
                "errors": errors,
                "bands": [b["code"] for b in sorted(bands, key=lambda x: x["from"])],
            }
        )


class RecordSystemsSuggestionView(APIView):
    """Sistemi collegati all'attività e, come suggerimento, a quelle dei livelli superiori."""

    def get(self, request, pk):
        _need(request.user, "bia_record")
        rec = _visible("bia_record", pk, request.user)
        sspec = get_spec("system")
        ids = campaigns.suggested_systems(rec.activity)
        return Response(
            {
                "results": [
                    {"id": str(s.pk), "code": sspec.code(s.incremental_id), "name": s.name}
                    for s in sspec.model.objects.filter(pk__in=ids)
                ]
            }
        )


class DependenciesView(APIView):
    """Attività e servizi impattati da un sistema, un fornitore o una sede (§12.8)."""

    KINDS = {"system": "system", "supplier": "organization", "site": "site"}

    def get(self, request, kind, pk):
        if kind not in self.KINDS:
            raise ApiError("not_found", 404)
        _need(request.user, self.KINDS[kind])
        _need(request.user, "process")
        _visible(self.KINDS[kind], pk, request.user)
        return Response(analysis.dependencies(kind, pk))


# --- piani, test, programma, copertura (§12.9–12.10) ------------------------------------------------------------------------------
class PlanOverviewView(APIView):
    def get(self, request, pk):
        _need(request.user, "continuity_plan")
        plan = _visible("continuity_plan", pk, request.user)
        dspec, tspec = get_spec("document"), get_spec("continuity_test")
        doc = plan.document
        tests = [
            {
                "id": str(t.pk),
                "code": t.code,
                "status": t.status,
                "outcome": t.overall_outcome or None,
                "planned_date": t.planned_date,
                "executed_date": t.executed_date,
            }
            for t in ContinuityTest.objects.filter(
                pk__in=continuity.linked("test-plan", to_id=plan.pk)
            ).order_by("-planned_date")
        ]
        return Response(
            {
                "status": plan.status,
                "document": {
                    "id": str(doc.pk),
                    "name": doc.name,
                    "code": doc.code,
                    "status": doc.status,
                    "current": bool(doc.current_version_id),
                    "path": dspec.path,
                }
                if doc
                else None,
                "frequency": continuity.frequency(plan),
                "frequency_from_type": plan.test_frequency_months is None,
                "last_test_date": plan.last_test_date,
                "next_test_date": plan.next_test_date,
                "objectives": continuity.plan_objectives(plan),
                "tests": tests,
                "test_path": tspec.path,
            }
        )


def _test_items(t):
    sspec, pspec = get_spec("system"), get_spec("process")
    out = []
    for i in t.items.select_related("system", "activity").order_by("incremental_id"):
        tgt = i.system or i.activity
        code = (sspec if i.system_id else pspec).code(tgt.incremental_id)
        out.append(
            {
                "id": str(i.pk),
                "kind": "system" if i.system_id else "activity",
                "target": str(tgt.pk),
                "code": code,
                "name": tgt.name,
                "expected_rto": i.expected_rto,
                "expected_rpo": i.expected_rpo,
                "measured_recovery": i.measured_recovery,
                "measured_data_loss": i.measured_data_loss,
                "outcome": i.outcome or None,
                "notes": i.notes,
                "proposal_applied": i.proposal_applied,
                "version": i.version,
            }
        )
    return out


class TestOverviewView(APIView):
    def get(self, request, pk):
        _need(request.user, "continuity_test")
        t = _visible("continuity_test", pk, request.user)
        aspec = get_spec("action")
        actions = []
        if request.user.can("action", "view"):
            actions = [
                {
                    "id": str(a.pk),
                    "code": aspec.code(a.incremental_id),
                    "name": a.name,
                    "status": a.status,
                    "due_date": a.due_date,
                }
                for a in continuity.test_actions(t).order_by("incremental_id")
            ]
        return Response(
            {
                "status": t.status,
                "items": _test_items(t),
                "actions": actions,
                "proposals": continuity.proposals(t),
                "missing": continuity.test_errors_for_execution(t),
                "findings_handled": continuity.findings_handled(t),
                "can_apply": request.user.can("system", "edit"),
            }
        )


class TestActionsView(APIView):
    """Rilievo del test → azione di rimedio (tipo ``rimedio_test``)."""

    def post(self, request, pk):
        _need(request.user, "action", "create")
        _need(request.user, "continuity_test", "edit")
        t = _visible("continuity_test", pk, request.user, "edit")
        if t.status in ("closed", "cancelled"):
            raise ApiError("entity_locked", 409)
        title = str(request.data.get("title") or "").strip()
        if not title:
            raise ApiError("invalid_field", 400, field="title", reason="required")
        from apps.tasks.actions import create_from_origin

        a = create_from_origin(
            request.user,
            origin_type="continuity_test",
            origin_id=t.pk,
            title=title[:300],
            action_type="rimedio_test",
            description=str(request.data.get("description") or ""),
            assignee=request.data.get("assignee") or None,
            due_date=request.data.get("due_date") or None,
        )
        return Response({"id": str(a.pk)}, status=201)


class TestApplyProposalsView(APIView):
    """Applica (su conferma) i valori misurati a ripristino e RPO garantiti dei sistemi."""

    def post(self, request, pk):
        _need(request.user, "continuity_test", "edit")
        _need(request.user, "system", "edit")
        t = _visible("continuity_test", pk, request.user, "edit")
        items = request.data.get("items")
        if not isinstance(items, list):
            raise ApiError("invalid_field", 400, field="items")
        return Response({"applied": continuity.apply_proposals(t, request.user, items)})


class ProgramOverviewView(APIView):
    def get(self, request, pk):
        _need(request.user, "continuity_test_program")
        p = _visible("continuity_test_program", pk, request.user)
        tspec = get_spec("continuity_test")
        tests = [
            {
                "id": str(t.pk),
                "code": t.code,
                "name": t.name,
                "type": t.test_type,
                "status": t.status,
                "outcome": t.overall_outcome or None,
                "planned_date": t.planned_date,
                "executed_date": t.executed_date,
                "plans": [str(x) for x in continuity.linked("test-plan", from_id=t.pk)],
            }
            for t in p.tests.order_by("planned_date", "incremental_id")
        ]
        return Response(
            {
                "year": p.year,
                "tests": tests,
                "proposals": continuity.program_proposals(p),
                "test_path": tspec.path,
            }
        )


class ProgramPlanTestView(APIView):
    def post(self, request, pk):
        _need(request.user, "continuity_test", "create")
        p = _visible("continuity_test_program", pk, request.user, "edit")
        plan = _visible("continuity_plan", request.data.get("plan"), request.user)
        test_type = request.data.get("test_type")
        if not test_type:
            raise ApiError("invalid_field", 400, field="test_type", reason="required")
        t = continuity.plan_test(
            p,
            plan,
            request.user,
            test_type=test_type,
            planned_date=request.data.get("planned_date") or None,
        )
        return Response({"id": str(t.pk)}, status=201)


class CoverageView(APIView):
    """Matrice attività × piani: evidenza delle attività critiche scoperte."""

    def get(self, request):
        _need(request.user, "continuity_plan")
        return Response(continuity.coverage())
