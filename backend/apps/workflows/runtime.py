"""Dalle righe del builder alle funzioni eseguite dal motore (guard, permesso aggiuntivo, effetti).

Tutto è dichiarativo: da un elenco chiuso di regole, mai codice scritto dall'utente.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from django.utils import timezone

from apps.core.exceptions import ApiError
from apps.core.statemachine import Overlay, get_base_machine

from .models import WorkflowOverride

log = logging.getLogger(__name__)


def _empty(v) -> bool:
    return v is None or v == "" or v == [] or v == {}


def _required_guard(fields: list[str]):
    def guard(obj, user, note):
        for f in fields:
            if _empty(getattr(obj, f, None)):
                raise ApiError("workflow_field_required", 400, field=f)

    return guard


def _segregation_guard(rule: str):
    def guard(obj, user, note):
        if user is None:  # transizione di sistema
            return
        if rule == "creator" and obj.created_by_id == user.pk:
            raise ApiError("workflow_segregation", 403, rule=rule)
        if rule == "responsible" and obj.responsible_users.filter(pk=user.pk).exists():
            raise ApiError("workflow_segregation", 403, rule=rule)

    return guard


def _allow(roles: list[str], field: str):
    def allow(obj, user):
        if roles and user.role in roles:
            return True
        if field:
            u = getattr(obj, field, None)
            return u is not None and getattr(u, "pk", u) == user.pk
        return False

    return allow


def render(text: str, obj, spec, state: str, user) -> str:
    return (
        text.replace("{code}", spec.code(obj.incremental_id))
        .replace("{name}", obj.name)
        .replace("{state}", state)
        .replace("{user}", getattr(user, "email", "") or "")
    )


def _recipients(obj, roles: list[str], fields: list[str]) -> list:
    from apps.accounts.models import User

    out: dict = {}
    if roles:
        for u in User.objects.filter(is_active=True, role__in=roles):
            out[u.pk] = u
    for f in fields:
        u = getattr(obj, f, None)
        if u is not None and getattr(u, "is_active", False):
            out[u.pk] = u
    return list(out.values())


def _effect(spec_key: str, cfg: dict):
    def run(obj, user, note):
        from apps.entities.registry import get_spec

        try:
            spec = get_spec(spec_key)
            state = str(getattr(obj, get_base_machine(spec_key).field, ""))
            if cfg["type"] == "notify":
                from apps.notifications.services import notify

                title = {
                    lang: render(
                        cfg["title"].get(lang) or cfg["title"]["it"], obj, spec, state, user
                    )
                    for lang in ("it", "en")
                }
                for u in _recipients(obj, cfg.get("roles", []), cfg.get("user_fields", [])):
                    notify(u, "state_change", title=title, link=f"{spec.path}?open={obj.pk}")
            elif cfg["type"] == "create_action":
                from apps.tasks.actions import create_from_origin

                assignee = (
                    getattr(obj, cfg["assignee_field"], None) if cfg.get("assignee_field") else None
                )
                kw = {}
                if assignee is not None:
                    kw["assignee"] = str(getattr(assignee, "pk", assignee))
                if cfg.get("due_days") is not None:
                    kw["due_date"] = (
                        timezone.localdate() + timedelta(days=int(cfg["due_days"]))
                    ).isoformat()
                create_from_origin(
                    user,
                    origin_type=spec_key,
                    origin_id=obj.pk,
                    title=render(cfg["title"]["it"], obj, spec, state, user)[:255],
                    **kw,
                )
        except Exception:  # noqa: BLE001 — un effetto mal configurato non deve bloccare il processo
            log.exception("workflow: effetto %s fallito su %s", cfg.get("type"), spec_key)

    return run


def build_overlay(row: WorkflowOverride) -> Overlay:
    guards = []
    if row.required_fields:
        guards.append(_required_guard(list(row.required_fields)))
    if row.segregation:
        guards.append(_segregation_guard(row.segregation))

    def guard(obj, user, note):
        for g in guards:
            g(obj, user, note)

    return Overlay(
        permission=row.permission or None,
        note_required=row.note_required,
        enabled=row.enabled,
        guard=guard if guards else None,
        allow=_allow(list(row.approver_roles), row.approver_field)
        if (row.approver_roles or row.approver_field)
        else None,
        effects=tuple(_effect(row.entity, e) for e in row.effects),
        label=row.label or None,
    )


def load_overlays() -> dict[str, dict[str, Overlay]]:
    out: dict[str, dict[str, Overlay]] = {}
    for row in WorkflowOverride.objects.all():
        out.setdefault(row.entity, {})[row.transition_key] = build_overlay(row)
    return out
