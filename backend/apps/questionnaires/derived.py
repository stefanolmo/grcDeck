"""Vincoli e campi derivati di template, versioni e risposte."""

from __future__ import annotations

from django.db.models import Max

from apps.core.exceptions import ApiError
from apps.entities import hooks
from apps.entities.registry import get_spec

from . import engine, services
from .models import TemplateVersion


def _old(obj):
    return type(obj).objects.filter(pk=obj.pk).first()


# --- template -----------------------------------------------------------------------------------------------------------------------------
@hooks.before_save("questionnaire_template")
def _template_before_save(obj, user, event):
    if not engine.CODE_RE.match(obj.code or ""):
        raise ApiError("code_invalid", 400)
    if event == "update":
        old = _old(obj)
        if (
            old is not None
            and old.usage != obj.usage
            and old.versions.exclude(status="draft").exists()
        ):
            raise ApiError("usage_locked", 409)


@hooks.before_delete("questionnaire_template")
def _template_before_delete(obj, user):
    if obj.versions.exclude(status="draft").exists():
        raise ApiError("template_not_deletable", 409)


# --- versioni -------------------------------------------------------------------------------------------------------------------------------
@hooks.before_save("questionnaire_version")
def _version_before_save(obj, user, event):
    tpl = obj.template
    if event == "create":
        if TemplateVersion.objects.filter(template=tpl, status="draft").exists():
            raise ApiError("version_draft_exists", 409)
        agg = TemplateVersion.objects.filter(template=tpl).aggregate(m=Max("number"))
        obj.number = (agg["m"] or 0) + 1
        if not (obj.structure or {}).get("sections"):  # nuova versione: parte dall'ultima emessa
            last = (
                TemplateVersion.objects.filter(template=tpl)
                .exclude(status="draft")
                .order_by("-number")
                .first()
            )
            if last is not None:
                obj.structure = services.clone_structure(last.structure)
    obj.name = f"{tpl.code} v{obj.number}"
    services.check_structure(obj.structure)


@hooks.before_delete("questionnaire_version")
def _version_before_delete(obj, user):
    if obj.status != "draft":
        raise ApiError("version_locked", 409)


# --- risposte --------------------------------------------------------------------------------------------------------------------------------------
@hooks.before_save("questionnaire_response")
def _response_before_save(obj, user, event):
    version = obj.template_version
    if event == "create":
        if version.status != "published":
            raise ApiError("version_not_published", 409)
        if obj.respondent_id is None and user is not None:
            obj.respondent = user
        old = None
    else:
        old = _old(obj)
        if old.template_version_id != obj.template_version_id:
            raise ApiError("template_version_immutable", 400)
        if (old.subject_type, old.subject_id) != (obj.subject_type, obj.subject_id):
            raise ApiError("subject_immutable", 400)
    if obj.subject_type or obj.subject_id:
        spec = get_spec(obj.subject_type)
        if spec is None or not obj.subject_id:
            raise ApiError("subject_unknown", 400)
        try:
            ok = spec.model.objects.filter(pk=obj.subject_id).exists()
        except Exception:
            ok = False
        if not ok:
            raise ApiError("subject_unknown", 400)
    obj.name = f"{version.template.code} v{version.number}"
    answers_changed = (
        old is None and bool(obj.answers) or (old is not None and old.answers != obj.answers)
    )
    if answers_changed:
        if old is not None and old.status != "draft":
            raise ApiError("response_answers_locked", 409)
        errs = engine.validate_answers(
            version.structure, obj.answers or {}, complete=False, file_exists=services.file_exists
        )
        if errs:
            raise ApiError("answers_invalid", 400, errors=errs[:50])
    if old is not None and old.review_comments != obj.review_comments:
        if old.status not in ("submitted", "in_review") or not (
            user is not None and user.can("questionnaire_response", "approve")
        ):
            raise ApiError("review_comments_not_allowed", 403)
        by = {q["code"] for _, q in engine.questions(version.structure)}
        rc = obj.review_comments or {}
        if not isinstance(rc, dict) or any(
            k not in by or not isinstance(v, str) for k, v in rc.items()
        ):
            raise ApiError("answers_invalid", 400)
