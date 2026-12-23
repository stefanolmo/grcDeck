"""Hook post-scrittura: permettono ai moduli di ricalcolare campi derivati senza accoppiarsi al motore.

- ``@on_write("process")`` → ``fn(spec, obj, user, event)``, event ∈ create|update|delete|transition
- ``@on_connection("system-process")`` → ``fn(definition_name, from_ids, to_ids)`` (insiemi di UUID coinvolti)
Gli hook girano nella stessa transazione della scrittura.
"""

from __future__ import annotations

import contextlib
import contextvars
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


_BEFORE: dict[str, list] = defaultdict(list)

_IMPORTING: contextvars.ContextVar[bool] = contextvars.ContextVar("grc_importing", default=False)


@contextlib.contextmanager
def importing():
    """Durante un import massivo alcune validazioni «interattive» (es. i criteri delle qualificazioni) si ammorbidiscono:
    il file non può portare tutti i dettagli, che si completano poi dall'interfaccia."""
    token = _IMPORTING.set(True)
    try:
        yield
    finally:
        _IMPORTING.reset(token)


def is_importing() -> bool:
    return _IMPORTING.get()


def before_save(entity_key: str):
    """``@before_save("requirement")`` → ``fn(obj, user, event)`` (event create|update) prima del salvataggio:
    deriva campi dell'oggetto (finiscono nella stessa versione/revisione) o rifiuta con ``ApiError``."""

    def deco(fn):
        _BEFORE[entity_key].append(fn)
        return fn

    return deco


def run_before_save(spec, obj, user, event: str):
    for fn in list(_BEFORE.get(spec.key, ())):
        fn(obj, user, event)


_BEFORE_DELETE: dict[str, list] = defaultdict(list)


def before_delete(entity_key: str):
    """``@before_delete("risk_assessment")`` → ``fn(obj, user)``: può rifiutare la cancellazione con ``ApiError``."""

    def deco(fn):
        _BEFORE_DELETE[entity_key].append(fn)
        return fn

    return deco


def run_before_delete(spec, obj, user):
    for fn in list(_BEFORE_DELETE.get(spec.key, ())):
        fn(obj, user)


def emit_write(spec, obj, user, event: str):
    for fn in list(_WRITE.get(spec.key, ())):
        fn(spec, obj, user, event)


_DEFER: list[list] = []  # pila di code: durante una scrittura i cambi di collegamento si accodano


def begin_defer():
    """Da chiamare all'inizio di una scrittura di entità: gli hook dei collegamenti si rimandano a dopo il salvataggio
    dell'entità (altrimenti un hook che scrive sull'entità stessa la troverebbe «vecchia» e la sovrascriverebbe)."""
    _DEFER.append([])


def end_defer() -> list:
    return _DEFER.pop()


def flush(events: list):
    for name, from_ids, to_ids in events:
        _emit(name, from_ids, to_ids)


def _emit(definition_name: str, from_ids: set, to_ids: set):
    for fn in list(_CONN.get(definition_name, ())):
        fn(definition_name, from_ids, to_ids)


def emit_connection(definition_name: str, from_ids: set, to_ids: set):
    if _DEFER:
        _DEFER[-1].append((definition_name, from_ids, to_ids))
    else:
        _emit(definition_name, from_ids, to_ids)
