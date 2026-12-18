"""Lettura dei cataloghi per il resto del codice (i valori di business non sono cablati)."""

from __future__ import annotations

from .models import CatalogItem


def items(catalog: str, *, active_only: bool = True) -> list[CatalogItem]:
    qs = CatalogItem.objects.filter(catalog=catalog)
    if active_only:
        qs = qs.filter(is_active=True)
    return list(qs.order_by("order", "code"))


def get(catalog: str, code: str) -> CatalogItem | None:
    return CatalogItem.objects.filter(catalog=catalog, code=code).first()


def codes(catalog: str, *, active_only: bool = True) -> list[str]:
    return [i.code for i in items(catalog, active_only=active_only)]


def rank(catalog: str) -> dict[str, int]:
    """Posizione di ogni codice nell'ordine del catalogo (per massimi e confronti)."""
    return {i.code: n for n, i in enumerate(items(catalog, active_only=False))}
