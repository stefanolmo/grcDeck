"""Vincoli e reazioni di audit, checklist, rilievi e richieste."""

from __future__ import annotations

from apps.core.exceptions import ApiError
from apps.entities import hooks

from . import services
from .models import Audit, AuditChecklistItem, Finding, InspectionRequest


@hooks.before_save("audit_program")
def _program_before_save(obj, user, event):
    obj.name = f"Programma di audit {obj.year}"
    if event == "update":
        old = type(obj).objects.filter(pk=obj.pk).first()
        if old is not None and old.year != obj.year and obj.audits.exists():
            raise ApiError("program_year_locked", 409)


@hooks.before_delete("audit_program")
def _program_before_delete(obj, user):
    if obj.status not in ("draft", "") or obj.audits.exists():
        raise ApiError("program_not_deletable", 409)


@hooks.before_save("audit")
def _audit_before_save(obj, user, event):
    if obj.planned_start and obj.planned_end and obj.planned_end < obj.planned_start:
        raise ApiError("audit_dates_invalid", 400)
    if obj.no_findings and not (obj.no_findings_reason or "").strip():
        raise ApiError("no_findings_reason_required", 400)
    if event == "create":
        obj.code = services.audit_code(services.audit_year(obj))
    else:
        old = Audit.objects.filter(pk=obj.pk).first()
        if (
            old is not None
            and old.audit_type != obj.audit_type
            and (old.findings.exists() or old.requests.exists())
        ):
            raise ApiError("audit_type_locked", 409)


@hooks.before_delete("audit")
def _audit_before_delete(obj, user):
    if (
        obj.status not in ("planned", "")
        or obj.findings.exists()
        or obj.checklist.exists()
        or obj.requests.exists()
    ):
        raise ApiError("audit_not_deletable", 409)


@hooks.before_save("audit_checklist_item")
def _item_before_save(obj, user, event):
    a = obj.audit
    if a.status in ("report", "closed"):
        raise ApiError("checklist_locked", 409)
    obj.name = f"{a.code} · {(obj.question or '').strip()[:80]}"[:300]


@hooks.before_delete("audit_checklist_item")
def _item_before_delete(obj, user):
    if obj.audit.status in ("report", "closed"):
        raise ApiError("checklist_locked", 409)


@hooks.before_save("finding")
def _finding_before_save(obj, user, event):
    if obj.audit.status == "closed":
        raise ApiError("audit_closed", 409)
    if event == "update":
        old = Finding.objects.filter(pk=obj.pk).first()
        if old is not None and old.audit_id != obj.audit_id:
            raise ApiError("finding_audit_immutable", 400)
        if old is not None and old.finding_type != obj.finding_type and old.status == "closed":
            raise ApiError("entity_locked", 409)
    if obj.checklist_item_id and obj.checklist_item.audit_id != obj.audit_id:
        raise ApiError("finding_item_mismatch", 400)


@hooks.before_delete("finding")
def _finding_before_delete(obj, user):
    if obj.status != "open" or services.finding_actions(obj).exists():
        raise ApiError("finding_not_deletable", 409)


@hooks.on_write("finding")
def _finding_after_write(spec, obj, user, event):
    if event in ("create", "update"):
        services.propose_requirement_updates(obj)


@hooks.on_write("action")
def _action_after_write(spec, obj, user, event):
    if obj.origin_type == "finding" and event != "delete":
        f = Finding.objects.filter(pk=obj.origin_id).first()
        if f is not None:
            services.sync_finding(f)


@hooks.before_save("inspection_request")
def _request_before_save(obj, user, event):
    if obj.audit.audit_type != "external":
        raise ApiError("requests_external_only", 400)
    if obj.audit.status == "closed":
        raise ApiError("audit_closed", 409)
    if obj.requested_at and obj.due_date and obj.due_date < obj.requested_at:
        raise ApiError("audit_dates_invalid", 400)
    obj.name = obj.name or "Richiesta"


_ = (AuditChecklistItem, InspectionRequest)
