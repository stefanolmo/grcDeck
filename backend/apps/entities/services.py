"""Scrittura delle entità: unico punto che crea/modifica/elimina, con storico e versioni."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.core.exceptions import ApiError
from apps.core.statemachine import get_machine

from . import connections, hooks, modelfields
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


def clean_model_fields(
    spec: EntitySpec,
    data: dict | None,
    *,
    creating: bool,
    internal=False,
    current: dict | None = None,
) -> dict:
    """Valida i campi di modello. I calcolati (``editable=False``) non sono scrivibili da API."""
    data = dict(data or {})
    by_name = {f.name: f for f in spec.fields}
    unknown = set(data) - set(by_name)
    if unknown:
        raise ApiError("unknown_field", 400, field=sorted(unknown)[0])
    out = {}
    for f in spec.fields:
        if not f.editable and not internal:
            if f.name in data:
                raise ApiError("field_readonly", 400, field=f.name)
            continue
        if f.name in data:
            # un valore di catalogo già salvato e rimandato invariato resta valido anche se la voce è stata disattivata
            unchanged = current is not None and data[f.name] == current.get(f.name)
            out[f.name] = modelfields.clean(f, data[f.name], strict=not (internal or unchanged))
        elif creating:
            out[f.name] = modelfields.clean(f, f.default)
    return out


def _check_business_key(spec: EntitySpec, obj):
    if not spec.business_key:
        return
    lookup = {}
    for name in spec.business_key:
        f = spec.field(name)
        lookup[f"{name}_id" if f is not None and f.type in ("ref", "user") else name] = getattr(
            obj, f"{name}_id" if f is not None and f.type in ("ref", "user") else name
        )
    if spec.model.objects.filter(**lookup).exclude(pk=obj.pk).exists():
        raise ApiError("duplicate_business_key", 409, key=list(spec.business_key))


def snapshot(spec: EntitySpec, obj) -> dict:
    snap = _snapshot_base(spec, obj)
    if spec.fields:
        snap["fields"] = {f.name: modelfields.read(f, obj) for f in spec.fields}
    return snap


def _snapshot_base(spec: EntitySpec, obj) -> dict:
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
        if k in ("custom_fields", "fields"):
            names = set(old.get(k, {})) | set(new[k])
            changed += [f"{k}.{n}" for n in sorted(names) if old.get(k, {}).get(n) != new[k].get(n)]
        elif k == "connections":
            names = set(old.get(k, {})) | set(new[k])
            changed += [
                f"connections.{n}" for n in sorted(names) if old.get(k, {}).get(n) != new[k].get(n)
            ]
        elif old.get(k) != new[k]:
            changed.append(k)
    return changed


def _revision(spec, obj, user, action, snap, changes, note=""):
    Revision.objects.create(
        note=note,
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
    fields=None,
    internal_fields=None,
):
    cf = clean_custom_fields(spec.key, custom_fields, creating=True)
    mf = clean_model_fields(spec, fields, creating=True)
    if internal_fields:  # campi calcolati impostati dal codice (es. origine di un'azione)
        mf.update(clean_model_fields(spec, internal_fields, creating=False, internal=True))
    if (machine := get_machine(spec.key)) is not None:
        mf[machine.field] = machine.initial
    now = timezone.now()
    obj = spec.model(
        incremental_id=Counter.next(spec.key),
        name=name.strip(),
        description=description,
        custom_fields=cf,
        created_by=user,
        updated_by=user,
        created_at=now,
        updated_at=now,
    )
    for f in spec.fields:
        if f.name in mf:
            modelfields.write(f, obj, mf[f.name])
    hooks.run_before_save(spec, obj, user, "create")
    _check_business_key(spec, obj)
    obj.save()
    if responsible_users:
        obj.responsible_users.set(responsible_users)
    hooks.begin_defer()
    try:
        connections.apply(spec.key, obj.pk, connections_payload or {})
    finally:
        pending = hooks.end_defer()
    snap = snapshot(spec, obj)
    _revision(spec, obj, user, Revision.Action.CREATE, snap, list(snap))
    hooks.flush(pending)
    hooks.emit_write(spec, obj, user, "create")
    return obj


@transaction.atomic
def update(spec: EntitySpec, obj, user, *, expected_version=None, **data):
    obj = spec.model.objects.select_for_update().get(pk=obj.pk)
    machine = get_machine(spec.key)
    if machine is not None and getattr(obj, machine.field) in machine.locked_states:
        raise ApiError("entity_locked", 409, state=getattr(obj, machine.field))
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
    if data.get("fields") is not None:
        cleaned_fields = clean_model_fields(
            spec,
            data["fields"],
            creating=False,
            current={f.name: modelfields.read(f, obj) for f in spec.fields},
        )
        for f in spec.fields:
            if f.name in cleaned_fields:
                modelfields.write(f, obj, cleaned_fields[f.name])
    if data.get("responsible_users") is not None:
        obj.responsible_users.set(data["responsible_users"])
    hooks.begin_defer()
    try:
        connections.apply(spec.key, obj.pk, data.get("connections") or {})
    finally:
        pending = hooks.end_defer()
    hooks.run_before_save(spec, obj, user, "update")
    _check_business_key(spec, obj)

    after = snapshot(spec, obj)
    changes = _diff(before, after)
    if not changes:
        return obj  # nessuna modifica reale: nessuna nuova versione
    obj.version += 1
    obj.updated_by, obj.updated_at = user, timezone.now()
    obj.save()
    _revision(spec, obj, user, Revision.Action.UPDATE, after, changes)
    hooks.flush(pending)
    hooks.emit_write(spec, obj, user, "update")
    return obj


@transaction.atomic
def delete(spec: EntitySpec, obj, user):
    obj = spec.model.objects.select_for_update().get(pk=obj.pk)
    hooks.run_before_delete(spec, obj, user)
    snap = snapshot(spec, obj)
    obj.version += 1
    _revision(spec, obj, user, Revision.Action.DELETE, snap, ["deleted"])
    hooks.begin_defer()
    try:
        connections.remove_all(spec.key, obj.pk)
    finally:
        pending = hooks.end_defer()
    obj.delete()
    hooks.flush(pending)
    hooks.emit_write(spec, obj, user, "delete")


@transaction.atomic
def set_computed(spec: EntitySpec, obj, values: dict, *, note: str = "computed"):
    """Scrive campi calcolati (``editable=False``) con storico (utente «system»). Nessuna scrittura se invariati."""
    obj = spec.model.objects.select_for_update().get(pk=obj.pk)
    cleaned = clean_model_fields(spec, values, creating=False, internal=True)
    before = snapshot(spec, obj)
    for f in spec.fields:
        if f.name in cleaned:
            modelfields.write(f, obj, cleaned[f.name])
    after = snapshot(spec, obj)
    changes = _diff(before, after)
    if not changes:
        return obj
    obj.version += 1
    obj.updated_at = timezone.now()
    obj.save()
    Revision.objects.create(
        entity_type=spec.key,
        entity_id=obj.pk,
        version=obj.version,
        action=Revision.Action.UPDATE,
        snapshot=after,
        changes=changes,
        user=None,
        user_email=f"system:{note}",
    )
    return obj


@transaction.atomic
def transition(spec: EntitySpec, obj, user, to: str, note: str = "", data: dict | None = None):
    """Cambio di stato secondo la macchina a stati dell'entità (permessi, guard, effetti, storico)."""
    machine = get_machine(spec.key)
    if machine is None:
        raise ApiError("no_state_machine", 400)
    obj = spec.model.objects.select_for_update().get(pk=obj.pk)
    current = getattr(obj, machine.field)
    tr = next((t for t in machine.available(current) if t.to == to), None)
    if tr is None:
        raise ApiError("transition_not_allowed", 409, source=current, to=to)
    if user is not None and not user.can(spec.key, tr.permission):
        if not (tr.allow and tr.allow(obj, user) and user.can(spec.key, "view")):
            raise ApiError("permission_denied", 403)
    obj._transition_data = (
        data or {}
    )  # dati aggiuntivi per guard/prepare (es. estremi di una delibera)
    note = (note or "").strip()
    if tr.note_required and not note:
        raise ApiError("transition_note_required", 400)
    if tr.guard:
        tr.guard(obj, user, note)
    before = snapshot(spec, obj)
    if tr.prepare:
        tr.prepare(obj, user, note)
    setattr(obj, machine.field, to)
    obj.version += 1
    obj.updated_by, obj.updated_at = user, timezone.now()
    obj.save()
    after = snapshot(spec, obj)
    _revision(spec, obj, user, Revision.Action.TRANSITION, after, _diff(before, after), note=note)
    for effect in tr.effects:
        effect(obj, user, note)
    hooks.emit_write(spec, obj, user, "transition")
    return obj
