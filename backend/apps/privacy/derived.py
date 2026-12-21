"""Vincoli e campi derivati di trattamenti, DPIA, violazioni e richieste."""

from __future__ import annotations

from apps.catalogs import queries
from apps.core.exceptions import ApiError
from apps.entities import hooks

from . import services
from .models import DataBreach, DataSubjectRequest, Dpia, DpiaRisk, ProcessingActivity


@hooks.before_save("processing_activity")
def _processing_before_save(obj, user, event):
    if obj.last_review_date and obj.review_period_months:
        obj.next_review_date = services.add_months(obj.last_review_date, obj.review_period_months)
    else:
        obj.next_review_date = None
    if event == "update":
        old = ProcessingActivity.objects.filter(pk=obj.pk).first()
        if old is not None and old.next_review_date != obj.next_review_date:
            obj.review_notified_at = obj.review_overdue_notified_at = (
                None  # nuova scadenza: si riarmano i promemoria
            )


@hooks.before_delete("processing_activity")
def _processing_before_delete(obj, user):
    if obj.dpias.exists() or services.reverse_linked("breach-processing", obj.pk):
        raise ApiError("processing_not_deletable", 409)


@hooks.before_save("dpia")
def _dpia_before_save(obj, user, event):
    obj.name = f"{obj.processing.name} – DPIA"[:255]
    if event == "update":
        old = Dpia.objects.filter(pk=obj.pk).first()
        if old is not None and old.processing_id != obj.processing_id:
            raise ApiError("dpia_processing_immutable", 400)


@hooks.before_delete("dpia")
def _dpia_before_delete(obj, user):
    if obj.status != "draft":
        raise ApiError("dpia_not_deletable", 409)


@hooks.before_save("dpia_risk")
def _risk_before_save(obj, user, event):
    if obj.dpia.status == "concluded":
        raise ApiError("dpia_locked", 409)
    obj.score, obj.band = services.risk_scores(obj.probability, obj.severity)
    obj.residual_score, obj.residual_band = services.risk_scores(
        obj.residual_probability, obj.residual_severity
    )
    if obj.residual_score is not None and obj.score is not None and obj.residual_score > obj.score:
        raise ApiError("residual_above_inherent", 400)


@hooks.before_delete("dpia_risk")
def _risk_before_delete(obj, user):
    if obj.dpia.status == "concluded":
        raise ApiError("dpia_locked", 409)


@hooks.before_save("data_breach")
def _breach_before_save(obj, user, event):
    if obj.incident_id and not obj.awareness_at:
        obj.awareness_at = obj.incident.awareness_at
    if not obj.awareness_at:
        from django.utils import timezone

        obj.awareness_at = timezone.now()
    if obj.authority_decision == "not_notify" and obj.notified_at:
        raise ApiError("breach_decision_mismatch", 400)


@hooks.before_delete("data_breach")
def _breach_before_delete(obj, user):
    if obj.incident_id or obj.status != "detected":
        raise ApiError("breach_not_deletable", 409)  # il registro delle violazioni non si cancella


@hooks.on_write("incident")
def _incident_after_write(spec, obj, user, event):
    if event != "delete":
        services.sync_breach(obj)


@hooks.before_save("data_subject_request")
def _request_before_save(obj, user, event):
    label = queries  # noqa: F841
    obj.name = f"{obj.request_type} {obj.reference}".strip()[:255] or "Richiesta"
    if obj.received_at:
        obj.due_date = services.add_months(obj.received_at, 3 if obj.extended else 1)
    if event == "update":
        old = DataSubjectRequest.objects.filter(pk=obj.pk).first()
        if old is not None and old.received_at != obj.received_at:
            obj.half_notified_at = obj.soon_notified_at = obj.overdue_notified_at = None
        if old is not None and obj.identity_verified and not old.identity_verified:
            obj.identity_verified_at, obj.identity_verified_by = services.today(), user
        if old is not None and not obj.identity_verified:
            obj.identity_verified_at, obj.identity_verified_by = None, None
    elif obj.identity_verified:
        obj.identity_verified_at, obj.identity_verified_by = services.today(), user


@hooks.before_delete("data_subject_request")
def _request_before_delete(obj, user):
    if obj.status != "received":
        raise ApiError("request_not_deletable", 409)


_ = (DataBreach, DpiaRisk)
