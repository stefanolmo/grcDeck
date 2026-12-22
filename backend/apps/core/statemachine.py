"""Registro unico delle macchine a stati (specifica §15).

Ogni entità con un ciclo di vita dichiara qui stati, stato iniziale e transizioni; non ci sono ``if`` sparsi.
Il builder di workflow (Fase 4) leggerà e modificherà queste stesse definizioni.

- ``permission``: azione RBAC richiesta per la transizione (``transition``, oppure ``approve`` per quelle sensibili).
- ``guard(obj, user, note)``: solleva ``ApiError`` se la transizione non è consentita.
- ``effects``: ``fn(obj, user, note)`` eseguite nella stessa transazione, dopo il cambio di stato.
Lo stato vive in un campo di modello ``status`` con ``editable=False``: si cambia solo con ``services.transition``.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace


@dataclass(frozen=True)
class Transition:
    sources: tuple[str, ...]
    to: str
    permission: str = "transition"
    guard: Callable | None = field(default=None, compare=False)
    # prepare(obj, user, note): imposta attributi dell'oggetto *prima* del salvataggio (stessa versione dello stato)
    prepare: Callable | None = field(default=None, compare=False)
    # allow(obj, user) -> bool: chi lo soddisfa può eseguire la transizione anche senza il permesso RBAC `permission`
    # (es. l'approvatore designato di un documento); deve comunque poter vedere l'elemento.
    allow: Callable | None = field(default=None, compare=False)
    effects: tuple[Callable, ...] = field(default=(), compare=False)
    note_required: bool = False
    # facoltativa: il builder di workflow può disattivarla (es. riapertura, sospensione); le altre sono obbligatorie
    optional: bool = False
    # etichetta del pulsante {it, en}: la imposta il builder di workflow
    label: dict | None = field(default=None, compare=False)

    @property
    def key(self) -> str:
        return transition_key(self.sources, self.to)


def transition_key(sources, to: str) -> str:
    return f"{'|'.join(sources)}>{to}"


@dataclass(frozen=True)
class Overlay:
    """Personalizzazione di una transizione fornita dal builder di workflow (``apps.workflows``).

    Si **aggiunge** alla definizione in codice: guard ed effetti in codice restano sempre eseguiti;
    il permesso può solo salire, la nota obbligatoria solo diventare obbligatoria.
    """

    permission: str | None = None
    note_required: bool | None = None
    enabled: bool = True
    guard: Callable | None = None
    allow: Callable | None = None
    effects: tuple[Callable, ...] = ()
    label: dict | None = None


PERMISSION_RANK = {"transition": 1, "approve": 2}

# Transizioni che il builder di workflow può disattivare (riaperture, ritorni indietro, sospensioni): elenco unico e rivedibile.
# Tutte le altre sono obbligatorie: lo scheletro del ciclo di vita resta quello del codice. Chiave = «origini>destinazione».
OPTIONAL_TRANSITIONS: dict[str, frozenset[str]] = {
    "action": frozenset(
        {
            "open|in_progress>suspended",
            "completed>in_progress",
            "verified>in_progress",
            "cancelled>open",
        }
    ),
    "treatment_plan": frozenset({"in_review>draft"}),
    "incident": frozenset({"resolved>in_handling", "closed>in_handling"}),
    "incident_notification": frozenset({"sent|not_due>to_send"}),
    "audit": frozenset({"report>in_progress"}),
    "finding": frozenset({"open>closed", "closed>in_remediation"}),
    "inspection_request": frozenset({"fulfilled>open"}),
    "dpia": frozenset({"dpo_review>draft", "concluded>dpo_review"}),
    "data_breach": frozenset({"not_relevant>detected", "closed>in_evaluation"}),
}


@dataclass(frozen=True)
class Machine:
    entity: str  # chiave di entità
    initial: str
    states: tuple[str, ...]
    transitions: tuple[Transition, ...]
    field: str = "status"
    # stati in cui l'elemento non si modifica (solo transizioni e operazioni interne): 409 ``entity_locked``
    locked_states: tuple[str, ...] = ()

    def available(self, current: str) -> list[Transition]:
        return [t for t in self.transitions if current in t.sources]


_MACHINES: dict[str, Machine] = {}
_EFFECTIVE: dict[str, tuple[float, Machine]] = {}
_PROVIDER: Callable[[], dict[str, dict[str, Overlay]]] | None = None
CACHE_SECONDS = (
    5.0  # le modifiche del builder valgono subito nel processo che le salva, entro 5 s negli altri
)


def set_overlay_provider(fn: Callable[[], dict[str, dict[str, Overlay]]] | None) -> None:
    """Registra la funzione che restituisce le personalizzazioni {entità: {chiave transizione: Overlay}}."""
    global _PROVIDER
    _PROVIDER = fn
    invalidate()


def invalidate() -> None:
    _EFFECTIVE.clear()


def register_machine(m: Machine) -> Machine:
    if m.initial not in m.states:
        raise ValueError(f"{m.entity}: stato iniziale sconosciuto")
    for t in m.transitions:
        if t.to not in m.states or any(s not in m.states for s in t.sources):
            raise ValueError(f"{m.entity}: transizione verso/da stato sconosciuto")
    if len({t.key for t in m.transitions}) != len(m.transitions):
        raise ValueError(f"{m.entity}: transizione duplicata")
    if any(s not in m.states for s in m.locked_states):
        raise ValueError(f"{m.entity}: stato bloccato sconosciuto")
    optional = OPTIONAL_TRANSITIONS.get(m.entity, frozenset())
    m = replace(m, transitions=tuple(replace(t, optional=t.key in optional) for t in m.transitions))
    _MACHINES[m.entity] = m
    invalidate()
    return m


def get_base_machine(entity_key: str) -> Machine | None:
    """La macchina come dichiarata in codice, senza personalizzazioni."""
    return _MACHINES.get(entity_key)


def base_machines() -> list[Machine]:
    return list(_MACHINES.values())


def _chain(first: Callable | None, second: Callable | None) -> Callable | None:
    if first is None or second is None:
        return first or second

    def both(*args):
        first(*args)
        second(*args)

    return both


def _either(first: Callable | None, second: Callable | None) -> Callable | None:
    if first is None or second is None:
        return first or second
    return lambda *args: bool(first(*args)) or bool(second(*args))


def apply_overlays(m: Machine, overlays: dict[str, Overlay]) -> Machine:
    out = []
    for t in m.transitions:
        o = overlays.get(t.key)
        if o is None:
            out.append(t)
            continue
        if not o.enabled:
            if t.optional:  # una transizione obbligatoria non si disattiva mai
                continue
            out.append(t)
            continue
        perm = t.permission
        if o.permission and PERMISSION_RANK.get(o.permission, 0) > PERMISSION_RANK.get(perm, 0):
            perm = o.permission
        out.append(
            replace(
                t,
                permission=perm,
                note_required=t.note_required or bool(o.note_required),
                guard=_chain(t.guard, o.guard),
                allow=_either(t.allow, o.allow),
                effects=(*t.effects, *o.effects),
                label=o.label or t.label,
            )
        )
    return replace(m, transitions=tuple(out))


def get_machine(entity_key: str) -> Machine | None:
    """La macchina *effettiva*: definizione in codice + personalizzazioni del builder (se presenti)."""
    base = _MACHINES.get(entity_key)
    if base is None or _PROVIDER is None:
        return base
    hit = _EFFECTIVE.get(entity_key)
    now = time.monotonic()
    if hit and hit[0] > now:
        return hit[1]
    try:
        overlays = _PROVIDER()
    except Exception:  # noqa: BLE001 — tabella non ancora migrata o accesso al DB non consentito: vale il codice
        return base
    for key in _MACHINES:  # una sola lettura per tutte le entità
        mach = apply_overlays(_MACHINES[key], overlays.get(key, {}))
        _EFFECTIVE[key] = (now + CACHE_SECONDS, mach)
    return _EFFECTIVE[entity_key][1]


def all_machines() -> list[Machine]:
    return [m for k in _MACHINES if (m := get_machine(k)) is not None]
