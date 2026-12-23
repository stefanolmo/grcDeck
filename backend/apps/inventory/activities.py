"""Attività e servizi (ex Processi, §12.2): gerarchia a 3 livelli calcolata e articolazione responsabile.

- livello, foglia e padre derivano dai collegamenti ``process-children`` (che restano la fonte di verità);
- si vieta più di un padre e una profondità oltre 3 (solo sulle modifiche: i dati storici anomali non bloccano
  le altre scritture, li segnala il report «Coerenza BIA»);
- ``owner_unit`` (articolazione) alimenta ``process-organization``, così l'ambito dati «mia articolazione» funziona come prima.
"""

from __future__ import annotations

from apps.core.exceptions import ApiError
from apps.entities import hooks, services
from apps.entities.models import Connection, ConnectionDefinition
from apps.entities.registry import get_spec

CHILDREN = "process-children"
UNITS = "process-organization"
MAX_DEPTH = 3


def parent_map() -> dict:
    """{figlio: [padri]} dai collegamenti attuali."""
    d = ConnectionDefinition.objects.filter(name=CHILDREN).first()
    out: dict = {}
    if d is None:
        return out
    for c in Connection.objects.filter(definition=d).order_by("from_id"):
        out.setdefault(c.to_id, []).append(c.from_id)
    return out


def depths(parents: dict, order: dict) -> dict:
    """Profondità (1 = radice) di ogni nodo che compare nel grafo; con più padri vale il primo per codice."""
    first = {c: min(ps, key=lambda p: order.get(p, 0)) for c, ps in parents.items()}
    memo: dict = {}

    def depth(n):
        if n in memo:
            return memo[n]
        seen, cur, k = {n}, n, 1
        while cur in first:
            cur = first[cur]
            if cur in seen:
                break
            seen.add(cur)
            k += 1
        memo[n] = k
        return k

    return {n: depth(n) for n in set(first) | {p for ps in parents.values() for p in ps}}


def descendants(parents: dict, roots: set) -> set:
    kids: dict = {}
    for c, ps in parents.items():
        for p in ps:
            kids.setdefault(p, set()).add(c)
    out, stack = set(), list(roots)
    while stack:
        n = stack.pop()
        for k in kids.get(n, ()):
            if k not in out:
                out.add(k)
                stack.append(k)
    return out


def recompute_hierarchy() -> int:
    """Riallinea ``level``, ``is_leaf`` e ``parent`` di tutte le attività. Ritorna quante sono cambiate."""
    spec = get_spec("process")
    if spec is None:
        return 0
    parents = parent_map()
    procs = list(spec.model.objects.all())
    order = {p.pk: p.incremental_id for p in procs}
    dep = depths(parents, order)
    has_children = {p for ps in parents.values() for p in ps}
    changed = 0
    for p in procs:
        first = min(parents[p.pk], key=lambda x: order.get(x, 0)) if p.pk in parents else None
        want = {
            "level": dep.get(p.pk, 1),
            "is_leaf": p.pk not in has_children,
            "parent": str(first) if first and first in order else None,
        }
        if (p.level, p.is_leaf, p.parent_id) == (want["level"], want["is_leaf"], first):
            continue
        services.set_computed(spec, p, want, note="hierarchy")
        changed += 1
    return changed


@hooks.on_connection(CHILDREN)
def _on_children_change(name, from_ids, to_ids):
    parents = parent_map()
    spec = get_spec("process")
    order = dict(spec.model.objects.values_list("pk", "incremental_id"))
    affected = set(to_ids) | descendants(parents, set(to_ids))
    for child in to_ids:
        if len(parents.get(child, [])) > 1:
            raise ApiError("activity_single_parent", 400)
    dep = depths(parents, order)
    if any(dep.get(n, 1) > MAX_DEPTH for n in affected | set(from_ids)):
        raise ApiError("activity_max_depth", 400, max=MAX_DEPTH)
    recompute_hierarchy()


# --- articolazione responsabile ------------------------------------------------------------------------------------------
@hooks.before_save("process")
def _before_process_save(obj, user, event):
    """Memorizza l'articolazione precedente e propone il responsabile (primo responsabile dell'articolazione)."""
    spec = get_spec("process")
    obj._old_owner_unit = (
        spec.model.objects.filter(pk=obj.pk).values_list("owner_unit_id", flat=True).first()
        if event == "update"
        else None
    )
    if obj.owner_unit_id and (obj.owner_unit.custom_fields or {}).get("kind") == "supplier":
        raise ApiError(
            "owner_unit_not_internal", 400
        )  # l'area responsabile è un'articolazione interna, non un fornitore
    if obj.owner_unit_id and not obj.owner_id and event == "create":
        first = obj.owner_unit.responsible_users.order_by("email").first()
        if first is not None:
            obj.owner = first


@hooks.on_write("process")
def _sync_owner_unit(spec, obj, user, event):
    if event not in ("create", "update"):
        return
    d = ConnectionDefinition.objects.filter(name=UNITS).first()
    if d is None:
        return
    old = getattr(obj, "_old_owner_unit", None)
    if old and old != obj.owner_unit_id:
        Connection.objects.filter(definition=d, from_id=obj.pk, to_id=old).delete()
    if obj.owner_unit_id:
        Connection.objects.get_or_create(
            definition=d,
            from_id=obj.pk,
            to_id=obj.owner_unit_id,
            defaults={"from_type": d.from_type, "to_type": d.to_type},
        )
