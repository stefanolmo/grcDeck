"""Permessi granulari: ruolo → (risorsa → azioni).

Una *risorsa* è un tipo di entità (``asset``, ``risk``…) oppure, per le sezioni che non hanno ancora
entità, la chiave del modulo (``risk``). Le azioni sono view/create/edit/delete.

- I 4 ruoli di sistema hanno permessi di default calcolati qui; l'admin può sovrascriverli per
  risorsa (righe ``RolePermission``). Le nuove entità ereditano i default senza migrazioni.
- I ruoli personalizzati non hanno default: valgono solo le righe esplicite.
- ``admin`` ha sempre tutto e non è modificabile.
"""

from __future__ import annotations

ACTIONS = ("view", "create", "edit", "delete")
SYSTEM_ROLES = ("viewer", "contributor", "manager", "admin")
# Risorse che i ruoli bassi non vedono di default.
RESTRICTED = {"workflows"}


def default_actions(role_key: str, resource: str) -> set[str] | None:
    """Default dei ruoli di sistema; None per i ruoli personalizzati."""
    if role_key == "admin" or role_key == "manager":
        return set(ACTIONS)
    if role_key == "viewer":
        return set() if resource in RESTRICTED else {"view"}
    if role_key == "contributor":
        return set() if resource in RESTRICTED else {"view", "create", "edit"}
    return None


def matrix_resources() -> list[str]:
    """Risorse che compaiono nella matrice dei permessi (entità + moduli senza entità)."""
    from apps.core.modules import MODULES, NON_RESOURCE_MODULES
    from apps.entities.registry import all_specs

    specs = all_specs()
    with_entities = {s.module for s in specs}
    modules = [
        m.key for m in MODULES if m.key not in NON_RESOURCE_MODULES and m.key not in with_entities
    ]
    return [*modules, *(s.key for s in specs)]


def load_rows(role_key: str) -> dict[str, set[str]]:
    from apps.accounts.models import RolePermission

    return {
        r.resource: set(r.actions) & set(ACTIONS)
        for r in RolePermission.objects.filter(role_id=role_key)
    }


def resolve(role_key: str, rows: dict[str, set[str]] | None = None) -> dict[str, set[str]]:
    """Permessi effettivi per ogni risorsa della matrice."""
    rows = load_rows(role_key) if rows is None else rows
    out = {}
    for res in matrix_resources():
        if role_key == "admin":
            out[res] = set(ACTIONS)
        elif res in rows:
            out[res] = rows[res]
        else:
            out[res] = default_actions(role_key, res) or set()
    return out


def user_can(user, resource: str, action: str) -> bool:
    if not user.is_authenticated or not user.is_active:
        return False
    if user.is_admin:
        return True
    rows = getattr(user, "_perm_rows", None)
    if rows is None:
        rows = user._perm_rows = load_rows(user.role)
    if resource in rows:
        return action in rows[resource]
    return action in (default_actions(user.role, resource) or set())


def module_visible(user, spec) -> bool:
    """Una sezione è visibile se l'utente può *vedere* almeno una sua risorsa."""
    from apps.entities.registry import specs_for_module

    if spec.key == "dashboard":
        return True
    if spec.admin_only:
        return user.is_admin
    if user.is_admin:
        return True
    resources = [s.key for s in specs_for_module(spec.key)] or [spec.key]
    return any(user_can(user, r, "view") for r in resources)
