"""Campi derivati e regole di coerenza dei requisiti e degli stati di attuazione."""

from __future__ import annotations

from apps.catalogs import queries
from apps.core.exceptions import ApiError
from apps.entities import hooks
from apps.entities.registry import get_spec

from .calculations import parse_code


@hooks.before_save("requirement")
def _requirement_before_save(obj, user, event):
    parts = parse_code(obj.name)
    if parts is None:
        raise ApiError("invalid_requirement_code", 400, value=obj.name)
    obj.name = obj.name.strip()
    obj.function, obj.category, obj.measure, obj.point = (
        parts["function"],
        parts["category"],
        parts["measure"],
        parts["point"],
    )
    fw = obj.framework
    if not obj.scope:  # ambito predefinito del framework, poi modificabile per singolo requisito
        obj.scope = fw.default_scope or "organization"
        if obj.scope == "qualified_systems" and not obj.scope_qualifications:
            obj.scope_qualifications = list(fw.default_scope_qualifications or [])
    if obj.scope == "qualified_systems" and not obj.scope_qualifications:
        raise ApiError("scope_qualifications_required", 400)


@hooks.before_save("requirement_status")
def _status_before_save(obj, user, event):
    req = obj.requirement
    obj.name = f"{req.framework.name} {req.name}"
    weights = {
        i.code: i.data.get("weight")
        for i in queries.items("requirement_status_weights", active_only=False)
    }
    if obj.state and weights.get(obj.state, 1) is None and not obj.na_rationale.strip():
        raise ApiError("na_rationale_required", 400)


def requirement_spec():
    return get_spec("requirement")


# --- azione verificata → proposta (non applicazione) di aggiornare lo stato del requisito ---------------------
@hooks.on_write("action")
def _action_verified(spec, obj, user, event):
    from apps.entities.models import Connection, ConnectionDefinition
    from apps.notifications.services import notify

    from .models import RequirementStatus

    if event != "transition" or obj.status != "verified":
        return
    d = ConnectionDefinition.objects.filter(name="action-requirement").first()
    if d is None:
        return
    code = spec.code(obj.incremental_id)
    for c in Connection.objects.filter(definition=d, from_id=obj.pk):
        st = (
            RequirementStatus.objects.filter(requirement_id=c.to_id)
            .exclude(state="attuato")
            .first()
        )
        if st is None:
            continue
        for u in st.responsible_users.all():
            notify(
                u,
                "requirement_proposal",
                title={
                    "it": f"Azione {code} verificata: valuta di aggiornare lo stato di {st.name}",
                    "en": f"Action {code} verified: consider updating the status of {st.name}",
                },
                link=f"/compliance/requirements?open={c.to_id}",
            )


# --- relazioni strutturali in sola lettura (tab Relazioni e mappa) ---------------------------------------------
def _group(key, it, en, target, spec, rows):
    return {
        "key": key,
        "labels": {"it": it, "en": en},
        "forward": True,
        "hierarchical": False,
        "target": target,
        "count": len(rows),
        "hidden": 0,
        "items": [
            {
                "id": str(o.pk),
                "incremental_id": o.incremental_id,
                "code": spec.code(o.incremental_id) if spec.prefix else "",
                "name": o.name,
                "type": target,
                "path": spec.path,
            }
            for o in rows
        ],
    }


def _requirement_relations(obj, user):
    from apps.entities import scoping

    sc = get_spec("risk_scenario")
    if sc is None or not user.can("risk_scenario", "view"):
        return []
    ids = obj.risk_links.values_list("scenario_id", flat=True)
    rows = list(
        scoping.restrict(sc.model.objects.filter(pk__in=ids), sc, user, "view").order_by("code")
    )
    return (
        [_group("risk-links", "Rischi collegati", "Linked risks", "risk_scenario", sc, rows)]
        if rows
        else []
    )


def _scenario_relations(obj, user):
    from apps.entities import scoping

    rq = get_spec("requirement")
    if rq is None or not user.can("requirement", "view"):
        return []
    ids = obj.requirement_links.values_list("requirement_id", flat=True)
    rows = list(
        scoping.restrict(rq.model.objects.filter(pk__in=ids), rq, user, "view").order_by(
            "framework__name", "name"
        )
    )
    return (
        [
            _group(
                "requirement-links",
                "Requisiti collegati",
                "Linked requirements",
                "requirement",
                rq,
                rows,
            )
        ]
        if rows
        else []
    )


def _status_relations(obj, user):
    rq = get_spec("requirement")
    if rq is None or not user.can("requirement", "view"):
        return []
    return [
        _group(
            "status-requirement", "Requisito", "Requirement", "requirement", rq, [obj.requirement]
        )
    ]


from apps.entities import origins  # noqa: E402

origins.register_relation_provider("requirement", _requirement_relations)
origins.register_relation_provider("risk_scenario", _scenario_relations)
origins.register_relation_provider("requirement_status", _status_relations)
