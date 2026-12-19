"""Seed dei cataloghi: crea le voci mancanti; con ``update=True`` riallinea anche quelle esistenti."""

from __future__ import annotations

from django.utils import timezone

from .models import CatalogItem
from .registry import all_catalogs


def seed_catalogs(sender=None, update: bool = False, **kwargs) -> dict:
    created = updated = 0
    for spec in all_catalogs():
        for i, row in enumerate(spec.seed, start=1):
            defaults = {
                "labels": {"it": row["it"], "en": row["en"]},
                "description": row.get("description", ""),
                "order": i,
                "data": row["data"],
            }
            obj, was_created = CatalogItem.objects.get_or_create(
                catalog=spec.key, code=row["code"], defaults=defaults
            )
            if was_created:
                created += 1
            elif not update:
                # voci già presenti: si aggiungono solo i campi di ``data`` introdotti dopo (mai si toccano i valori esistenti)
                missing = {k: v for k, v in row["data"].items() if k not in obj.data}
                if missing:
                    obj.data = {**obj.data, **missing}
                    obj.version += 1
                    obj.save(update_fields=["data", "version"])
            elif update:
                for k, v in defaults.items():
                    setattr(obj, k, v)
                obj.version += 1
                obj.updated_at = timezone.now()
                obj.save()
                updated += 1
    return {"created": created, "updated": updated}
