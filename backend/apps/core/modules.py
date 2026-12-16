"""Registro dei moduli (sezioni) dell'applicazione.

Ogni sezione funzionale è una app Django in ``apps/<key>``. Il registro dice
quali sezioni esistono e in che ordine appaiono. La visibilità dipende dai permessi
dell'utente (vedi ``apps.accounts.rbac``). Le sezioni si possono spegnere con la variabile ``GRC_DISABLED_MODULES``.

Per aggiungere un modulo: creare ``apps/<key>/`` con un ``AppConfig`` e (opzionale)
``urls.py``; aggiungere una ``ModuleSpec`` qui sotto.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModuleSpec:
    key: str
    icon: str  # nome icona usato dal frontend
    admin_only: bool = False  # sezione riservata agli amministratori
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
    ModuleSpec("workflows", "workflow", group="operations"),
    ModuleSpec("administration", "settings", admin_only=True, group="system"),
)

MODULE_KEYS = tuple(m.key for m in MODULES)
# Moduli senza risorse di permesso proprie (sempre visibili / solo admin).
NON_RESOURCE_MODULES = {"dashboard", "administration"}
