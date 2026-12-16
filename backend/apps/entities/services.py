"""Scrittura delle entità: unico punto che crea/modifica/elimina, con storico e versioni."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.core.exceptions import ApiError

from . import connections
from .fields import FieldError, clean_value
from .models import Counter, CustomFieldDefinition, Revision
from .registry import EntitySpec


def active_definitions(entity_key: str) -> dict[str, CustomFieldDefinition]:
    return {
        d.name: d
        for d in CustomFieldDefinition.objects.filter(entity_type=entity_key, is_active=True)
    }


def clean_custom_fields(entity_key: str, data: dict | None, *, creating: bool) -> dict:
    """Valida solo le chiavi presenti (e i default/obbligatori in creazione)."""
    defs = active_definitions(entity_key)
    data = dict(data or {})
    unknown = set(data) - set(defs)
    if unknown:
        raise ApiError("unknown_custom_field", 400, field=sorted(unknown)[0])
    out = {}
    for name, d in defs.items():
        if name in data:
            raw = data[name]
        elif creating:
            raw = d.default
        else:
            continue
        try:
            value = clean_value(d, raw)
        except FieldError as exc:
            raise ApiError("invalid_custom_field", 400, field=name, reason=exc.code) from exc
        out[name] = value
    return out


def snapshot(spec: EntitySpec, obj) -> dict:
    return {
        "name": obj.name,
        "description": obj.description,
        "custom_fields": obj.custom_fields,
        "responsible_users": sorted(
            str(i) for i in obj.responsible_users.values_list("pk", flat=True)
        ),
        "connections": {
            k: sorted(v) for k, v in connections.read_one(spec.key, obj.pk).items() if v
        },
    }


def _diff(old: dict | None, new: dict) -> list[str]:
    if old is None:
        return list(new)
    changed = []
    for k in new:
        if k == "custom_fields":
            names = set(old.get(k, {})) | set(new[k])
            changed += [
                f"custom_fields.{n}"
                for n in sorted(names)
                if old.get(k, {}).get(n) != new[k].get(n)
            ]
        elif k == "connections":
            names = set(old.get(k, {})) | set(new[k])
            changed += [
                f"connections.{n}" for n in sorted(names) if old.get(k, {}).get(n) != new[k].get(n)
            ]
        elif old.get(k) != new[k]:
            changed.append(k)
    return changed


def _revision(spec, obj, user, action, snap, changes):
    Revision.objects.create(
        entity_type=spec.key,
        entity_id=obj.pk,
        version=obj.version,
        action=action,
        snapshot=snap,
        changes=changes,
        user=user,
        user_email=getattr(user, "email", "") or "",
    )


@transaction.atomic
def create(
    spec: EntitySpec,
    user,
    *,
    name,
    description="",
    custom_fields=None,
    connections_payload=None,
    responsible_users=None,
):
    cf = clean_custom_fields(spec.key, custom_fields, creating=True)
    now = timezone.now()
    obj = spec.model.objects.create(
        incremental_id=Counter.next(spec.key),
        name=name.strip(),
        description=description,
        custom_fields=cf,
        created_by=user,
        updated_by=user,
        created_at=now,
        updated_at=now,
    )
    if responsible_users:
        obj.responsible_users.set(responsible_users)
    connections.apply(spec.key, obj.pk, connections_payload or {})
    snap = snapshot(spec, obj)
    _revision(spec, obj, user, Revision.Action.CREATE, snap, list(snap))
    return obj


@transaction.atomic
def update(spec: EntitySpec, obj, user, *, expected_version=None, **data):
    obj = spec.model.objects.select_for_update().get(pk=obj.pk)
    if expected_version is not None and expected_version != obj.version:
        raise ApiError("edit_conflict", 409, current_version=obj.version)
    before = snapshot(spec, obj)

    if "name" in data:
        obj.name = data["name"].strip()
    if "description" in data:
        obj.description = data["description"]
    if data.get("custom_fields") is not None:
        cleaned = clean_custom_fields(spec.key, data["custom_fields"], creating=False)
        merged = {**obj.custom_fields, **cleaned}
        obj.custom_fields = {k: v for k, v in merged.items() if v is not None}
    if data.get("responsible_users") is not None:
        obj.responsible_users.set(data["responsible_users"])
    connections.apply(spec.key, obj.pk, data.get("connections") or {})

    after = snapshot(spec, obj)
    changes = _diff(before, after)
    if not changes:
        return obj  # nessuna modifica reale: nessuna nuova versione
    obj.version += 1
    obj.updated_by, obj.updated_at = user, timezone.now()
    obj.save()
    _revision(spec, obj, user, Revision.Action.UPDATE, after, changes)
    return obj


@transaction.atomic
def delete(spec: EntitySpec, obj, user):
    obj = spec.model.objects.select_for_update().get(pk=obj.pk)
    snap = snapshot(spec, obj)
    obj.version += 1
    _revision(spec, obj, user, Revision.Action.DELETE, snap, ["deleted"])
    connections.remove_all(spec.key, obj.pk)
    obj.delete()
