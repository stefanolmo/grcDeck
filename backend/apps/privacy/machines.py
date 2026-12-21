"""Macchine a stati di privacy (§15): DPIA, violazione, richiesta dell'interessato."""

from __future__ import annotations

from apps.core.exceptions import ApiError
from apps.core.statemachine import Machine, Transition, register_machine
from apps.entities import services as entity_services
from apps.entities.registry import get_spec

from . import services
from .models import BREACH_STATES, DPIA_STATES, REQUEST_STATES


# --- DPIA -------------------------------------------------------------------------------------------------------------------------------
def guard_to_review(d, user, note):
    if not d.risks.exists():
        raise ApiError("dpia_risks_required", 409)


def guard_conclude(d, user, note):
    if not (d.dpo_opinion or "").strip() or not d.dpo_outcome or not d.dpo_opinion_date:
        raise ApiError("dpia_opinion_required", 409)
    if not d.final_outcome:
        raise ApiError("dpia_outcome_required", 409)
    risks = list(d.risks.all())
    if not risks or any(r.residual_score is None for r in risks):
        raise ApiError("dpia_residual_required", 409)
    if d.response_id and d.response.status != "approved":
        raise ApiError("dpia_questionnaire_pending", 409)


register_machine(
    Machine(
        "dpia",
        "draft",
        DPIA_STATES,
        (
            Transition(("draft",), "dpo_review", guard=guard_to_review),
            Transition(("dpo_review",), "draft", note_required=True),
            Transition(("dpo_review",), "concluded", permission="approve", guard=guard_conclude),
            Transition(("concluded",), "dpo_review", permission="approve", note_required=True),
        ),
        locked_states=("concluded",),
    )
)


# --- violazione di dati personali ------------------------------------------------------------------------------------------------------------
def guard_notified(b, user, note):
    if b.authority_decision != "notify":
        raise ApiError("breach_decision_mismatch", 409)
    step = services.gdpr_step(b)
    if not b.notified_at and not (step is not None and step.status == "sent"):
        raise ApiError("breach_notification_missing", 409)


def prepare_notified(b, user, note):
    step = services.gdpr_step(b)
    if step is not None and step.status == "sent":
        b.notified_at = b.notified_at or step.sent_at
        b.authority_protocol = b.authority_protocol or step.protocol_reference


def effect_notified(b, user, note):
    """Se il passo GDPR dell'incidente è ancora da inviare, lo registra come inviato (un'unica registrazione)."""
    step = services.gdpr_step(b)
    if step is not None and step.status == "to_send":
        entity_services.transition(
            get_spec("incident_notification"),
            step,
            None,
            "sent",
            "",
            data={
                "sent_at": b.notified_at.isoformat() if b.notified_at else None,
                "protocol_reference": b.authority_protocol,
            },
        )


def guard_not_notified(b, user, note):
    if b.authority_decision != "not_notify" or not (b.authority_rationale or "").strip():
        raise ApiError("breach_rationale_required", 409)


def effect_not_notified(b, user, note):
    step = services.gdpr_step(b)
    if step is not None and step.status == "to_send":
        entity_services.transition(
            get_spec("incident_notification"), step, None, "not_due", b.authority_rationale.strip()
        )


def guard_close(b, user, note):
    if not b.subjects_decision:
        raise ApiError("breach_subjects_decision_required", 409)
    if b.subjects_decision != "communicate" and not (b.subjects_rationale or "").strip():
        raise ApiError("breach_subjects_decision_required", 409)
    step = services.gdpr_step(b)
    if step is not None and step.status == "to_send":
        raise ApiError("breach_incident_step_pending", 409)


register_machine(
    Machine(
        "data_breach",
        "detected",
        BREACH_STATES,
        (
            Transition(("detected",), "in_evaluation"),
            Transition(("detected", "in_evaluation"), "not_relevant", note_required=True),
            Transition(("not_relevant",), "detected", permission="approve", note_required=True),
            Transition(
                ("in_evaluation",),
                "notified",
                guard=guard_notified,
                prepare=prepare_notified,
                effects=(effect_notified,),
            ),
            Transition(
                ("in_evaluation",),
                "not_notified",
                note_required=True,
                guard=guard_not_notified,
                effects=(effect_not_notified,),
            ),
            Transition(
                ("notified", "not_notified"), "closed", permission="approve", guard=guard_close
            ),
            Transition(("closed",), "in_evaluation", permission="approve", note_required=True),
        ),
        locked_states=("closed", "not_relevant"),
    )
)


# --- richiesta dell'interessato -----------------------------------------------------------------------------------------------------------
def guard_fulfill(r, user, note):
    if not r.identity_verified:
        raise ApiError("request_identity_required", 409)
    if not r.response:
        raise ApiError("request_response_required", 409)


def guard_reject(r, user, note):
    if not (r.rejection_reason or "").strip():
        raise ApiError("request_rejection_required", 409)


register_machine(
    Machine(
        "data_subject_request",
        "received",
        REQUEST_STATES,
        (
            Transition(("received",), "in_progress"),
            Transition(("in_progress",), "fulfilled", guard=guard_fulfill),
            Transition(
                ("received", "in_progress"), "rejected", note_required=True, guard=guard_reject
            ),
        ),
        locked_states=("fulfilled", "rejected"),
    )
)
