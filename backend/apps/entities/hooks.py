"""Hook post-scrittura: permettono ai moduli di ricalcolare campi derivati senza accoppiarsi al motore.

- ``@on_write("process")`` → ``fn(spec, obj, user, event)``, event ∈ create|update|delete|transition
- ``@on_connection("system-process")`` → ``fn(definition_name, from_ids, to_ids)`` (insiemi di UUID coinvolti)
Gli hook girano nella stessa transazione della scrittura.
"""

from __future__ import annotations

from collections import defaultdict

_WRITE: dict[str, list] = defaultdict(list)
_CONN: dict[str, list] = defaultdict(list)


def on_write(entity_key: str):
    def deco(fn):
        _WRITE[entity_key].append(fn)
        return fn

    return deco


def on_connection(definition_name: str):
    def deco(fn):
        _CONN[definition_name].append(fn)
        return fn

    return deco


def emit_write(spec, obj, user, event: str):
    for fn in list(_WRITE.get(spec.key, ())):
        fn(spec, obj, user, event)


def emit_connection(definition_name: str, from_ids: set, to_ids: set):
    for fn in list(_CONN.get(definition_name, ())):
        fn(definition_name, from_ids, to_ids)
