"""Registro dei moduli (sezioni) dell'applicazione.

Ogni sezione funzionale è una app Django in ``apps/<key>``. Il registro dice
quali sezioni esistono, in che ordine appaiono e quale ruolo minimo serve per
accedervi. Le sezioni si possono spegnere con la variabile ``GRC_DISABLED_MODULES``.

Per aggiungere un modulo: creare ``apps/<key>/`` con un ``AppConfig`` e (opzionale)
``urls.py``; aggiungere una ``ModuleSpec`` qui sotto.
"""

from __future__ import annotations

from dataclasses import dataclass

# Ordine crescente di privilegio.
ROLE_ORDER = ("viewer", "contributor", "manager", "admin")


@dataclass(frozen=True)
class ModuleSpec:
    key: str
    icon: str  # nome icona usato dal frontend
    min_role: str = "viewer"
    group: str = "grc"  # grc | operations | system


MODULES: tuple[ModuleSpec, ...] = (
    ModuleSpec("dashboard", "layout-dashboard", group="grc"),
    ModuleSpec("risk", "alert-triangle"),
    ModuleSpec("compliance", "shield-check"),  # controlli e framework
    ModuleSpec("policies", "file-text"),
    ModuleSpec("tasks", "list-checks"),
    ModuleSpec("suppliers", "truck"),
    ModuleSpec("incidents", "flame"),
    ModuleSpec("inventory", "server"),  # asset, sistemi, processi, funzioni
    ModuleSpec("audit", "clipboard-check", group="operations"),
    ModuleSpec("bcm", "life-buoy", group="operations"),
    ModuleSpec("privacy", "lock", group="operations"),
    ModuleSpec("workflows", "workflow", min_role="manager", group="operations"),
    ModuleSpec("administration", "settings", min_role="admin", group="system"),
)

MODULE_KEYS = tuple(m.key for m in MODULES)


def role_at_least(role: str, minimum: str) -> bool:
    try:
        return ROLE_ORDER.index(role) >= ROLE_ORDER.index(minimum)
    except ValueError:
        return False
