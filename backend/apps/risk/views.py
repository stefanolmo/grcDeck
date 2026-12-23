from __future__ import annotations

import io
from collections import Counter

from django.http import HttpResponse
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import ApiError
from apps.entities import scoping, services
from apps.entities.registry import get_spec

from . import exports
from . import services as risk
from .models import (
    CampaignGroup,
    CampaignSystem,
    RiskAssessment,
    RiskCampaign,
    TreatmentItem,
    TreatmentPlan,
)


def _need(user, resource: str, action: str):
    if not user.can(resource, action):
        raise ApiError("permission_denied", 403)


def _get(key: str, pk, user, action="view"):
    spec = get_spec(key)
    obj = scoping.restrict(spec.model.objects.filter(pk=pk), spec, user, action).first()
    if obj is None:
        raise ApiError("not_found", 404)
    return obj


class CampaignActionView(APIView):
    """Base: azioni su una campagna (permesso di modifica sulla campagna)."""

    action_perm = "edit"

    def campaign(self, request, pk) -> RiskCampaign:
        _need(request.user, "risk_campaign", self.action_perm)
        return _get("risk_campaign", pk, request.user, self.action_perm)

    @staticmethod
    def need_running(c: RiskCampaign):
        if c.status not in ("in_progress", "plan_submitted"):
            raise ApiError("campaign_not_running", 409)


class SyncView(CampaignActionView):
    def post(self, request, pk):
        c = self.campaign(request, pk)
        self.need_running(c)
        g = risk.sync_groups(c, request.user)
        return Response({**g, "assessments_updated": risk.recompute_assessments(c, request.user)})


class RefreshSystemsView(CampaignActionView):
    """«Riacquisisci» dall'Inventario: tutti i sistemi della campagna o uno solo (``system`` = id di CampaignSystem)."""

    def post(self, request, pk):
        c = self.campaign(request, pk)
        self.need_running(c)
        qs = CampaignSystem.objects.filter(campaign=c).select_related("system")
        if sid := request.data.get("system"):
            qs = qs.filter(pk=sid)
        n = 0
        with risk.batch():
            for cs in qs:
                if cs.system_id:
                    risk.reacquire_system(
                        cs, request.user, factors=bool(request.data.get("factors"))
                    )
                    n += 1
        risk.sync_groups(c, request.user)
        risk.recompute_assessments(c, request.user)
        return Response({"refreshed": n})


class PushFactorsView(APIView):
    def post(self, request, pk):
        _need(request.user, "campaign_system", "view")
        _need(request.user, "system", "edit")
        cs = _get("campaign_system", pk, request.user)
        risk.push_factors_to_system(cs, request.user)
        return Response({"ok": True})


class GenerateAssessmentsView(CampaignActionView):
    def post(self, request, pk):
        c = self.campaign(request, pk)
        self.need_running(c)
        risk.sync_groups(c, request.user)
        return Response(risk.generate_assessments(c, request.user))


class CopyCampaignView(APIView):
    """Nuova campagna da una precedente: parte dai dati correnti dell'Inventario e riporta gruppi, applicabilità e valutazioni
    della precedente come valori di partenza «da rivedere»."""

    def post(self, request, pk):
        _need(request.user, "risk_campaign", "create")
        src = _get("risk_campaign", pk, request.user)
        year = request.data.get("year")
        name = str(request.data.get("name") or "").strip()
        if not name or not isinstance(year, int):
            raise ApiError("invalid_request", 400)
        new = copy_campaign(src, request.user, name, year)
        return Response({"id": str(new.pk), "code": new.campaign_code}, status=201)


def copy_campaign(src: RiskCampaign, user, name: str, year: int) -> RiskCampaign:
    from django.db import transaction

    cspec = get_spec("risk_campaign")
    with transaction.atomic():
        new = services.create(
            cspec,
            user,
            name=name,
            fields={"year": year, "owner": str(src.owner_id) if src.owner_id else None},
            responsible_users=[u.pk for u in src.responsible_users.all()],
        )
        services.transition(cspec, new, user, "in_progress", note=f"Copia da {src.campaign_code}")
        new.refresh_from_db()
        prev_sys = {
            cs.system_id: cs for cs in CampaignSystem.objects.filter(campaign=src) if cs.system_id
        }
        sspec = get_spec("campaign_system")
        with risk.batch():
            for cs in CampaignSystem.objects.filter(campaign=new):
                p = prev_sys.get(cs.system_id)
                if p is None:
                    continue
                services.update(
                    sspec,
                    cs,
                    user,
                    fields={
                        "group": p.group or None,
                        "included": p.included,
                        "exceptions_notes": p.exceptions_notes,
                        "notes": p.notes,
                        "to_review": True,
                    },
                )
        risk.sync_groups(new, user)
        risk.generate_assessments(new, user)
        old_groups = {g.pk: g.group for g in CampaignGroup.objects.filter(campaign=src)}
        aspec = get_spec("risk_assessment")
        prev = {
            (a.scenario_id, old_groups.get(a.group_id)): a
            for a in RiskAssessment.objects.filter(campaign=src)
        }
        with risk.batch():
            for a in RiskAssessment.objects.filter(campaign=new):
                p = prev.get((a.scenario_id, a.group.group if a.group_id else None))
                if p is None:
                    continue
                f = {
                    "applicability": p.applicability,
                    "exclusion_note": p.exclusion_note,
                    "inherent_probability": p.inherent_probability or None,
                    "current_probability": p.current_probability or None,
                    "rationale": p.rationale,
                    "to_review": True,
                }
                for d in "rid":
                    f[f"inherent_impact_{d}"] = getattr(p, f"inherent_impact_{d}") or None
                    f[f"current_impact_{d}"] = getattr(p, f"current_impact_{d}") or None
                services.update(aspec, a, user, fields=f)
    return new


class PhasesView(CampaignActionView):
    """Riepilogo per il percorso a 7 passi."""

    action_perm = "view"

    def get(self, request, pk):
        c = self.campaign(request, pk)
        systems = list(CampaignSystem.objects.filter(campaign=c))
        groups = list(CampaignGroup.objects.filter(campaign=c))
        active = risk.active_assessments(c)
        applicable = [a for a in active if a.applicability == "applicable"]
        plan = TreatmentPlan.objects.filter(campaign=c).order_by("-revision").first()
        return Response(
            {
                "status": c.status,
                "systems": {
                    "total": len(systems),
                    "included": sum(s.included for s in systems),
                    "to_review": sum(s.included and s.to_review for s in systems),
                },
                "groups": {"total": len(groups)},
                "assessments": {
                    "total": len(active),
                    "applicable": len(applicable),
                    "excluded": len(active) - len(applicable),
                    "evaluated": sum(a.status != "to_evaluate" for a in applicable),
                    "above_threshold": sum(a.above_threshold for a in applicable),
                },
                "plan": {"id": str(plan.pk), "revision": plan.revision, "status": plan.status}
                if plan
                else None,
            }
        )


class MatrixView(CampaignActionView):
    """Fase 5: matrice gruppi × rischi con lo stato di applicabilità."""

    action_perm = "view"

    def get(self, request, pk):
        c = self.campaign(request, pk)
        groups = list(CampaignGroup.objects.filter(campaign=c).order_by("group"))
        rows = []
        by = {}
        for a in RiskAssessment.objects.filter(campaign=c).select_related("scenario", "group"):
            by[(a.scenario_id, a.group.group if a.group_id else None)] = a
            if a.scenario_id not in {r["scenario"] for r in rows}:
                rows.append(
                    {
                        "scenario": a.scenario_id,
                        "code": a.scenario.code,
                        "name": a.scenario.name,
                        "scope": a.scenario.scope,
                    }
                )
        rows.sort(key=lambda r: r["code"])
        out = []
        for r in rows:
            cells = {}
            for g in groups:
                a = by.get((r["scenario"], g.group))
                if a:
                    cells[g.group] = {
                        "id": str(a.pk),
                        "applicability": a.applicability,
                        "proposed": a.applicability_proposed,
                        "status": a.status,
                    }
            t = by.get((r["scenario"], None))
            if t:
                cells["GME"] = {
                    "id": str(t.pk),
                    "applicability": t.applicability,
                    "proposed": t.applicability_proposed,
                    "status": t.status,
                }
            out.append({**r, "scenario": str(r["scenario"]), "cells": cells})
        return Response(
            {"groups": [{"code": g.group, "name": g.name} for g in groups], "rows": out}
        )


class RegistryView(CampaignActionView):
    """Registro dei rischi: celle della heatmap (inerente, residuo attuale, atteso) e conteggi per gruppo e fascia."""

    action_perm = "view"

    def get(self, request, pk):
        c = self.campaign(request, pk)
        snap = risk.snap_of(c)
        applicable = [
            a
            for a in risk.active_assessments(c)
            if a.applicability == "applicable" and a.status != "to_evaluate"
        ]
        plan = (
            TreatmentPlan.objects.filter(campaign=c)
            .exclude(status="superseded")
            .order_by("-revision")
            .first()
        )
        expected = list(TreatmentItem.objects.filter(plan=plan)) if plan else []

        def cells(pairs):
            return [
                {"probability": p, "impact": i, "count": n}
                for (p, i), n in Counter(pairs).items()
                if p and i
            ]

        by_group: dict = {}
        for a in applicable:
            g = by_group.setdefault(a.group.group if a.group_id else "GME", Counter())
            g[a.current_band] += 1
        return Response(
            {
                "scales": {
                    "probability": snap["probability_scale"],
                    "impact": snap["impact_scale"],
                    "bands": snap["risk_bands"],
                    "threshold": snap["threshold"],
                },
                "inherent": cells((a.inherent_probability, a.inherent_impact) for a in applicable),
                "current": cells((a.current_probability, a.current_impact) for a in applicable),
                "expected": cells((i.expected_probability, i.expected_impact) for i in expected),
                "by_group": {k: dict(v) for k, v in by_group.items()},
            }
        )


class SupportView(APIView):
    """Pannello di supporto della scheda di valutazione (§5.6): sola lettura."""

    def get(self, request, pk):
        _need(request.user, "risk_assessment", "view")
        a = _get("risk_assessment", pk, request.user)
        return Response(support_panel(a, request.user))


def support_panel(a: RiskAssessment, user) -> dict:
    from apps.compliance.models import RequirementException, RequirementStatus, RiskRequirementLink

    sc = a.scenario
    group_code = a.group.group if a.group_id else None
    systems = CampaignSystem.objects.filter(campaign_id=a.campaign_id, included=True)
    if group_code:
        systems = systems.filter(group=group_code)
    out_systems = []
    for s in systems:
        row = {
            "id": str(s.pk),
            "name": s.name,
            "bia_criticality": s.bia_criticality,
            "context_factors": s.context_factors,
            "exceptions_notes": s.exceptions_notes,
        }
        if sc.show_operation_context:
            row["operation_types"] = s.operation_types
            row["privileged"] = "privilegi" in s.context_factors
        out_systems.append(row)
    reqs = []
    ict = a.group.contains_ict_asset if a.group_id else True
    for lk in (
        RiskRequirementLink.objects.filter(scenario=sc)
        .select_related("requirement__framework")
        .order_by("link_type", "requirement__framework__name", "requirement__name")
    ):
        r = lk.requirement
        if r.status_obsolete:
            continue
        st = RequirementStatus.objects.filter(requirement=r).first()
        exc = None
        voluntary = False
        if st:
            if group_code:
                e = RequirementException.objects.filter(
                    status=st, target_type="group", target=group_code
                ).first()
                exc = {"state": e.state, "note": e.note} if e else None
            from apps.compliance.views import Connection, ConnectionDefinition  # noqa: F401

            d = ConnectionDefinition.objects.filter(name="requirement-status-system").first()
            if d:
                voluntary = Connection.objects.filter(
                    definition=d,
                    from_id=st.pk,
                    to_id__in=[s.system_id for s in systems if s.system_id],
                ).exists()
        # i requisiti con ambito «sistemi qualificati» (PSNC) compaiono solo se il gruppo ha un Bene ICT o c'è copertura volontaria
        if r.scope == "qualified_systems" and group_code and not (ict or voluntary):
            continue
        reqs.append(
            {
                "id": str(r.pk),
                "framework": r.framework.name,
                "name": r.name,
                "link_type": lk.link_type,
                "state": st.state if st else None,
                "group_exception": exc,
            }
        )
    return {
        "threats": sc.threats,
        "vulnerabilities": sc.vulnerabilities,
        "systems": out_systems,
        "requirements": reqs,
        "reference_criticality": a.group.reference_criticality if a.group_id else None,
        "residual_above_inherent": bool(
            a.current_score and a.inherent_score and a.current_score > a.inherent_score
        ),
        "show_operation_context": sc.show_operation_context,
    }


class PlanView(CampaignActionView):
    """Crea (se manca) il piano della campagna e allinea le righe obbligatorie."""

    action_perm = "view"

    def post(self, request, pk):
        c = self.campaign(request, pk)
        _need(request.user, "treatment_plan", "create")
        self.need_running(c)
        plan = risk.ensure_plan(c, request.user)
        if plan.status in ("draft", "in_review"):
            risk.sync_items(plan, request.user)
        return Response({"id": str(plan.pk), "revision": plan.revision, "status": plan.status})


class PlanActionView(APIView):
    def plan(self, request, pk, action="view"):
        _need(request.user, "treatment_plan", action)
        return _get("treatment_plan", pk, request.user, action)


class SyncItemsView(PlanActionView):
    def post(self, request, pk):
        return Response(risk.sync_items(self.plan(request, pk, "edit"), request.user))


class ChecksView(PlanActionView):
    def get(self, request, pk):
        p = self.plan(request, pk)
        problems = risk.plan_problems(p) if p.status in ("draft", "in_review") else []
        return Response({"ready": not problems, "problems": problems})


class NewRevisionView(PlanActionView):
    def post(self, request, pk):
        p = self.plan(request, pk, "edit")
        _need(request.user, "treatment_plan", "create")
        new = risk.new_revision(p, request.user)
        return Response({"id": str(new.pk), "revision": new.revision}, status=201)


class RegisterApprovalView(PlanActionView):
    """Registra la delibera degli Organi (data, estremi, verbale) e porta il piano ad «approvato»."""

    def post(self, request, pk):
        p = self.plan(request, pk, "view")
        d = request.data
        obj = services.transition(
            get_spec("treatment_plan"),
            p,
            request.user,
            "approved",
            str(d.get("note") or ""),
            data={
                "approval_date": d.get("approval_date"),
                "resolution_reference": d.get("resolution_reference"),
                "resolution_file": d.get("resolution_file") or [],
            },
        )
        return Response({"id": str(obj.pk), "status": obj.status})


class MeasuresView(APIView):
    """«Proponi misure»: requisiti non attuati/parziali collegati allo scenario; POST crea le azioni scelte."""

    def item(self, request, pk, action="view"):
        _need(request.user, "treatment_item", action)
        return _get("treatment_item", pk, request.user, action)

    def get(self, request, pk):
        return Response(risk.candidate_requirements(self.item(request, pk)))

    def post(self, request, pk):
        _need(request.user, "action", "create")
        item = self.item(request, pk, "edit")
        ids = request.data.get("requirements")
        if not isinstance(ids, list) or not ids:
            raise ApiError("invalid_request", 400)
        acts = risk.create_measures(item, [str(i) for i in ids], request.user)
        spec = get_spec("action")
        return Response(
            [{"id": str(a.pk), "code": spec.code(a.incremental_id)} for a in acts], status=201
        )


class ExportView(CampaignActionView):
    action_perm = "view"

    def get(self, request, pk, phase):
        c = self.campaign(request, pk)
        if request.user.can("risk_campaign", "export") is False:
            raise ApiError("permission_denied", 403)
        wb = exports.build(c, phase)
        if wb is None:
            raise ApiError("not_found", 404)
        buf = io.BytesIO()
        wb.save(buf)
        resp = HttpResponse(
            buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="{c.campaign_code}_{phase}.xlsx"'
        resp["X-Content-Type-Options"] = "nosniff"
        return resp
