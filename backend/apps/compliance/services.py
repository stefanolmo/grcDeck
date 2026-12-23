"""Scritture non gestite dal motore generico: mappatura rischi↔requisiti ed eccezioni degli stati."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.catalogs import queries
from apps.core.exceptions import ApiError
from apps.entities import services
from apps.entities.models import Connection, ConnectionDefinition, Revision
from apps.entities.registry import get_spec

from .calculations import AUTO_CLASSES, classify
from .models import (
    LINK_TYPES,
    Requirement,
    RequirementException,
    RequirementStatus,
    RiskRequirementLink,
)


def _touch(spec, obj, user, changes: list[str], extra: dict):
    """Nuova versione di un'entità per una modifica a righe figlie (collegamenti, eccezioni), con voce di storico."""
    obj.version += 1
    obj.updated_by, obj.updated_at = user, timezone.now()
    obj.save(update_fields=["version", "updated_by", "updated_at"])
    Revision.objects.create(
        entity_type=spec.key,
        entity_id=obj.pk,
        version=obj.version,
        action=Revision.Action.UPDATE,
        snapshot={**services.snapshot(spec, obj), **extra},
        changes=changes,
        user=user,
        user_email=getattr(user, "email", "") or "",
    )


def recompute_classification(requirement: Requirement) -> bool:
    """Diretto/Supporto dalla mappatura; non tocca Trasversale e Regola normativa (impostate a mano)."""
    if requirement.classification not in AUTO_CLASSES:
        return False
    new = classify(list(requirement.risk_links.values_list("link_type", flat=True))) or ""
    if new == requirement.classification:
        return False
    services.set_computed(
        get_spec("requirement"), requirement, {"classification": new or None}, note="mapping"
    )
    return True


def _clean_items(items, key_name: str, valid_keys) -> dict:
    if not isinstance(items, list):
        raise ApiError("invalid_links", 400)
    out: dict = {}
    for it in items:
        key = str(it.get(key_name) or "") if isinstance(it, dict) else ""
        kind = it.get("link_type") if isinstance(it, dict) else None
        if key not in valid_keys or kind not in LINK_TYPES:
            raise ApiError("invalid_links", 400, value=key)
        out[key] = kind
    return out


@transaction.atomic
def set_links_for_requirement(requirement: Requirement, user, items) -> None:
    from apps.risk.models import RiskScenario

    wanted = _clean_items(
        items, "scenario", {str(pk) for pk in RiskScenario.objects.values_list("pk", flat=True)}
    )
    _replace_links(requirement, user, wanted)


@transaction.atomic
def set_links_for_scenario(scenario, user, items) -> None:
    wanted = _clean_items(
        items, "requirement", {str(pk) for pk in Requirement.objects.values_list("pk", flat=True)}
    )
    current = {
        str(link.requirement_id): link.link_type for link in scenario.requirement_links.all()
    }
    if current == wanted:
        return
    scenario_spec = get_spec("risk_scenario")
    scenario.requirement_links.exclude(requirement_id__in=wanted.keys()).delete()
    affected = set(current) | set(wanted)
    for req_id, kind in wanted.items():
        RiskRequirementLink.objects.update_or_create(
            scenario=scenario, requirement_id=req_id, defaults={"link_type": kind}
        )
    _touch(scenario_spec, scenario, user, ["requirement_links"], {"requirement_links": wanted})
    for req in Requirement.objects.filter(pk__in=affected):
        recompute_classification(req)


def _replace_links(requirement: Requirement, user, wanted: dict):
    wanted_by_scenario = wanted
    current = {str(link.scenario_id): link.link_type for link in requirement.risk_links.all()}
    if current == wanted_by_scenario:
        return
    requirement.risk_links.exclude(scenario_id__in=wanted_by_scenario.keys()).delete()
    for sid, kind in wanted_by_scenario.items():
        RiskRequirementLink.objects.update_or_create(
            requirement=requirement, scenario_id=sid, defaults={"link_type": kind}
        )
    requirement.refresh_from_db()
    _touch(
        get_spec("requirement"),
        requirement,
        user,
        ["risk_links"],
        {"risk_links": wanted_by_scenario},
    )
    requirement.refresh_from_db()
    recompute_classification(requirement)


def state_codes() -> set[str]:
    return set(queries.codes("requirement_status_weights"))


@transaction.atomic
def set_exceptions(status: RequirementStatus, user, items) -> list[RequirementException]:
    """Sostituisce le eccezioni dello stato (gruppo omogeneo o sistema) e registra la modifica nello storico."""
    from apps.inventory.models import System

    if not isinstance(items, list):
        raise ApiError("invalid_exceptions", 400)
    groups = set(queries.codes("homogeneous_groups"))
    states = state_codes()
    seen, clean = set(), []
    for it in items:
        if not isinstance(it, dict):
            raise ApiError("invalid_exceptions", 400)
        ttype, target, state = it.get("target_type"), str(it.get("target") or ""), it.get("state")
        if ttype not in ("group", "system") or state not in states or (ttype, target) in seen:
            raise ApiError("invalid_exceptions", 400, value=target)
        if ttype == "group" and target not in groups:
            raise ApiError("invalid_exceptions", 400, value=target)
        if ttype == "system" and not System.objects.filter(pk=target).exists():
            raise ApiError("invalid_exceptions", 400, value=target)
        seen.add((ttype, target))
        clean.append((ttype, target, state, str(it.get("note") or "")[:2000]))
    before = [(e.target_type, e.target, e.state, e.note) for e in status.exceptions.all()]
    if sorted(before) == sorted(clean):
        return list(status.exceptions.all())
    status.exceptions.all().delete()
    RequirementException.objects.bulk_create(
        [
            RequirementException(status=status, target_type=t, target=g, state=s, note=n)
            for t, g, s, n in clean
        ]
    )
    _touch(
        get_spec("requirement_status"),
        status,
        user,
        ["exceptions"],
        {
            "exceptions": [
                {"target_type": t, "target": g, "state": s, "note": n}
                for t, g, s, n in sorted(clean)
            ]
        },
    )
    return list(status.exceptions.all())


# --- procedura documentata (colonna «Proc.» delle misure rafforzate) -----------------------------------------------------------
def procedure_state(requirement) -> dict:
    """Un requisito che richiede una procedura documentata è coperto da un documento di tipo «procedura» collegato (collegamento
    ``document-requirement``) con una versione pubblicata in vigore. Stati: ``missing`` | ``draft`` | ``current``."""
    if not requirement.requires_procedure:
        return {"required": False, "state": None, "documents": []}
    d = ConnectionDefinition.objects.filter(name="document-requirement").first()
    docs = []
    if d is not None:
        ids = Connection.objects.filter(definition=d, to_id=requirement.pk).values_list(
            "from_id", flat=True
        )
        dspec = get_spec("document")
        docs = list(dspec.model.objects.filter(pk__in=ids)) if dspec else []
    kinds = {
        i.code: bool(i.data.get("is_procedure"))
        for i in queries.items("document_types", active_only=False)
    }
    procedures = [x for x in docs if kinds.get(x.doc_type)]
    current = [x for x in procedures if x.current_version_id and x.status != "withdrawn"]
    state = "current" if current else "draft" if procedures else "missing"
    return {
        "required": True,
        "state": state,
        "documents": [
            {
                "id": str(x.pk),
                "code": x.code,
                "name": x.name,
                "status": x.status,
                "current": bool(x.current_version_id),
                "procedure": kinds.get(x.doc_type, False),
            }
            for x in docs
        ],
    }
