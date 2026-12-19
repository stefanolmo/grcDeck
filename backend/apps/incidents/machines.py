"""Macchine a stati di incidenti e notifiche (§15)."""

from __future__ import annotations

from django.utils import timezone

from apps.core.exceptions import ApiError
from apps.core.statemachine import Machine, Transition, register_machine

from . import services
from .models import INCIDENT_STATES, NOTIFICATION_STATES


def guard_close(inc, user, note):
    pending = services.pending_notifications(inc)
    if pending.exists():
        raise ApiError("notifications_pending", 409, steps=[n.step for n in pending])


def prepare_close(inc, user, note):
    if inc.closed_at is None:
        inc.closed_at = timezone.now()


register_machine(
    Machine(
        "incident",
        "new",
        INCIDENT_STATES,
        (
            Transition(("new",), "in_evaluation"),
            Transition(("in_evaluation",), "in_handling"),
            Transition(("in_handling",), "resolved"),
            Transition(("resolved",), "in_handling", note_required=True),
            Transition(("resolved",), "closed", guard=guard_close, prepare=prepare_close),
            Transition(("closed",), "in_handling", permission="approve", note_required=True),
        ),
        locked_states=("closed",),
    )
)


def prepare_sent(n, user, note):
    d = getattr(n, "_transition_data", {}) or {}
    from apps.entities import modelfields
    from apps.entities.registry import get_spec

    spec = get_spec("incident_notification")
    raw = d.get("sent_at")
    n.sent_at = (
        modelfields.parse_datetime_value(spec.field("sent_at"), raw) if raw else timezone.now()
    )
    n.protocol_reference = str(d.get("protocol_reference") or "").strip()[:200]
    n.attachment = modelfields.clean(spec.field("attachment"), d.get("attachment") or [])
    n.not_due_reason, n.auto_not_due = "", False


def prepare_not_due(n, user, note):
    n.not_due_reason, n.auto_not_due = note.strip(), False
    n.sent_at, n.protocol_reference = None, ""


def prepare_reopen(n, user, note):
    n.sent_at, n.protocol_reference, n.not_due_reason, n.auto_not_due = None, "", "", False
    n.attachment = []


def effect_resync(n, user, note):
    services.sync_notifications(
        n.incident
    )  # i passi che dipendono da questo (es. relazione finale) ricalcolano la scadenza


register_machine(
    Machine(
        "incident_notification",
        "to_send",
        NOTIFICATION_STATES,
        (
            Transition(("to_send",), "sent", prepare=prepare_sent, effects=(effect_resync,)),
            Transition(
                ("to_send",),
                "not_due",
                note_required=True,
                prepare=prepare_not_due,
                effects=(effect_resync,),
            ),
            Transition(
                ("sent", "not_due"),
                "to_send",
                permission="approve",
                note_required=True,
                prepare=prepare_reopen,
                effects=(effect_resync,),
            ),
        ),
    )
)
