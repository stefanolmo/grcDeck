"""Tipi di evento notificabili (specifica §16). I moduli ne registrano di nuovi con ``register_kind``.

``mandatory``: l'utente non può disattivarli (notifiche di incidenti, escalation).
``default_email``: ``immediate`` (email subito) | ``digest`` (nel riepilogo) | ``none``.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Kind:
    key: str
    mandatory: bool = False
    default_email: str = "digest"
    admin_only: bool = (
        False  # destinato agli amministratori (non compare tra le preferenze degli altri)
    )


_KINDS: dict[str, Kind] = {}


def register_kind(kind: Kind):
    _KINDS[kind.key] = kind
    return kind


def get_kind(key: str) -> Kind | None:
    return _KINDS.get(key)


def all_kinds() -> list[Kind]:
    return list(_KINDS.values())


for _k in (
    Kind("assignment", default_email="immediate"),
    Kind("due_soon", default_email="digest"),
    Kind("overdue", default_email="immediate"),
    Kind("approval_requested", default_email="immediate"),
    Kind("acknowledgement_requested", default_email="immediate"),
    Kind("state_change", default_email="digest"),
    Kind("requirement_proposal", default_email="digest"),
    Kind("incident_deadline", mandatory=True, default_email="immediate"),
    Kind("incident_imported", mandatory=True, default_email="immediate"),
    Kind("escalation", mandatory=True, default_email="immediate"),
    Kind("glpi_sync_failed", mandatory=True, default_email="immediate", admin_only=True),
    Kind("system_test", mandatory=True, default_email="none"),
):
    register_kind(_k)
