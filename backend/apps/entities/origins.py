"""Riferimenti «di origine» e relazioni strutturali in sola lettura.

- ``register_origin(tipo, resolver)``: un oggetto (anche non-entità, es. una riga di piano) può essere l'origine di
  un'altra entità. ``resolver(id) -> {"label", "code", "path"} | None``. I tipi che sono entità registrate si risolvono da soli.
- ``register_relation_provider(chiave_entità, fn)``: ``fn(obj, user) -> [gruppo]`` aggiunge gruppi al tab Relazioni
  (stessa forma dei gruppi di ``GET …/relations/``), per le relazioni strutturali che non sono ``Connection``.
"""

from __future__ import annotations

from collections.abc import Callable

from .registry import get_spec

_ORIGINS: dict[str, Callable] = {}
_PROVIDERS: dict[str, list[Callable]] = {}


def register_origin(type_key: str, resolver: Callable):
    _ORIGINS[type_key] = resolver


def resolve_origin(type_key: str, obj_id) -> dict | None:
    if type_key in _ORIGINS:
        return _ORIGINS[type_key](obj_id)
    spec = get_spec(type_key)
    if spec is None:
        return None
    o = spec.model.objects.filter(pk=obj_id).first()
    if o is None:
        return None
    return {
        "label": o.name,
        "code": spec.code(o.incremental_id),
        "path": spec.path,
        "incremental_id": o.incremental_id,
    }


def is_known_origin_type(type_key: str) -> bool:
    return type_key in _ORIGINS or get_spec(type_key) is not None


def register_relation_provider(entity_key: str, fn: Callable):
    _PROVIDERS.setdefault(entity_key, []).append(fn)


def extra_relations(entity_key: str, obj, user) -> list[dict]:
    out: list[dict] = []
    for fn in _PROVIDERS.get(entity_key, ()):
        out.extend(fn(obj, user))
    return out
