"""Permessi granulari: ruolo → (risorsa → azioni).

Una *risorsa* è un tipo di entità (``asset``, ``risk``…) oppure, per le sezioni che non hanno ancora
entità, la chiave del modulo (``risk``). Le azioni sono view/create/edit/delete.

- I 4 ruoli di sistema hanno permessi di default calcolati qui; l'admin può sovrascriverli per
  risorsa (righe ``RolePermission``). Le nuove entità ereditano i default senza migrazioni.
- I ruoli personalizzati non hanno default: valgono solo le righe esplicite.
- ``admin`` ha sempre tutto e non è modificabile.
"""

from __future__ import annotations

ACTIONS = ("view", "create", "edit", "delete", "import", "export", "transition", "approve")
BASE_ACTIONS = ("view", "create", "edit", "delete")
# Ambito dei dati per view/edit: tutti | della mia articolazione | assegnati a me (vedi apps/entities/scoping.py)
SCOPES = ("all", "unit", "assigned")
SCOPED_ACTIONS = ("view", "edit")
SYSTEM_ROLES = ("viewer", "contributor", "manager", "admin")
# Risorse che i ruoli bassi non vedono di default.
RESTRICTED = {"workflows"}


def resource_actions(resource: str) -> tuple[str, ...]:
    """Azioni che hanno senso per una risorsa: transition/approve solo se ha una macchina a stati."""
    from apps.core.statemachine import get_machine

    out = list(BASE_ACTIONS) + ["import", "export"]
    m = get_machine(resource)
    if m is not None:
        out.append("transition")
        if any(t.permission == "approve" for t in m.transitions):
            out.append("approve")
    return tuple(out)


def _module_of(resource: str) -> str:
    from apps.entities.registry import get_spec

    spec = get_spec(resource)
    return spec.module if spec else resource


# Ruoli seed della specifica §17: default nel codice (le nuove risorse li ereditano senza migrazioni);
# l'admin li modifica con righe RolePermission, come per ogni ruolo. Regola: (selettore, azioni, ambito).
# Selettore: "*" tutto | "mod:<modulo>" | chiave di risorsa.
_RW = {"view", "create", "edit", "transition", "export"}
_RWI = _RW | {"import"}
SEED_RULES: dict[str, list[tuple[str, set[str], dict]]] = {
    "ciso": [("*", _RWI | {"approve"}, {})],
    "risk_analyst": [
        ("mod:inventory", _RWI, {}),
        ("mod:risk", _RWI, {}),
        ("mod:compliance", _RWI, {}),
        ("mod:tasks", _RWI, {}),
        ("mod:suppliers", _RWI, {}),
        ("mod:incidents", _RWI, {}),
        ("mod:bcm", _RWI, {}),
        ("*", {"view", "export"}, {}),
    ],
    "dpo": [
        ("mod:privacy", _RWI | {"approve"}, {}),
        ("*", {"view", "export"}, {}),
    ],
    "owner": [
        ("action", {"view", "edit", "transition", "export"}, {"edit": "unit"}),
        # il responsabile d'area compila e convalida le schede BIA della propria articolazione (§12.4)
        ("bia_record", {"view", "edit", "transition", "export"}, {"edit": "unit"}),
        ("requirement_status", {"view", "edit", "export"}, {"edit": "unit"}),
        ("*", {"view", "export"}, {}),
    ],
    "tech_referent": [
        ("contract", {"view"}, {"view": "assigned"}),
        (
            "questionnaire_response",
            {"view", "edit", "transition"},
            {"view": "assigned", "edit": "assigned"},
        ),
        (
            "assessment_instance",
            {"view", "edit", "transition"},
            {"view": "assigned", "edit": "assigned"},
        ),
    ],
    "board": [
        ("treatment_plan", {"view", "export"}, {}),
        ("mod:policies", {"view", "export"}, {}),
    ],
    "auditor": [
        ("mod:audit", _RWI, {}),
        ("*", {"view", "export"}, {}),
    ],
}


def _seed_match(selector: str, resource: str) -> bool:
    if selector == "*":
        return True
    if selector.startswith("mod:"):
        return _module_of(resource) == selector[4:]
    return selector == resource


def _seed_actions(role_key: str, resource: str) -> tuple[set[str], dict]:
    """Prima regola che corrisponde alla risorsa (le più specifiche stanno prima)."""
    for selector, actions, scope in SEED_RULES.get(role_key, ()):
        if _seed_match(selector, resource):
            return actions & set(resource_actions(resource)), scope
    return set(), {}


def default_actions(role_key: str, resource: str) -> set[str] | None:
    """Default dei ruoli di sistema e dei ruoli seed; None per i ruoli personalizzati."""
    if role_key == "admin" or role_key == "manager":
        return set(resource_actions(resource))
    if role_key == "viewer":
        return set() if resource in RESTRICTED else {"view"}
    if role_key == "contributor":
        base = {"view", "create", "edit"}
        if "transition" in resource_actions(resource):
            base.add("transition")
        return set() if resource in RESTRICTED else base
    if role_key in SEED_RULES:
        return _seed_actions(role_key, resource)[0]
    return None


def default_scope(role_key: str, resource: str, action: str) -> str:
    if role_key in SEED_RULES:
        return _seed_actions(role_key, resource)[1].get(action, "all")
    return "all"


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


def load_scopes(role_key: str) -> dict[str, dict[str, str]]:
    from apps.accounts.models import RolePermission

    return {
        r.resource: {
            a: s for a, s in (r.scopes or {}).items() if a in SCOPED_ACTIONS and s in SCOPES
        }
        for r in RolePermission.objects.filter(role_id=role_key)
    }


def resolve_scopes(role_key: str) -> dict[str, dict[str, str]]:
    """Ambito effettivo (view/edit) per ogni risorsa: override esplicito, altrimenti default del ruolo."""
    stored = load_scopes(role_key)
    return {
        res: {
            a: stored.get(res, {}).get(a) or default_scope(role_key, res, a) for a in SCOPED_ACTIONS
        }
        for res in matrix_resources()
    }


def user_scope(user, resource: str, action: str) -> str:
    """Ambito dei dati (all/unit/assigned) per l'azione; l'admin vede sempre tutto."""
    if user.is_admin:
        return "all"
    cache = getattr(user, "_scope_rows", None)
    if cache is None:
        cache = user._scope_rows = load_scopes(user.role)
    own = cache.get(resource, {}).get("view" if action == "view" else "edit")
    return own or default_scope(user.role, resource, "view" if action == "view" else "edit")


def resolve(role_key: str, rows: dict[str, set[str]] | None = None) -> dict[str, set[str]]:
    """Permessi effettivi per ogni risorsa della matrice."""
    rows = load_rows(role_key) if rows is None else rows
    out = {}
    for res in matrix_resources():
        if role_key == "admin":
            out[res] = set(resource_actions(res))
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
