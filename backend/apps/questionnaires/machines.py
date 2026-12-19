"""Macchine a stati dei questionari: versioni di template e risposte (§8, §15)."""

from __future__ import annotations

from django.utils import timezone

from apps.core.exceptions import ApiError
from apps.core.statemachine import Machine, Transition, register_machine
from apps.entities import services as entity_services
from apps.entities.registry import get_spec

from . import engine, services
from .models import RESPONSE_STATES, VERSION_STATES


def guard_publish(obj, user, note):
    services.check_structure(obj.structure, for_publish=True)


def prepare_publish(obj, user, note):
    obj.published_at = timezone.localdate()


register_machine(
    Machine(
        "questionnaire_version",
        "draft",
        VERSION_STATES,
        (
            Transition(
                ("draft",),
                "published",
                permission="approve",
                guard=guard_publish,
                prepare=prepare_publish,
            ),
            Transition(("published",), "withdrawn", permission="approve", note_required=True),
        ),
        locked_states=("published", "withdrawn"),
    )
)


def guard_submit(obj, user, note):
    errs = engine.validate_answers(
        obj.template_version.structure,
        obj.answers or {},
        complete=True,
        file_exists=services.file_exists,
    )
    if errs:
        raise ApiError("answers_invalid", 409, errors=errs[:50])


def prepare_submit(obj, user, note):
    """Scarta le risposte delle domande nascoste, calcola punteggio ed esito, registra l'invio."""
    struct = obj.template_version.structure
    result = engine.evaluate(struct, obj.answers or {})
    obj.answers = result["answers"]
    obj.score, obj.max_score = result["score"], result["max"]
    obj.outcome = result["outcome"] or {}
    obj.submitted_at = timezone.now()


def effect_approved(obj, user, note):
    if services.apply_outcome(obj, user):
        spec = get_spec("questionnaire_response")
        entity_services.set_computed(
            spec, obj, {"outcome": {**(obj.outcome or {}), "applied": True}}, note="outcome_applied"
        )


register_machine(
    Machine(
        "questionnaire_response",
        "draft",
        RESPONSE_STATES,
        (
            Transition(("draft",), "submitted", guard=guard_submit, prepare=prepare_submit),
            Transition(("submitted",), "in_review", permission="approve"),
            Transition(
                ("in_review",), "approved", permission="approve", effects=(effect_approved,)
            ),
            Transition(("in_review",), "rejected", permission="approve", note_required=True),
            Transition(("rejected",), "draft"),
        ),
        locked_states=("approved", "rejected"),
    )
)
