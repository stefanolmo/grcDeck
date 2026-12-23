"""Vincoli e reazioni dell'incidente."""

from __future__ import annotations

from apps.core.exceptions import ApiError
from apps.entities import hooks
from apps.notifications.models import Notification  # noqa: F401  (registra le notifiche)

from . import rto, services
from .models import Incident, IncidentActivityImpact, IncidentNotification

READ_ONLY_FROM_GLPI = ("name", "description")


@hooks.before_save("incident")
def _incident_before_save(obj, user, event):
    old = Incident.objects.filter(pk=obj.pk).first() if event == "update" else None
    if not obj.awareness_at:
        obj.awareness_at = obj.detected_at or obj.occurred_at or services.now()
    if obj.significant_nis and not (obj.significance_rationale or "").strip():
        raise ApiError("significance_rationale_required", 400)
    if obj.psnc_relevant and obj.psnc_table not in ("1", "2"):
        raise ApiError("psnc_table_required", 400)
    if not obj.psnc_relevant:
        obj.psnc_table = ""
    if (
        old is not None and obj.glpi_id and user is not None
    ):  # un utente non cambia titolo e descrizione di un incidente GLPI
        for f in READ_ONLY_FROM_GLPI:
            if getattr(old, f) != getattr(obj, f):
                raise ApiError("glpi_field_readonly", 400, field=f)
        edited = set(obj.glpi_edited or [])
        for f in ("occurred_at", "detected_at"):
            if getattr(old, f) != getattr(obj, f):
                edited.add(f)  # modificabili: la sincronizzazione non li sovrascrive più
        obj.glpi_edited = sorted(edited)


@hooks.before_delete("incident")
def _incident_before_delete(obj, user):
    if obj.status not in ("new", "in_evaluation", ""):
        raise ApiError("incident_not_deletable", 409)


@hooks.on_write("incident")
def _incident_after_write(spec, obj, user, event):
    if event != "delete":
        services.sync_notifications(obj)


@hooks.before_save("incident_notification")
def _notification_before_save(obj, user, event):
    from apps.catalogs import queries

    item = queries.get("notification_regimes", obj.step)
    obj.name = f"{obj.incident.name} – {item.labels.get('it') if item else obj.step}"[:300]


@hooks.before_delete("incident_notification")
def _notification_before_delete(obj, user):
    raise ApiError("notification_not_deletable", 409)


_ = IncidentNotification


# --- attività impattate e superamento dell'RTO (§10.5) --------------------------------------------------------------------------
@hooks.before_save("incident_activity_impact")
def _impact_before_save(obj, user, event):
    if obj.incident.status == "closed":
        raise ApiError("entity_locked", 409)
    if obj.outage_start and obj.outage_end and obj.outage_end < obj.outage_start:
        raise ApiError("outage_dates_invalid", 400)
    obj.name = obj.activity.name
    for k, v in rto.compute(obj).items():
        setattr(obj, k, v)
    if event == "update":  # un nuovo RTO o una nuova scadenza riarmano l'avviso
        old = IncidentActivityImpact.objects.filter(pk=obj.pk).first()
        if old is not None and old.rto_breach_at != obj.rto_breach_at:
            obj.warned_at = None


@hooks.on_write("incident_activity_impact")
def _impact_after_write(spec, obj, user, event):
    rto.evaluate(obj.incident)


@hooks.before_delete("incident_activity_impact")
def _impact_before_delete(obj, user):
    if obj.incident.status == "closed":
        raise ApiError("entity_locked", 409)
