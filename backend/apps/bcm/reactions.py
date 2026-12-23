"""Reazioni di campagne e schede BIA agli eventi del motore (§12.3, §12.4)."""

from __future__ import annotations

from django.dispatch import receiver
from django.utils import timezone

from apps.catalogs.signals import catalog_changed
from apps.core.exceptions import ApiError
from apps.entities import hooks, services
from apps.entities.models import Connection, ConnectionDefinition, Counter
from apps.entities.registry import get_spec
from apps.inventory import activities

from . import campaigns, continuity, records
from .models import BiaCampaign, BiaRecord, ContinuityPlan, ContinuityTest

UNITS = "bia-record-organization"


# --- campagna ----------------------------------------------------------------------------------------------------------------
@hooks.before_save("bia_campaign")
def _campaign_before_save(obj, user, event):
    old = BiaCampaign.objects.filter(pk=obj.pk).first() if event == "update" else None
    if obj.start_date and obj.due_date and obj.due_date < obj.start_date:
        raise ApiError("bia_dates_invalid", 400)
    if event == "create" or (old is not None and old.year != obj.year):
        if old is not None and old.status != "draft":
            raise ApiError("bia_year_locked", 409)
        n = Counter.next(f"bia:{obj.year}")
        obj.code = f"BIA-{obj.year}" if n == 1 else f"BIA-{obj.year}-{n}"
    obj.name = obj.code


@hooks.before_delete("bia_campaign")
def _campaign_before_delete(obj, user):
    if obj.status not in ("draft", "") or obj.records.exists():
        raise ApiError("bia_campaign_not_deletable", 409)


# --- scheda ------------------------------------------------------------------------------------------------------------------
@hooks.before_save("bia_record")
def _record_before_save(obj, user, event):
    old = BiaRecord.objects.filter(pk=obj.pk).first() if event == "update" else None
    if obj.campaign.status != "in_progress":
        raise ApiError("bia_campaign_not_open", 409)
    if obj.superseded and old is not None and old.superseded:
        raise ApiError("bia_record_superseded", 409)
    if old is not None and old.activity_id != obj.activity_id:
        raise ApiError("bia_record_activity_locked", 409)
    a = obj.activity
    if event == "create":
        if not a.is_leaf:
            raise ApiError("bia_activity_not_leaf", 400)
        obj.owner_unit_id = obj.owner_unit_id or a.owner_unit_id
        obj.owner_id = obj.owner_id or a.owner_id
    obj.name = a.name
    obj.critical_windows = records.clean_windows(obj.critical_windows)
    obj.nis_macro_areas = records.clean_macro_areas(obj.nis_macro_areas)
    if obj.rpo is not None and obj.rpo < 5:
        raise ApiError("invalid_field", 400, field="rpo", reason="out_of_range")
    obj._warnings = records.recompute(obj, old)


@hooks.on_write("bia_record")
def _record_after_write(spec, obj, user, event):
    """Area responsabile → collegamento per l'ambito dati; la prima modifica porta la scheda in compilazione."""
    d = ConnectionDefinition.objects.filter(name=UNITS).first()
    if d is not None:
        Connection.objects.filter(definition=d, from_id=obj.pk).exclude(
            to_id=obj.owner_unit_id
        ).delete()
        if obj.owner_unit_id:
            Connection.objects.get_or_create(
                definition=d,
                from_id=obj.pk,
                to_id=obj.owner_unit_id,
                defaults={"from_type": d.from_type, "to_type": d.to_type},
            )
    if event == "update" and obj.status == "to_fill" and user is not None:
        services.transition(spec, obj, None, "filling", note="auto")


# --- attività ----------------------------------------------------------------------------------------------------------------
@hooks.before_delete("process")
def _activity_before_delete(obj, user):
    if obj.bia_records.exists():
        raise ApiError("activity_has_bia_records", 409)


@hooks.on_write("process")
def _activity_after_write(spec, obj, user, event):
    """Attività nuove o rimesse «attive» durante una campagna entrano nel perimetro; quelle dismesse escono."""
    if event == "create":
        campaigns.ensure_record(obj)
    elif event == "update":
        if obj.status == "dismessa":
            for rec in BiaRecord.objects.filter(activity=obj, campaign__status="in_progress"):
                campaigns.supersede(rec)
        else:
            campaigns.ensure_record(obj)


@hooks.on_connection(activities.CHILDREN)
def _children_changed(name, from_ids, to_ids):
    """Una foglia che diventa nodo ha la scheda solo storica; i figli nuovi ricevono la loro, precompilata dal padre."""
    spec = get_spec("process")
    camp = campaigns.current_campaign()
    if camp is None:
        return
    for p in spec.model.objects.filter(pk__in=set(from_ids) | set(to_ids)):
        p.refresh_from_db()
        if not p.is_leaf:
            for rec in BiaRecord.objects.filter(campaign=camp, activity=p, superseded=False):
                campaigns.supersede(rec)
        else:
            campaigns.ensure_record(p)
    for child in spec.model.objects.filter(pk__in=set(to_ids)):
        child.refresh_from_db()
        campaigns.ensure_record(child)


# --- piani di continuità ------------------------------------------------------------------------------------------------------
@hooks.before_save("continuity_plan")
def _plan_before_save(obj, user, event):
    team = obj.team or []
    if not isinstance(team, list) or len(team) > 50:
        raise ApiError("invalid_field", 400, field="team", reason="invalid_type")
    clean = []
    person_ids = set()
    for m in team:
        if not isinstance(m, dict) or not m.get("person"):
            raise ApiError("invalid_field", 400, field="team", reason="invalid_type")
        person_ids.add(m["person"])
        clean.append({"person": str(m["person"]), "role": str(m.get("role") or "").strip()[:100]})
    from apps.inventory.models import Person

    if person_ids and Person.objects.filter(pk__in=person_ids).count() != len(person_ids):
        raise ApiError("invalid_field", 400, field="team", reason="unknown_reference")
    obj.team = clean


@hooks.on_write("continuity_plan")
def _plan_after_write(spec, obj, user, event):
    if event in ("create", "update"):
        continuity.recompute_plan(obj)


@hooks.on_write("document")
def _document_changed(spec, obj, user, event):
    """Il piano è «vigente» se il suo documento ha una versione pubblicata: si riallinea quando il documento cambia."""
    if event in ("sync", "update", "create"):
        for plan in ContinuityPlan.objects.filter(document=obj):
            continuity.recompute_plan(plan)


@receiver(catalog_changed)
def _plan_types_changed(sender, catalog, **kwargs):
    if catalog == "continuity_plan_types":
        for plan in ContinuityPlan.objects.all():
            continuity.recompute_plan(plan)


@hooks.before_delete("continuity_plan")
def _plan_before_delete(obj, user):
    if linked_tests(obj):
        raise ApiError("continuity_plan_has_tests", 409)


def linked_tests(plan) -> bool:
    return bool(continuity.linked("test-plan", to_id=plan.pk))


# --- programma e test --------------------------------------------------------------------------------------------------------
@hooks.before_save("continuity_test_program")
def _program_before_save(obj, user, event):
    obj.name = f"Programma test {obj.year}"


@hooks.before_delete("continuity_test_program")
def _program_before_delete(obj, user):
    if obj.tests.exists():
        raise ApiError("continuity_program_not_deletable", 409)


@hooks.before_save("continuity_test")
def _test_before_save(obj, user, event):
    if event == "create":
        obj.code = continuity.new_test_code(continuity.test_year(obj))
    if obj.executed_date and obj.executed_date > timezone.localdate():
        raise ApiError("continuity_executed_in_future", 400)
    obj.name = obj.code or obj.name


@hooks.before_delete("continuity_test")
def _test_before_delete(obj, user):
    if obj.status not in ("planned", ""):
        raise ApiError("continuity_test_not_deletable", 409)


@hooks.on_connection("test-system")
@hooks.on_connection("test-process")
def _test_scope_changed(name, from_ids, to_ids):
    for t in ContinuityTest.objects.filter(pk__in=from_ids):
        if t.status in ("planned", "in_progress", "executed"):
            continuity.sync_items(t, None)


@hooks.before_save("continuity_test_item")
def _item_before_save(obj, user, event):
    if obj.test.status in ("closed", "cancelled"):
        raise ApiError("entity_locked", 409)
    target = obj.system or obj.activity
    if target is None:
        raise ApiError("test_item_target_required", 400)
    obj.name = target.name


@hooks.before_delete("continuity_test_item")
def _item_before_delete(obj, user):
    if obj.test.status in ("closed", "cancelled", "executed"):
        raise ApiError("entity_locked", 409)
