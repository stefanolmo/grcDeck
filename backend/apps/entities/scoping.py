"""Ambito dei dati (specifica §17): tutti | della mia articolazione | assegnati a me.

L'articolazione dell'utente si ricava da Utente → Persona (``Person.user``) → Organizzazione
(collegamento ``person-organization``), includendo le unità subordinate (``organization-children``).
Un'entità senza ``unit_connection``/``unit_self`` non ha un'articolazione: con ambito «unit» si comporta
come «tutti» (la matrice dei permessi lo segnala).
"""

from __future__ import annotations

from django.db.models import Q

from apps.accounts import rbac

from .models import Connection, ConnectionDefinition
from .registry import EntitySpec, get_spec


def _descendants(org_ids: set) -> set:
    d = ConnectionDefinition.objects.filter(name="organization-children").first()
    if d is None or not org_ids:
        return set(org_ids)
    seen, frontier = set(org_ids), set(org_ids)
    while frontier:
        nxt = set(
            Connection.objects.filter(definition=d, from_id__in=frontier).values_list(
                "to_id", flat=True
            )
        )
        frontier = nxt - seen
        seen |= nxt
    return seen


def user_unit_ids(user) -> set:
    """UUID delle organizzazioni (con le subordinate) a cui appartiene l'utente."""
    cached = getattr(user, "_unit_ids", None)
    if cached is not None:
        return cached
    ids: set = set()
    person, org = get_spec("person"), get_spec("organization")
    d = ConnectionDefinition.objects.filter(name="person-organization").first()
    if person and org and d:
        pids = list(person.model.objects.filter(user=user).values_list("pk", flat=True))
        ids = set(
            Connection.objects.filter(definition=d, from_id__in=pids).values_list(
                "to_id", flat=True
            )
        )
    user._unit_ids = _descendants(ids)
    return user._unit_ids


def _unit_members(spec: EntitySpec, unit_ids: set):
    """Q sugli elementi di ``spec`` che appartengono alle articolazioni date."""
    if spec.unit_self:
        return Q(pk__in=unit_ids)
    d = ConnectionDefinition.objects.filter(name=spec.unit_connection).first()
    if d is None:
        return Q(pk__in=[])
    if d.from_type == spec.key:
        ids = Connection.objects.filter(definition=d, to_id__in=unit_ids).values("from_id")
    else:
        ids = Connection.objects.filter(definition=d, from_id__in=unit_ids).values("to_id")
    return Q(pk__in=ids)


def restrict(qs, spec: EntitySpec, user, action: str = "view"):
    """Limita il queryset all'ambito consentito all'utente per l'azione (view|edit)."""
    scope = rbac.user_scope(user, spec.key, action)
    if scope == "assigned":
        cond = Q(responsible_users=user)
        for name in spec.assigned_fields:
            cond |= Q(**{f"{name}_id": user.pk})
        return qs.filter(cond).distinct()
    if scope == "unit" and (spec.unit_connection or spec.unit_self):
        return qs.filter(_unit_members(spec, user_unit_ids(user)))
    return qs


def in_scope(obj, spec: EntitySpec, user, action: str = "edit") -> bool:
    return restrict(spec.model.objects.filter(pk=obj.pk), spec, user, action).exists()
