"""Lettura/scrittura delle connections di un'entità.

Chiave nel payload: ``<name>`` per il lato 'from'; ``<name>`` anche per il lato 'to' se i due tipi
differiscono; ``<name>__rev`` per il lato 'to' quando from==to (es. padre/figli).
"""

from __future__ import annotations

from dataclasses import dataclass

from django.db.models import Q

from apps.core.exceptions import ApiError

from . import hooks
from .models import Connection, ConnectionDefinition
from .registry import get_spec

REV = "__rev"


@dataclass(frozen=True)
class Link:
    key: str  # chiave nel payload
    definition: ConnectionDefinition
    forward: bool  # True: l'entità è il lato 'from'
    target: str  # tipo dell'altro lato

    @property
    def labels(self) -> dict:
        return self.definition.forward_labels if self.forward else self.definition.reverse_labels


def links_for(entity_key: str) -> list[Link]:
    out = []
    qs = ConnectionDefinition.objects.filter(is_active=True).filter(
        Q(from_type=entity_key) | Q(to_type=entity_key)
    )
    for d in qs:
        if d.from_type == entity_key:
            out.append(Link(d.name, d, True, d.to_type))
        if d.to_type == entity_key:
            key = d.name + REV if d.self_typed else d.name
            out.append(Link(key, d, False, d.from_type))
    return out


def read_many(entity_key: str, ids: list) -> dict:
    """{entity_id: {key: [ids]}} per un insieme di entità, in 2 query."""
    links = links_for(entity_key)
    result = {i: {link.key: [] for link in links} for i in ids}
    if not links or not ids:
        return result
    by_def = {link.definition.pk: [] for link in links}
    for link in links:
        by_def[link.definition.pk].append(link)
    rows = Connection.objects.filter(definition_id__in=by_def.keys()).filter(
        Q(from_type=entity_key, from_id__in=ids) | Q(to_type=entity_key, to_id__in=ids)
    )
    for c in rows:
        for link in by_def[c.definition_id]:
            if link.forward and c.from_type == entity_key and c.from_id in result:
                result[c.from_id][link.key].append(str(c.to_id))
            if not link.forward and c.to_type == entity_key and c.to_id in result:
                result[c.to_id][link.key].append(str(c.from_id))
    return result


def read_one(entity_key: str, entity_id) -> dict:
    return read_many(entity_key, [entity_id])[entity_id]


def _descendants(definition, start_ids: set) -> set:
    """Tutti i discendenti (via 'from→to') dei nodi dati, per il controllo cicli."""
    seen, frontier = set(), set(start_ids)
    while frontier:
        nxt = set(
            Connection.objects.filter(definition=definition, from_id__in=frontier).values_list(
                "to_id", flat=True
            )
        )
        frontier = nxt - seen
        seen |= nxt
    return seen


def apply(entity_key: str, entity_id, payload: dict) -> list[str]:
    """Sostituisce gli insiemi indicati. Ritorna le chiavi effettivamente modificate."""
    if not payload:
        return []
    by_key = {link.key: link for link in links_for(entity_key)}
    changed = []
    for key, raw_ids in payload.items():
        link = by_key.get(key)
        if link is None:
            raise ApiError("unknown_connection", 400, field=key)
        if not isinstance(raw_ids, list):
            raise ApiError("invalid_connection_value", 400, field=key)
        new = _validate_targets(link, raw_ids, entity_id, key)
        d = link.definition
        if link.forward:
            current_qs = Connection.objects.filter(definition=d, from_id=entity_id)
            current = {c.to_id for c in current_qs}
        else:
            current_qs = Connection.objects.filter(definition=d, to_id=entity_id)
            current = {c.from_id for c in current_qs}
        if new == current:
            continue
        if d.hierarchical:
            _check_cycles(link, entity_id, new, key)
        remove, add = current - new, new - current
        if remove:
            field = "to_id" if link.forward else "from_id"
            current_qs.filter(**{f"{field}__in": remove}).delete()
        Connection.objects.bulk_create(
            [
                Connection(
                    definition=d,
                    from_type=d.from_type,
                    to_type=d.to_type,
                    from_id=entity_id if link.forward else other,
                    to_id=other if link.forward else entity_id,
                )
                for other in add
            ]
        )
        changed.append(key)
        affected = remove | add
        hooks.emit_connection(
            d.name,
            {entity_id} if link.forward else affected,
            affected if link.forward else {entity_id},
        )
    return changed


def _validate_targets(link: Link, raw_ids, entity_id, key) -> set:
    import uuid

    ids = set()
    for r in raw_ids:
        try:
            ids.add(uuid.UUID(str(r)))
        except ValueError as exc:
            raise ApiError("invalid_connection_value", 400, field=key) from exc
    if link.definition.self_typed and entity_id in ids:
        raise ApiError("connection_self", 400, field=key)
    spec = get_spec(link.target)
    if spec is None or spec.model.objects.filter(pk__in=ids).count() != len(ids):
        raise ApiError("unknown_connection_target", 400, field=key)
    return ids


def _check_cycles(link: Link, entity_id, new: set, key: str):
    # Figli nuovi (forward) o padri nuovi (reverse): vietato se creano un anello.
    if link.forward:
        bad = any(entity_id in _descendants(link.definition, {c}) for c in new)
    else:
        bad = bool(new & _descendants(link.definition, {entity_id}))
    if bad:
        raise ApiError("connection_cycle", 400, field=key)


def remove_all(entity_key: str, entity_id):
    events: dict[str, tuple[set, set]] = {}
    for c in Connection.objects.filter(from_type=entity_key, from_id=entity_id).select_related(
        "definition"
    ):
        f, t = events.setdefault(c.definition.name, (set(), set()))
        f.add(c.from_id), t.add(c.to_id)
    for c in Connection.objects.filter(to_type=entity_key, to_id=entity_id).select_related(
        "definition"
    ):
        f, t = events.setdefault(c.definition.name, (set(), set()))
        f.add(c.from_id), t.add(c.to_id)
    Connection.objects.filter(from_type=entity_key, from_id=entity_id).delete()
    Connection.objects.filter(to_type=entity_key, to_id=entity_id).delete()
    for name, (f, t) in events.items():
        hooks.emit_connection(name, f, t)
