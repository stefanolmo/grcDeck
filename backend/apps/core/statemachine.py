"""Registro unico delle macchine a stati (specifica §15).

Ogni entità con un ciclo di vita dichiara qui stati, stato iniziale e transizioni; non ci sono ``if`` sparsi.
Il builder di workflow (Fase 4) leggerà e modificherà queste stesse definizioni.

- ``permission``: azione RBAC richiesta per la transizione (``transition``, oppure ``approve`` per quelle sensibili).
- ``guard(obj, user, note)``: solleva ``ApiError`` se la transizione non è consentita.
- ``effects``: ``fn(obj, user, note)`` eseguite nella stessa transazione, dopo il cambio di stato.
Lo stato vive in un campo di modello ``status`` con ``editable=False``: si cambia solo con ``services.transition``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Transition:
    sources: tuple[str, ...]
    to: str
    permission: str = "transition"
    guard: Callable | None = field(default=None, compare=False)
    effects: tuple[Callable, ...] = field(default=(), compare=False)
    note_required: bool = False


@dataclass(frozen=True)
class Machine:
    entity: str  # chiave di entità
    initial: str
    states: tuple[str, ...]
    transitions: tuple[Transition, ...]
    field: str = "status"

    def available(self, current: str) -> list[Transition]:
        return [t for t in self.transitions if current in t.sources]


_MACHINES: dict[str, Machine] = {}


def register_machine(m: Machine) -> Machine:
    if m.initial not in m.states:
        raise ValueError(f"{m.entity}: stato iniziale sconosciuto")
    for t in m.transitions:
        if t.to not in m.states or any(s not in m.states for s in t.sources):
            raise ValueError(f"{m.entity}: transizione verso/da stato sconosciuto")
    _MACHINES[m.entity] = m
    return m


def get_machine(entity_key: str) -> Machine | None:
    return _MACHINES.get(entity_key)


def all_machines() -> list[Machine]:
    return list(_MACHINES.values())
