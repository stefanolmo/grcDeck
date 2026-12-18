"""Schema dei cataloghi: ogni catalogo dichiara i campi specifici di ``CatalogItem.data``."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

FIELD_TYPES = ("int", "number", "text", "bool", "enum", "catalog")


@dataclass(frozen=True)
class CatalogField:
    name: str
    type: str  # int | number | text | bool | enum | catalog
    required: bool = False
    choices: tuple[str, ...] = ()  # per enum
    ref: str | None = None  # per catalog: chiave del catalogo riferito (si salva il codice)


@dataclass(frozen=True)
class CatalogSpec:
    key: str
    fields: tuple[CatalogField, ...] = ()
    single: bool = False  # una sola voce (es. soglia): non si aggiunge né si disattiva
    seed: tuple[dict, ...] = ()  # {"code", "it", "en"?, "description"?, "data": {...}}
    validate: Callable[[list, dict], None] | None = field(default=None, compare=False)


_REGISTRY: dict[str, CatalogSpec] = {}


def register_catalog(spec: CatalogSpec) -> CatalogSpec:
    _REGISTRY[spec.key] = spec
    return spec


def get_catalog(key: str) -> CatalogSpec | None:
    from . import definitions  # noqa: F401  (popola il registro)

    return _REGISTRY.get(key)


def all_catalogs() -> list[CatalogSpec]:
    from . import definitions  # noqa: F401

    return list(_REGISTRY.values())
