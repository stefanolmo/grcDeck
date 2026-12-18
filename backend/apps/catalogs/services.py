"""Scrittura delle voci di catalogo: validazione dello schema e storico (``Revision``)."""

from __future__ import annotations

import re

from django.db import transaction
from django.utils import timezone

from apps.core.exceptions import ApiError
from apps.entities.models import Revision

from .models import CatalogItem
from .registry import CatalogSpec
from .signals import catalog_changed

CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,59}$")


def _clean_data(spec: CatalogSpec, data: dict) -> dict:
    data = dict(data or {})
    known = {f.name: f for f in spec.fields}
    if set(data) - set(known):
        raise ApiError("catalog_unknown_field", 400, field=sorted(set(data) - set(known))[0])
    out = {}
    for f in spec.fields:
        v = data.get(f.name)
        if v in (None, ""):
            if f.required:
                raise ApiError("catalog_field_required", 400, field=f.name)
            out[f.name] = None
            continue
        if f.type == "int":
            if isinstance(v, bool) or not isinstance(v, int):
                raise ApiError("catalog_field_invalid", 400, field=f.name)
        elif f.type == "number":
            if isinstance(v, bool) or not isinstance(v, int | float):
                raise ApiError("catalog_field_invalid", 400, field=f.name)
        elif f.type == "bool":
            if not isinstance(v, bool):
                raise ApiError("catalog_field_invalid", 400, field=f.name)
        elif f.type == "text":
            if not isinstance(v, str) or len(v) > 200:
                raise ApiError("catalog_field_invalid", 400, field=f.name)
            v = v.strip()
        elif f.type == "enum":
            if v not in f.choices:
                raise ApiError("catalog_field_invalid", 400, field=f.name)
        elif f.type == "catalog":
            if not CatalogItem.objects.filter(catalog=f.ref, code=v, is_active=True).exists():
                raise ApiError("catalog_field_invalid", 400, field=f.name)
        out[f.name] = v
    return out


def _clean_labels(labels) -> dict:
    if not isinstance(labels, dict):
        raise ApiError("labels_required", 400)
    out = {k: str(v).strip() for k, v in labels.items() if k in ("it", "en") and str(v).strip()}
    if not out:
        raise ApiError("labels_required", 400)
    return out


def _snapshot(o: CatalogItem) -> dict:
    return {
        "code": o.code,
        "labels": o.labels,
        "description": o.description,
        "order": o.order,
        "is_active": o.is_active,
        "data": o.data,
    }


def _revision(o: CatalogItem, user, action, changes):
    Revision.objects.create(
        entity_type=f"catalog:{o.catalog}",
        entity_id=o.pk,
        version=o.version,
        action=action,
        snapshot=_snapshot(o),
        changes=changes,
        user=user,
        user_email=getattr(user, "email", "") or "",
    )


def _validate(spec: CatalogSpec, obj: CatalogItem | None, code, data, is_active):
    if spec.validate:
        others = list(
            CatalogItem.objects.filter(catalog=spec.key).exclude(pk=obj.pk if obj else None)
        )
        spec.validate(others, {"code": code, "data": data, "is_active": is_active})


@transaction.atomic
def create_item(
    spec: CatalogSpec, user, *, code, labels, description="", order=None, data=None, is_active=True
):
    if spec.single:
        raise ApiError("catalog_single", 400)
    if not isinstance(code, str) or not CODE_RE.match(code):
        raise ApiError("catalog_code_invalid", 400)
    if CatalogItem.objects.filter(catalog=spec.key, code=code).exists():
        raise ApiError("catalog_code_exists", 409)
    clean = _clean_data(spec, data)
    labels = _clean_labels(labels)
    _validate(spec, None, code, clean, is_active)
    if order is None:
        last = CatalogItem.objects.filter(catalog=spec.key).order_by("-order").first()
        order = (last.order + 1) if last else 1
    now = timezone.now()
    obj = CatalogItem.objects.create(
        catalog=spec.key,
        code=code,
        labels=labels,
        description=description,
        order=order,
        is_active=is_active,
        data=clean,
        updated_by=user,
        created_at=now,
        updated_at=now,
    )
    _revision(obj, user, Revision.Action.CREATE, list(_snapshot(obj)))
    catalog_changed.send(sender=None, catalog=spec.key)
    return obj


@transaction.atomic
def update_item(spec: CatalogSpec, obj: CatalogItem, user, **d):
    obj = CatalogItem.objects.select_for_update().get(pk=obj.pk)
    before = _snapshot(obj)
    if "code" in d and d["code"] != obj.code:
        raise ApiError("catalog_code_immutable", 400)  # i codici sono riferiti da altri dati
    if "labels" in d:
        obj.labels = _clean_labels(d["labels"])
    if "description" in d:
        obj.description = d["description"] or ""
    if "order" in d and d["order"] is not None:
        obj.order = int(d["order"])
    if "is_active" in d:
        if spec.single and not d["is_active"]:
            raise ApiError("catalog_single", 400)
        obj.is_active = bool(d["is_active"])
    if "data" in d:
        obj.data = _clean_data(spec, {**obj.data, **(d["data"] or {})})
    _validate(spec, obj, obj.code, obj.data, obj.is_active)
    after = _snapshot(obj)
    changes = [k for k in after if before[k] != after[k]]
    if not changes:
        return obj
    obj.version += 1
    obj.updated_by, obj.updated_at = user, timezone.now()
    obj.save()
    _revision(obj, user, Revision.Action.UPDATE, changes)
    catalog_changed.send(sender=None, catalog=spec.key)
    return obj
