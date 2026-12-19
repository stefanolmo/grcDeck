from __future__ import annotations

from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import ApiError
from apps.entities import scoping, services
from apps.entities.registry import get_spec

from . import engine
from . import services as qs
from .models import QuestionnaireTemplate, TemplateVersion

FORMAT = "grace-questionnaire-template/1"


def _need(user, resource, action):
    if not user.can(resource, action):
        raise ApiError("permission_denied", 403)


def _get(key, pk, user, action="view"):
    spec = get_spec(key)
    obj = scoping.restrict(spec.model.objects.filter(pk=pk), spec, user, action).first()
    if obj is None:
        raise ApiError("not_found", 404)
    return obj


class EvaluateView(APIView):
    """Anteprima: visibilità, punteggio ed esito su risposte di prova, senza salvare nulla."""

    def post(self, request, pk):
        v = _get("questionnaire_version", pk, request.user)
        answers = request.data.get("answers") or {}
        if not isinstance(answers, dict):
            raise ApiError("answers_invalid", 400)
        errs = engine.validate_answers(v.structure, answers, complete=False)
        return Response({**engine.evaluate(v.structure, answers), "errors": errs})


class FormView(APIView):
    """Tutto ciò che serve per compilare o rivedere una risposta (struttura inclusa): basta poter vedere la risposta."""

    def get(self, request, pk):
        r = _get("questionnaire_response", pk, request.user)
        spec = get_spec("questionnaire_response")
        can_edit = (
            r.status == "draft"
            and scoping.restrict(
                spec.model.objects.filter(pk=pk), spec, request.user, "edit"
            ).exists()
            and request.user.can("questionnaire_response", "edit")
        )
        v = r.template_version
        return Response(
            {
                "id": str(r.pk),
                "name": r.name,
                "status": r.status,
                "version": r.version,
                "answers": r.answers or {},
                "review_comments": r.review_comments or {},
                "score": r.score,
                "max_score": r.max_score,
                "outcome": r.outcome or {},
                "subject": {"type": r.subject_type, "id": r.subject_id},
                "respondent": str(r.respondent_id) if r.respondent_id else None,
                "template": {
                    "id": str(v.template_id),
                    "code": v.template.code,
                    "name": v.template.name,
                    "usage": v.template.usage,
                },
                "template_version": {"id": str(v.pk), "number": v.number},
                "structure": v.structure,
                "can_edit": can_edit,
                "can_review": r.status in ("submitted", "in_review")
                and request.user.can("questionnaire_response", "approve"),
            }
        )


class ExportView(APIView):
    """Template in JSON (tutte le versioni non ritirate), per spostarlo tra installazioni."""

    def get(self, request, pk):
        _need(request.user, "questionnaire_template", "export")
        t = _get("questionnaire_template", pk, request.user)
        versions = t.versions.exclude(status="withdrawn").order_by("number")
        return Response(
            {
                "format": FORMAT,
                "code": t.code,
                "name": t.name,
                "usage": t.usage,
                "description": t.description,
                "versions": [
                    {"number": v.number, "status": v.status, "structure": v.structure}
                    for v in versions
                ],
            }
        )


class ImportView(APIView):
    """Importa un template. Codice nuovo → crea template e una bozza con l'ultima versione del file;
    codice esistente → aggiunge una nuova bozza (se non ce n'è già una). Mai pubblica: la pubblicazione è un atto
    di chi ha il permesso di approvazione. ``dry_run`` = solo controlli."""

    def post(self, request):
        user = request.user
        _need(user, "questionnaire_template", "import")
        _need(user, "questionnaire_template", "create")
        d = request.data.get("data") or {}
        dry = bool(request.data.get("dry_run"))
        if not isinstance(d, dict) or d.get("format") != FORMAT:
            raise ApiError("import_format_invalid", 400)
        versions = d.get("versions") or []
        if not versions or not isinstance(versions[-1], dict):
            raise ApiError("import_format_invalid", 400)
        struct = versions[-1].get("structure")
        qs.check_structure(struct)
        tspec, vspec = get_spec("questionnaire_template"), get_spec("questionnaire_version")
        existing = QuestionnaireTemplate.objects.filter(code=str(d.get("code", ""))).first()
        if existing is not None and existing.versions.filter(status="draft").exists():
            raise ApiError("version_draft_exists", 409)
        if dry:
            return Response(
                {"action": "new_version" if existing else "create_template", "ok": True}
            )
        from django.db import transaction

        with transaction.atomic():
            if existing is None:
                existing = services.create(
                    tspec,
                    user,
                    name=str(d.get("name", ""))[:200] or str(d.get("code")),
                    description=str(d.get("description") or ""),
                    fields={"code": d.get("code"), "usage": d.get("usage")},
                )
            v = services.create(
                vspec,
                user,
                name="",
                fields={"template": str(existing.pk), "structure": struct},
            )
        return Response(
            {"action": "imported", "template": str(existing.pk), "version": str(v.pk)}, status=201
        )


__all__ = ["TemplateVersion"]
