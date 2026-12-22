"""Scrittura delle personalizzazioni: validazione contro la macchina in codice, controlli di coerenza, storico (``Revision``)."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import AccessRole
from apps.core import statemachine as sm
from apps.core.exceptions import ApiError
from apps.entities.models import Revision
from apps.entities.registry import get_spec

from .models import WorkflowOverride, WorkflowStateLabel

PERMISSIONS = ("transition", "approve")
SEGREGATIONS = ("creator", "responsible")
MAX_EFFECTS = 5
EFFECT_TYPES = ("notify", "create_action")


def _bad(field: str, reason: str = ""):
    raise ApiError("invalid_field", 400, field=field, reason=reason)


def base_or_404(entity: str) -> sm.Machine:
    m = sm.get_base_machine(entity)
    if m is None:
        raise ApiError("not_found", 404)
    return m


def transition_or_404(m: sm.Machine, key: str) -> sm.Transition:
    t = next((t for t in m.transitions if t.key == key), None)
    if t is None:
        raise ApiError("not_found", 404)
    return t


def user_fields(entity: str) -> list[str]:
    spec = get_spec(entity)
    return [f.name for f in spec.fields if f.type == "user"] if spec else []


def selectable_fields(entity: str) -> list[dict]:
    """Campi del modello che si possono pretendere «compilati» (non lo stato stesso)."""
    spec = get_spec(entity)
    m = sm.get_base_machine(entity)
    return [
        {"name": f.name, "type": f.type}
        for f in spec.fields
        if f.name != (m.field if m else "status") and f.type not in ("json",)
    ]


def _labels(raw, field: str, *, required: bool = False, limit: int = 200) -> dict:
    if raw in (None, {}, ""):
        if required:
            _bad(field, "required")
        return {}
    if not isinstance(raw, dict):
        _bad(field)
    out = {}
    for lang in ("it", "en"):
        v = str(raw.get(lang) or "").strip()
        if len(v) > limit:
            _bad(field, "too_long")
        if v:
            out[lang] = v
    if required and not out.get("it"):
        _bad(field, "required")
    if out and "it" not in out:
        out["it"] = out["en"]
    if out and "en" not in out:
        out["en"] = out["it"]
    return out


def _effects(entity: str, raw) -> list[dict]:
    if raw in (None, ""):
        return []
    if not isinstance(raw, list) or len(raw) > MAX_EFFECTS:
        _bad("effects", "too_many")
    roles = set(AccessRole.objects.values_list("key", flat=True))
    ufields = set(user_fields(entity))
    out = []
    for i, e in enumerate(raw):
        f = f"effects.{i}"
        if not isinstance(e, dict) or e.get("type") not in EFFECT_TYPES:
            _bad(f, "type")
        item: dict = {
            "type": e["type"],
            "title": _labels(e.get("title"), f"{f}.title", required=True),
        }
        if e["type"] == "notify":
            r, uf = list(e.get("roles") or []), list(e.get("user_fields") or [])
            if any(x not in roles for x in r) or any(x not in ufields for x in uf):
                _bad(f, "recipients")
            if not r and not uf:
                _bad(f, "recipients_required")
            item["roles"], item["user_fields"] = r, uf
        else:
            af = e.get("assignee_field") or ""
            if af and af not in ufields:
                _bad(f"{f}.assignee_field")
            due = e.get("due_days")
            if due is not None and (
                isinstance(due, bool) or not isinstance(due, int) or not 0 <= due <= 365
            ):
                _bad(f"{f}.due_days")
            item["assignee_field"], item["due_days"] = af, due
        out.append(item)
    return out


def clean_override(entity: str, t: sm.Transition, d: dict) -> dict:
    """Valida un'istruzione di personalizzazione rispetto alla transizione in codice. I limiti sono qui, non nell'interfaccia."""
    perm = d.get("permission") or ""
    if perm:
        if perm not in PERMISSIONS:
            _bad("permission")
        if sm.PERMISSION_RANK[perm] < sm.PERMISSION_RANK[t.permission]:
            raise ApiError("workflow_below_minimum", 400, field="permission", minimum=t.permission)
        if perm == t.permission:
            perm = ""
    nr = d.get("note_required")
    if nr is not None and not isinstance(nr, bool):
        _bad("note_required")
    if nr is False and t.note_required:
        raise ApiError("workflow_below_minimum", 400, field="note_required")
    if nr is False or (nr is True and t.note_required):
        nr = None
    enabled = d.get("enabled", True)
    if not isinstance(enabled, bool):
        _bad("enabled")
    if not enabled and not t.optional:
        raise ApiError("workflow_not_optional", 400)
    req = list(d.get("required_fields") or [])
    allowed = {f["name"] for f in selectable_fields(entity)}
    if len(req) > 10 or any(x not in allowed for x in req):
        _bad("required_fields")
    seg = d.get("segregation") or ""
    if seg and seg not in SEGREGATIONS:
        _bad("segregation")
    roles = list(d.get("approver_roles") or [])
    known = set(AccessRole.objects.values_list("key", flat=True))
    if any(r not in known for r in roles):
        _bad("approver_roles")
    af = d.get("approver_field") or ""
    if af and af not in user_fields(entity):
        _bad("approver_field")
    return {
        "permission": perm,
        "note_required": nr,
        "enabled": enabled,
        "required_fields": req,
        "segregation": seg,
        "approver_roles": roles,
        "approver_field": af,
        "effects": _effects(entity, d.get("effects")),
        "label": _labels(d.get("label"), "label", limit=40),
    }


def _invalidate() -> None:
    sm.invalidate()
    transaction.on_commit(sm.invalidate)


def is_default(c: dict) -> bool:
    return (
        not c["permission"]
        and c["note_required"] is None
        and c["enabled"]
        and not c["required_fields"]
        and not c["segregation"]
        and not c["approver_roles"]
        and not c["approver_field"]
        and not c["effects"]
        and not c["label"]
    )


FIELDS = (
    "permission",
    "note_required",
    "enabled",
    "required_fields",
    "segregation",
    "approver_roles",
    "approver_field",
    "effects",
    "label",
)


def _snapshot(row: WorkflowOverride | None, entity: str, key: str) -> dict:
    return {
        "entity": entity,
        "transition": key,
        **({f: getattr(row, f) for f in FIELDS} if row else {}),
    }


def _revision(row, entity_type: str, user, action, snapshot, changes, note=""):
    Revision.objects.create(
        entity_type=f"workflow:{entity_type}",
        entity_id=row.pk,
        version=row.version,
        action=action,
        snapshot=snapshot,
        changes=changes,
        note=note,
        user=user,
        user_email=getattr(user, "email", "") or "",
    )


@transaction.atomic
def save_override(
    entity: str, key: str, user, data: dict, *, check: bool = True
) -> WorkflowOverride | None:
    m = base_or_404(entity)
    t = transition_or_404(m, key)
    c = clean_override(entity, t, data)
    row = WorkflowOverride.objects.filter(entity=entity, transition_key=key).first()
    if is_default(c):
        reset_override(entity, key, user)
        return None
    now = timezone.now()
    if row is None:
        row = WorkflowOverride(entity=entity, transition_key=key, **c, updated_by=user)
        row.save()
        _revision(
            row, entity, user, Revision.Action.CREATE, _snapshot(row, entity, key), list(FIELDS)
        )
    else:
        changes = [f for f in FIELDS if getattr(row, f) != c[f]]
        if not changes:
            return row
        for f in FIELDS:
            setattr(row, f, c[f])
        row.version += 1
        row.updated_at, row.updated_by = now, user
        row.save()
        _revision(row, entity, user, Revision.Action.UPDATE, _snapshot(row, entity, key), changes)
    _invalidate()
    if check:
        errors = [i for i in issues(entity) if i["level"] == "error"]
        if errors:
            raise ApiError("workflow_invalid", 409, issues=errors)
    return row


@transaction.atomic
def reset_override(entity: str, key: str, user) -> None:
    row = WorkflowOverride.objects.filter(entity=entity, transition_key=key).first()
    if row is None:
        return
    row.version += 1
    _revision(row, entity, user, Revision.Action.DELETE, _snapshot(row, entity, key), list(FIELDS))
    row.delete()
    _invalidate()


@transaction.atomic
def save_labels(entity: str, user, labels: dict) -> None:
    m = base_or_404(entity)
    if not isinstance(labels, dict):
        _bad("labels")
    for state, raw in labels.items():
        if state not in m.states:
            _bad(f"labels.{state}", "state")
        lab = _labels(raw, f"labels.{state}", limit=60)
        row = WorkflowStateLabel.objects.filter(entity=entity, state=state).first()
        if not lab:
            if row:
                row.version += 1
                _revision(
                    row,
                    entity,
                    user,
                    Revision.Action.DELETE,
                    {"entity": entity, "state": state, "label": row.label},
                    ["label"],
                )
                row.delete()
            continue
        if row is None:
            row = WorkflowStateLabel.objects.create(
                entity=entity, state=state, label=lab, updated_by=user
            )
            _revision(
                row,
                entity,
                user,
                Revision.Action.CREATE,
                {"entity": entity, "state": state, "label": lab},
                ["label"],
            )
        elif row.label != lab:
            row.label, row.version = lab, row.version + 1
            row.updated_at, row.updated_by = timezone.now(), user
            row.save()
            _revision(
                row,
                entity,
                user,
                Revision.Action.UPDATE,
                {"entity": entity, "state": state, "label": lab},
                ["label"],
            )


def issues(entity: str) -> list[dict]:
    """Controlli di coerenza sulla macchina effettiva: errori (non si salva) e avvisi."""
    from .runtime import load_overlays

    base = base_or_404(entity)
    # calcolata direttamente dal database (anche non confermato): non tocca la cache condivisa tra le richieste
    eff = sm.apply_overlays(base, load_overlays().get(entity, {}))
    out: list[dict] = []
    reach = {eff.initial}
    grew = True
    while grew:
        grew = False
        for t in eff.transitions:
            if reach & set(t.sources) and t.to not in reach:
                reach.add(t.to)
                grew = True
    had_exit = {s for t in base.transitions for s in t.sources}
    for s in eff.states:
        if s not in reach:
            if s in {base.initial} | {t.to for t in base.transitions}:
                out.append({"level": "warning", "code": "state_unreachable", "state": s})
            continue
        if s in had_exit and not eff.available(
            s
        ):  # solo uscite facoltative disattivate: lo stato diventa finale
            out.append({"level": "warning", "code": "state_terminal", "state": s})
    return out


def detail(entity: str) -> dict:
    base = base_or_404(entity)
    eff = sm.get_machine(entity)
    spec = get_spec(entity)
    rows = {r.transition_key: r for r in WorkflowOverride.objects.filter(entity=entity)}
    eff_by_key = {t.key: t for t in eff.transitions}
    labels = {r.state: r.label for r in WorkflowStateLabel.objects.filter(entity=entity)}
    return {
        "entity": entity,
        "module": spec.module,
        "plural": spec.plural,
        "initial": base.initial,
        "states": list(base.states),
        "locked_states": list(base.locked_states),
        "state_labels": labels,
        "transitions": [
            {
                "key": t.key,
                "sources": list(t.sources),
                "to": t.to,
                "optional": t.optional,
                "base": {
                    "permission": t.permission,
                    "note_required": t.note_required,
                    "has_guard": t.guard is not None,
                    "has_effects": bool(t.effects),
                    "has_allow": t.allow is not None,
                },
                "override": (
                    {f: getattr(rows[t.key], f) for f in FIELDS} if t.key in rows else None
                ),
                "effective": (
                    {
                        "enabled": True,
                        "permission": eff_by_key[t.key].permission,
                        "note_required": eff_by_key[t.key].note_required,
                    }
                    if t.key in eff_by_key
                    else {"enabled": False}
                ),
            }
            for t in base.transitions
        ],
        "fields": selectable_fields(entity),
        "user_fields": user_fields(entity),
        "roles": list(AccessRole.objects.values("key", "name")),
        "issues": issues(entity),
    }


def summary() -> list[dict]:
    counts: dict[str, int] = {}
    for r in WorkflowOverride.objects.values_list("entity", flat=True):
        counts[r] = counts.get(r, 0) + 1
    lab: dict[str, int] = {}
    for r in WorkflowStateLabel.objects.values_list("entity", flat=True):
        lab[r] = lab.get(r, 0) + 1
    out = []
    for m in sm.base_machines():
        spec = get_spec(m.entity)
        if spec is None:
            continue
        out.append(
            {
                "entity": m.entity,
                "module": spec.module,
                "plural": spec.plural,
                "states": len(m.states),
                "transitions": len(m.transitions),
                "customized": counts.get(m.entity, 0) + lab.get(m.entity, 0),
            }
        )
    return sorted(out, key=lambda x: (x["module"], x["entity"]))


def export_config() -> dict:
    return {
        "version": 1,
        "transitions": [
            {
                "entity": r.entity,
                "transition": r.transition_key,
                **{f: getattr(r, f) for f in FIELDS},
            }
            for r in WorkflowOverride.objects.order_by("entity", "transition_key")
        ],
        "labels": [
            {"entity": r.entity, "state": r.state, "label": r.label}
            for r in WorkflowStateLabel.objects.order_by("entity", "state")
        ],
    }


@transaction.atomic
def import_config(user, data: dict) -> dict:
    """Sostituisce **tutte** le personalizzazioni con quelle del file; se una non è valida non cambia nulla."""
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ApiError("workflow_import_invalid", 400)
    trs, labs = data.get("transitions") or [], data.get("labels") or []
    if not isinstance(trs, list) or not isinstance(labs, list):
        raise ApiError("workflow_import_invalid", 400)
    for r in list(WorkflowOverride.objects.all()):
        reset_override(r.entity, r.transition_key, user)
    for r in list(WorkflowStateLabel.objects.all()):
        save_labels(r.entity, user, {r.state: {}})
    touched = set()
    for item in trs:
        if not isinstance(item, dict):
            raise ApiError("workflow_import_invalid", 400)
        save_override(item.get("entity", ""), item.get("transition", ""), user, item, check=False)
        touched.add(item["entity"])
    by_entity: dict[str, dict] = {}
    for item in labs:
        if not isinstance(item, dict):
            raise ApiError("workflow_import_invalid", 400)
        by_entity.setdefault(item.get("entity", ""), {})[item.get("state", "")] = item.get("label")
    for entity, labels in by_entity.items():
        save_labels(entity, user, labels)
        touched.add(entity)
    errors = [i | {"entity": e} for e in touched for i in issues(e) if i["level"] == "error"]
    if errors:
        raise ApiError("workflow_invalid", 409, issues=errors)
    return {"transitions": len(trs), "labels": len(labs)}


def state_labels() -> dict[str, dict[str, dict]]:
    out: dict[str, dict[str, dict]] = {}
    for r in WorkflowStateLabel.objects.all():
        out.setdefault(r.entity, {})[r.state] = r.label
    return out
