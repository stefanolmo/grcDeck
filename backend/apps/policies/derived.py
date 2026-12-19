"""Campi derivati e vincoli dei documenti e delle versioni (hook ``before_save`` / ``on_write``)."""

from __future__ import annotations

import re

from apps.core.exceptions import ApiError
from apps.entities import hooks
from apps.entities.models import Counter

from . import services
from .models import IN_FLIGHT, DocumentVersion

NUMBER_RE = re.compile(r"^\d{1,3}\.\d{1,3}$")


def _old(obj):
    return type(obj).objects.filter(pk=obj.pk).first()


@hooks.before_save("document")
def _document_before_save(obj, user, event):
    rules = services.type_rules(obj.doc_type)
    if event == "create":
        prefix = rules.get("prefix") or obj.doc_type[:3].upper()
        obj.code = f"{prefix}-{Counter.next('doc:' + obj.doc_type[:30]):03d}"
        if not obj.review_period_months:
            obj.review_period_months = rules.get("review_months")
    else:
        old = _old(obj)
        if old is not None and old.doc_type != obj.doc_type:
            raise ApiError("doc_type_immutable", 400)


@hooks.before_save("document_version")
def _version_before_save(obj, user, event):
    doc = obj.document
    if doc.status == "withdrawn":
        raise ApiError("document_withdrawn", 409)
    obj.number = obj.number.strip()
    if not NUMBER_RE.match(obj.number):
        raise ApiError("version_number_invalid", 400)
    obj.name = f"{doc.code} v{obj.number}"
    if event == "create":
        if DocumentVersion.objects.filter(document=doc, status__in=IN_FLIGHT).exists():
            raise ApiError("version_in_flight", 409)
        if not (obj.change_notes or "").strip():
            raise ApiError("change_notes_required", 400)
        latest = [services.number_key(v.number) for v in doc.versions.all()]
        if latest and services.number_key(obj.number) <= max(latest):
            raise ApiError("version_number_not_increasing", 400)
    if len(obj.file or []) > 1:
        raise ApiError("version_single_file", 400)
    fid = str(obj.file[0]) if obj.file else ""
    if fid != obj.extracted_file_id:
        obj.extraction_status = "pending" if fid else ""
        obj.extracted_text = ""


@hooks.before_delete("document_version")
def _version_before_delete(obj, user):
    if obj.status not in ("draft", "in_review", ""):
        raise ApiError("version_locked", 409)


@hooks.before_delete("document")
def _document_before_delete(obj, user):
    if obj.versions.exclude(status="draft").exists():
        raise ApiError("document_not_deletable", 409)


@hooks.on_write("document_version")
def _version_after_write(spec, obj, user, event):
    from apps.jobs.runner import enqueue

    if event == "delete":
        services.sync_document(obj.document)
        return
    if obj.extraction_status == "pending":
        enqueue("policies.extract_text", {"version_id": str(obj.pk)})
    services.sync_document(obj.document)


@hooks.on_write("document")
def _document_after_write(spec, obj, user, event):
    if event == "update":  # il periodo di revisione o l'approvatore possono essere cambiati
        services.sync_document(obj)
