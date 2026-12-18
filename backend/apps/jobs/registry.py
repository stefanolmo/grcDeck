"""Registro dei job e delle pianificazioni di default.

    @job("send_email")
    def send_email(payload): ...

    register_schedule("notifications.digest", "notifications.digest", every_seconds=3600)
Le pianificazioni di default si creano se mancano (post_migrate) e poi si gestiscono dal database.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import time

_HANDLERS: dict[str, Callable] = {}
_DEFAULT_SCHEDULES: list[ScheduleDef] = []


class PermanentJobError(Exception):
    """Errore non ritentabile (es. configurazione mancante): il job passa subito a «failed»."""


@dataclass(frozen=True)
class ScheduleDef:
    key: str
    kind: str
    every_seconds: int | None = None
    at_time: time | None = None
    weekday: int | None = None
    payload: dict | None = None


def job(kind: str):
    def deco(fn):
        _HANDLERS[kind] = fn
        return fn

    return deco


def handler_for(kind: str) -> Callable | None:
    return _HANDLERS.get(kind)


def register_schedule(key, kind, *, every_seconds=None, at_time=None, weekday=None, payload=None):
    _DEFAULT_SCHEDULES.append(ScheduleDef(key, kind, every_seconds, at_time, weekday, payload))


def default_schedules() -> list[ScheduleDef]:
    return list(_DEFAULT_SCHEDULES)
