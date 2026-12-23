from __future__ import annotations

from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalogs import queries
from apps.core.exceptions import ApiError
from apps.entities import scoping
from apps.entities.models import Connection, ConnectionDefinition
from apps.entities.registry import get_spec

from . import calculations, services
from .models import Framework, Requirement, RequirementStatus


def _need(user, resource: str, action: str):
    if not user.can(resource, action):
        raise ApiError("permission_denied", 403)


def _visible(model_key: str, pk, user, action="view"):
    spec = get_spec(model_key)
    obj = scoping.restrict(spec.model.objects.filter(pk=pk), spec, user, action).first()
    if obj is None:
        raise ApiError("not_found", 404)
    return obj


def weights() -> dict[str, float | None]:
    return {
        i.code: i.data.get("weight")
        for i in queries.items("requirement_status_weights", active_only=False)
    }


def _state_map(requirements) -> dict:
    return {
        s.requirement_id: s.state
        for s in RequirementStatus.objects.filter(requirement__in=requirements)
    }


class TreeView(APIView):
    """Albero Funzione → Categoria → Misura → Punti di un framework, con % di conformità a ogni livello."""

    def get(self, request):
        _need(request.user, "requirement", "view")
        fw_id = request.query_params.get("framework")
        fw = (
            Framework.objects.filter(pk=fw_id).first()
            if fw_id
            else Framework.objects.filter(active=True).first()
        )
        if fw is None:
            raise ApiError("not_found", 404)
        reqs = list(Requirement.objects.filter(framework=fw, status_obsolete=False))
        states = _state_map(reqs)
        rows = [
            {
                "id": str(r.pk),
                "name": r.name,
                "function": r.function,
                "category": r.category,
                "measure": r.measure,
                "point": r.point,
                "state": states.get(r.pk),
            }
            for r in reqs
        ]
        tree = calculations.build_tree(rows, weights())
        return Response(
            {
                "framework": {"id": str(fw.pk), "name": fw.name},
                "summary": calculations.weighted_summary([r["state"] for r in rows], weights()),
                "tree": tree,
            }
        )


class IctView(APIView):
    """Vista «Beni ICT»: requisiti con ambito «sistemi qualificati», con eccezioni sui sistemi qualificati e copertura volontaria."""

    def get(self, request):
        _need(request.user, "requirement", "view")
        from apps.inventory.models import System

        sys_spec = get_spec("system")
        systems_qs = (
            scoping.restrict(System.objects.all(), sys_spec, request.user, "view")
            if request.user.can("system", "view")
            else System.objects.none()
        )
        reqs = list(
            Requirement.objects.filter(
                scope="qualified_systems", status_obsolete=False
            ).select_related("framework")
        )
        statuses = {
            s.requirement_id: s
            for s in RequirementStatus.objects.filter(requirement__in=reqs).prefetch_related(
                "exceptions"
            )
        }
        quals = {q for r in reqs for q in r.scope_qualifications}
        qualified = [s for s in systems_qs if set(s.regulatory_qualifications) & quals]
        qualified_ids = {str(s.pk) for s in qualified}
        out = []
        for r in reqs:
            st = statuses.get(r.pk)
            exc = [
                e
                for e in (st.exceptions.all() if st else [])
                if e.target_type == "system" and e.target in qualified_ids
            ]
            voluntary = []
            if st:
                d = ConnectionDefinition.objects.filter(name="requirement-status-system").first()
                if d:
                    voluntary = [
                        str(c.to_id) for c in Connection.objects.filter(definition=d, from_id=st.pk)
                    ]
            out.append(
                {
                    "id": str(r.pk),
                    "name": r.name,
                    "framework": r.framework.name,
                    "state": st.state if st else None,
                    "qualifications": r.scope_qualifications,
                    "exceptions": [
                        {"system": e.target, "state": e.state, "note": e.note} for e in exc
                    ],
                    "voluntary_systems": voluntary,
                }
            )
        by_system: dict[str, int] = {}
        for r in out:
            for e in r["exceptions"]:
                by_system[e["system"]] = by_system.get(e["system"], 0) + 1
        return Response(
            {
                "systems": [
                    {
                        "id": str(s.pk),
                        "code": sys_spec.code(s.incremental_id),
                        "name": s.name,
                        "exceptions": by_system.get(str(s.pk), 0),
                    }
                    for s in qualified
                ],
                "requirements": out,
            }
        )


class RequirementRisksView(APIView):
    """Rischi collegati a un requisito (diretti / di supporto)."""

    def get(self, request, pk):
        _need(request.user, "requirement", "view")
        req = _visible("requirement", pk, request.user)
        return Response(
            [
                {
                    "scenario": str(lk.scenario_id),
                    "code": lk.scenario.code,
                    "name": lk.scenario.name,
                    "link_type": lk.link_type,
                }
                for lk in req.risk_links.select_related("scenario").order_by("scenario__code")
            ]
        )

    def put(self, request, pk):
        _need(request.user, "requirement", "edit")
        req = _visible("requirement", pk, request.user, "edit")
        services.set_links_for_requirement(req, request.user, request.data.get("links"))
        return self.get(request, pk)


class ScenarioRequirementsView(APIView):
    """Requisiti collegati a uno scenario di rischio (stessa mappatura, vista dallo scenario)."""

    def get(self, request, pk):
        _need(request.user, "risk_scenario", "view")
        sc = _visible("risk_scenario", pk, request.user)
        return Response(
            [
                {
                    "requirement": str(lk.requirement_id),
                    "name": lk.requirement.name,
                    "framework": lk.requirement.framework.name,
                    "link_type": lk.link_type,
                }
                for lk in sc.requirement_links.select_related("requirement__framework").order_by(
                    "requirement__framework__name", "requirement__name"
                )
            ]
        )

    def put(self, request, pk):
        _need(request.user, "risk_scenario", "edit")
        sc = _visible("risk_scenario", pk, request.user, "edit")
        services.set_links_for_scenario(sc, request.user, request.data.get("links"))
        return self.get(request, pk)


class ExceptionsView(APIView):
    def get(self, request, pk):
        _need(request.user, "requirement_status", "view")
        st = _visible("requirement_status", pk, request.user)
        return Response([_exc(e) for e in st.exceptions.all()])

    def put(self, request, pk):
        _need(request.user, "requirement_status", "edit")
        st = _visible("requirement_status", pk, request.user, "edit")
        return Response(
            [
                _exc(e)
                for e in services.set_exceptions(st, request.user, request.data.get("exceptions"))
            ]
        )


def _exc(e) -> dict:
    return {"target_type": e.target_type, "target": e.target, "state": e.state, "note": e.note}


class AttuazioneView(APIView):
    """Tutto ciò che serve alla scheda «Attuazione» di un requisito: stato, eccezioni, azioni collegate e proposte."""

    def get(self, request, pk):
        _need(request.user, "requirement", "view")
        req = _visible("requirement", pk, request.user)
        st = RequirementStatus.objects.filter(requirement=req).first()
        actions = []
        d = ConnectionDefinition.objects.filter(name="action-requirement").first()
        act_spec = get_spec("action")
        if d and act_spec and request.user.can("action", "view"):
            ids = Connection.objects.filter(definition=d, to_id=req.pk).values_list(
                "from_id", flat=True
            )
            qs = scoping.restrict(
                act_spec.model.objects.filter(pk__in=ids), act_spec, request.user, "view"
            )
            actions = [
                {
                    "id": str(a.pk),
                    "code": act_spec.code(a.incremental_id),
                    "name": a.name,
                    "status": a.status,
                    "due_date": a.due_date,
                    "verified_at": a.verified_at,
                }
                for a in qs.order_by("-incremental_id")
            ]
        since = st.last_review_date if st and st.last_review_date else None
        proposals = [
            a
            for a in actions
            if a["status"] == "verified"
            and a["verified_at"]
            and (since is None or a["verified_at"] > since)
            and (st is None or st.state != "attuato")
        ]
        return Response(
            {
                "status_id": str(st.pk) if st else None,
                "actions": actions,
                "proposals": proposals,
                "procedure": services.procedure_state(req),
            }
        )


class CreateActionView(APIView):
    """Crea un'azione (anche ricorrente, per le regole normative) con origine il requisito e collegata ad esso."""

    def post(self, request, pk):
        _need(request.user, "requirement", "view")
        _need(request.user, "action", "create")
        req = _visible("requirement", pk, request.user)
        from apps.tasks import actions as logic

        d = request.data
        title = str(d.get("title") or "").strip()
        if not title:
            raise ApiError("invalid_request", 400)
        kind = (
            "adempimento_normativo"
            if req.classification == "rule"
            else str(d.get("action_type") or "misura_trattamento")
        )
        act = logic.create_from_origin(
            request.user,
            origin_type="requirement",
            origin_id=req.pk,
            title=title,
            action_type=kind,
            description=str(d.get("description") or ""),
            assignee=d.get("assignee") or None,
            due_date=d.get("due_date") or None,
            recurrence_months=d.get("recurrence_months") or None,
            connections_payload={"action-requirement": [str(req.pk)]},
        )
        return Response(
            {"id": str(act.pk), "code": get_spec("action").code(act.incremental_id)}, status=201
        )


# --- livelli di mitigazione (§12.6bis) --------------------------------------------------------------------------------------
def _level_order() -> list[str]:
    return [i.code for i in queries.items("mitigation_levels", active_only=False)]


def _applicable_for(system, reqs, order):
    """Requisiti con livello applicabili al sistema: ``livello ≤ livello applicato`` (e ambito: se il requisito vale solo per
    i sistemi qualificati, il sistema deve averne una)."""
    from apps.bcm import calculations as bcm_calc

    out = []
    for r in reqs:
        if not bcm_calc.requirement_applies(
            r.mitigation_level, system.mitigation_level_applied or None, order
        ):
            continue
        if r.scope == "qualified_systems" and not (
            set(r.scope_qualifications) & set(system.regulatory_qualifications or [])
        ):
            continue
        out.append(r)
    return out


def _effective_state(requirement, system, statuses):
    st = statuses.get(requirement.pk)
    if st is None:
        return None, None
    for e in st.exceptions.all():
        if e.target_type == "system" and e.target == str(system.pk):
            return e.state, "exception"
    return st.state, "gme"


def _not_implemented(state) -> bool:
    w = weights()
    return state is None or (state in w and w[state] is not None and w[state] < 1)


def _levelled_requirements():
    return list(
        Requirement.objects.filter(status_obsolete=False)
        .exclude(mitigation_level="")
        .select_related("framework")
    )


class MitigationMatrixView(APIView):
    """Matrice sistemi × livelli di mitigazione: requisiti applicabili e non attuati per livello."""

    def get(self, request):
        _need(request.user, "requirement", "view")
        spec = get_spec("system")
        _need(request.user, "system", "view")
        systems = list(
            scoping.restrict(
                spec.model.objects.exclude(status="dismesso"), spec, request.user, "view"
            )
        )
        order = _level_order()
        reqs = _levelled_requirements()
        statuses = {
            s.requirement_id: s
            for s in RequirementStatus.objects.filter(requirement__in=reqs).prefetch_related(
                "exceptions"
            )
        }
        rows = []
        for s in systems:
            counts = {lv: {"applicable": 0, "not_implemented": 0} for lv in order}
            for r in _applicable_for(s, reqs, order):
                state, _ = _effective_state(r, s, statuses)
                c = counts[r.mitigation_level]
                c["applicable"] += 1
                c["not_implemented"] += int(_not_implemented(state))
            rows.append(
                {
                    "id": str(s.pk),
                    "code": spec.code(s.incremental_id),
                    "name": s.name,
                    "applied": s.mitigation_level_applied or None,
                    "category": s.relevance_category or None,
                    "counts": counts,
                }
            )
        return Response({"levels": order, "requirements_with_level": len(reqs), "systems": rows})


class SystemMitigationView(APIView):
    """Requisiti applicabili a un sistema per livello, con stato GME ed eccezione per il sistema."""

    def get(self, request, pk):
        _need(request.user, "requirement", "view")
        system = _visible("system", pk, request.user)
        order = _level_order()
        reqs = _levelled_requirements()
        statuses = {
            s.requirement_id: s
            for s in RequirementStatus.objects.filter(requirement__in=reqs).prefetch_related(
                "exceptions"
            )
        }
        out = []
        for r in _applicable_for(system, reqs, order):
            state, origin = _effective_state(r, system, statuses)
            out.append(
                {
                    "id": str(r.pk),
                    "name": r.name,
                    "framework": r.framework.name,
                    "level": r.mitigation_level,
                    "conditions": r.applicability_conditions,
                    "state": state,
                    "state_origin": origin,
                    "not_implemented": _not_implemented(state),
                }
            )
        out.sort(key=lambda x: (order.index(x["level"]), x["framework"], x["name"]))
        return Response({"applied": system.mitigation_level_applied or None, "results": out})


class ProceduresView(APIView):
    """Requisiti che richiedono una procedura documentata, con lo stato della copertura (mancante / in bozza / in vigore)."""

    def get(self, request):
        _need(request.user, "requirement", "view")
        fw = request.query_params.get("framework")
        qs = scoping.restrict(
            Requirement.objects.filter(
                requires_procedure=True, status_obsolete=False
            ).select_related("framework"),
            get_spec("requirement"),
            request.user,
            "view",
        )
        if fw:
            qs = qs.filter(framework_id=fw)
        rows = []
        for r in qs.order_by("framework__name", "name"):
            p = services.procedure_state(r)
            rows.append(
                {
                    "id": str(r.pk),
                    "name": r.name,
                    "framework": r.framework.name,
                    "level": r.mitigation_level or None,
                    "state": p["state"],
                    "documents": p["documents"],
                }
            )
        counts = {
            k: sum(1 for x in rows if x["state"] == k) for k in ("missing", "draft", "current")
        }
        return Response({"counts": counts, "total": len(rows), "results": rows})
