"""Campi derivati dell'Inventario, ricalcolati con gli hook del motore.

- criticità BIA dei sistemi (da processi collegati con ``system-process``);
- abbinamento Persona ↔ utente GRaCe per email.
"""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.catalogs import queries
from apps.catalogs.signals import catalog_changed
from apps.entities import hooks, services
from apps.entities.models import Connection, ConnectionDefinition, Revision
from apps.entities.registry import get_spec

from .calculations import compute_system_criticality

LINK = "system-process"


def _processes_of(system_ids) -> dict:
    d = ConnectionDefinition.objects.filter(name=LINK).first()
    out: dict = {sid: [] for sid in system_ids}
    if d is None:
        return out
    for c in Connection.objects.filter(definition=d, from_id__in=list(system_ids)):
        out[c.from_id].append(c.to_id)
    return out


def official_bia_exists() -> bool:
    """Esiste almeno una campagna BIA chiusa (le attività portano la sua origine in ``bia_source``)?
    Da quel momento la criticità dei sistemi non usa più il massimo provvisorio delle criticità dei processi."""
    spec = get_spec("process")
    return spec is not None and spec.model.objects.exclude(bia_source={}).exists()


def recompute_systems(system_ids) -> int:
    """Ricalcola la criticità dei sistemi indicati. Ritorna quanti sono cambiati."""
    sys_spec, proc_spec = get_spec("system"), get_spec("process")
    if sys_spec is None or proc_spec is None:
        return 0
    ids = list(system_ids)
    if not ids:
        return 0
    order = [i.code for i in queries.items("bia_scale", active_only=False)]
    official = official_bia_exists()
    by_system = _processes_of(ids)
    levels = {
        p.pk: p.bia_criticality
        for p in proc_spec.model.objects.filter(pk__in={p for ps in by_system.values() for p in ps})
    }
    changed = 0
    for system in sys_spec.model.objects.filter(pk__in=ids):
        if official and system.bia_criticality_source == "bia":
            continue  # valore ufficiale della campagna BIA: cambia solo alla chiusura della prossima (§12.6)
        value, source = compute_system_criticality(
            [] if official else [levels.get(p) for p in by_system.get(system.pk, [])],
            order,
            system.bia_criticality_manual,
        )
        if (system.bia_criticality or None, system.bia_criticality_source or None) == (
            value,
            source,
        ):
            continue
        services.set_computed(
            sys_spec,
            system,
            {"bia_criticality": value, "bia_criticality_source": source},
            note="bia",
        )
        changed += 1
    return changed


@hooks.on_connection(LINK)
def _on_link_change(name, from_ids, to_ids):
    recompute_systems(from_ids)


@hooks.on_write("process")
def _on_process_write(spec, obj, user, event):
    if event in ("create", "update"):
        recompute_systems(_systems_of_process(obj.pk))


@hooks.on_write("system")
def _on_system_write(spec, obj, user, event):
    if event in ("create", "update"):
        recompute_systems([obj.pk])


def _systems_of_process(process_id) -> list:
    d = ConnectionDefinition.objects.filter(name=LINK).first()
    if d is None:
        return []
    return list(
        Connection.objects.filter(definition=d, to_id=process_id).values_list("from_id", flat=True)
    )


@receiver(catalog_changed)
def _on_scale_change(sender, catalog, **kwargs):
    if catalog == "bia_scale":
        sys_spec = get_spec("system")
        if sys_spec is not None:
            recompute_systems(sys_spec.model.objects.values_list("pk", flat=True))


# --- Persona ↔ utente ----------------------------------------------------------------------
def link_person_to_user(person) -> bool:
    """Abbina la persona all'utente attivo con la stessa email, se non ha già un utente. Ritorna True se abbinata."""
    spec = get_spec("person")
    if spec is None or person.user_id or not person.email:
        return False
    user = (
        get_user_model().objects.filter(email__iexact=person.email.strip(), is_active=True).first()
    )
    if user is None:
        return False
    services.set_computed(spec, person, {"user": str(user.pk)}, note="email-match")
    return True


@hooks.on_write("person")
def _on_person_write(spec, obj, user, event):
    """Abbina alla creazione e quando cambia l'email; non rimette un utente che qualcuno ha appena scollegato."""
    if event == "create":
        link_person_to_user(obj)
    elif event == "update":
        rev = (
            Revision.objects.filter(entity_type="person", entity_id=obj.pk)
            .order_by("-version")
            .first()
        )
        if rev and "fields.email" in rev.changes and "fields.user" not in rev.changes:
            link_person_to_user(obj)


@receiver(post_save, sender=get_user_model())
def _on_user_saved(sender, instance, created=False, **kwargs):
    """Solo alla creazione dell'utente: i salvataggi successivi (es. ultimo accesso) non devono ri-abbinare."""
    spec = get_spec("person")
    if spec is None or not created or not instance.is_active or not instance.email:
        return
    for person in spec.model.objects.filter(email__iexact=instance.email, user__isnull=True):
        link_person_to_user(person)
