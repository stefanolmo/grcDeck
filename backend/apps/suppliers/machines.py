"""Macchina a stati dell'assessment (§15). Dopo l'invio lo stato segue la compilazione; le azioni qui sotto sono quelle del revisore."""

from __future__ import annotations

from apps.core.exceptions import ApiError
from apps.core.statemachine import Machine, Transition, register_machine
from apps.entities import services as entity_services
from apps.entities.registry import get_spec

from . import services
from .models import STATES


def _response(inst):
    return inst.response


def _move_response(inst, to: str, note: str = ""):
    r = _response(inst)
    if r is not None and r.status != to:
        entity_services.transition(get_spec("questionnaire_response"), r, None, to, note)


def guard_send(inst, user, note):
    services.check_can_send(inst)


def effect_cancel(inst, user, note):
    from apps.portal import services as portal

    portal.revoke(inst, reason="cancelled")


def prepare_review(inst, user, note):
    inst.reviewer = user


def effect_start_review(inst, user, note):
    _move_response(inst, "in_review")


def _outcome(inst) -> str:
    r = _response(inst)
    return inst.outcome or ((r.outcome or {}).get("code") if r is not None else "") or ""


def guard_close(inst, user, note):
    if not _outcome(inst):
        raise ApiError("outcome_required", 409)


def prepare_close(inst, user, note):
    inst.outcome = _outcome(inst)
    inst.closed_at = services.today()
    inst.reviewer = inst.reviewer or user
    if note:
        inst.review_notes = (inst.review_notes + "\n" + note).strip()


def effect_close(inst, user, note):
    _move_response(
        inst, "approved"
    )  # scrive l'esito sui campi della fornitura (se il template lo dichiara)
    inst.refresh_from_db()
    services.on_closed(inst)


def prepare_reject(inst, user, note):
    inst.reviewer = inst.reviewer or user
    inst.review_notes = (inst.review_notes + "\n" + note).strip()


def effect_reject(inst, user, note):
    _move_response(inst, "rejected", note)


def effect_reopen(inst, user, note):
    from apps.portal import services as portal

    _move_response(inst, "draft")
    if inst.recipient_kind == "supplier":
        portal.issue_access(inst, kind="reopen")  # nuovo ciclo: nuovo link e nuovo codice


OPEN = ("planned", "sent", "in_progress", "rejected")

register_machine(
    Machine(
        "assessment_instance",
        "planned",
        STATES,
        (
            Transition(
                ("planned",),
                "sent",
                guard=guard_send,
                prepare=services.prepare_send,
                effects=(services.effect_send,),
            ),
            Transition(OPEN, "cancelled", note_required=True, effects=(effect_cancel,)),
            Transition(
                ("completed",),
                "in_review",
                permission="approve",
                prepare=prepare_review,
                effects=(effect_start_review,),
            ),
            Transition(
                ("in_review",),
                "closed",
                permission="approve",
                guard=guard_close,
                prepare=prepare_close,
                effects=(effect_close,),
            ),
            Transition(
                ("in_review",),
                "rejected",
                permission="approve",
                note_required=True,
                prepare=prepare_reject,
                effects=(effect_reject,),
            ),
            Transition(("rejected",), "in_progress", effects=(effect_reopen,)),
        ),
        locked_states=("closed", "cancelled"),
    )
)
