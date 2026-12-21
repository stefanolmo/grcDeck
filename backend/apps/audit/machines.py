"""Macchine a stati dell'audit (§15): programma, audit, rilievo, richiesta dell'ispettore."""

from __future__ import annotations

from django.utils import timezone

from apps.core.exceptions import ApiError
from apps.core.statemachine import Machine, Transition, register_machine

from . import services
from .models import AUDIT_STATES, FINDING_STATES, PROGRAM_STATES, REQUEST_STATES

register_machine(
    Machine(
        "audit_program",
        "draft",
        PROGRAM_STATES,
        (
            Transition(("draft",), "approved", permission="approve"),
            Transition(("approved",), "closed"),
        ),
        locked_states=("closed",),
    )
)


def prepare_start(a, user, note):
    if a.start_date is None:
        a.start_date = timezone.localdate()


def guard_close_audit(a, user, note):
    if not a.report:
        raise ApiError("audit_report_required", 409)
    if not a.findings.exists() and not (a.no_findings and (a.no_findings_reason or "").strip()):
        raise ApiError("audit_findings_required", 409)
    if a.findings.exists() and a.no_findings:
        raise ApiError("audit_findings_contradiction", 409)


def prepare_close_audit(a, user, note):
    a.end_date = timezone.localdate()


register_machine(
    Machine(
        "audit",
        "planned",
        AUDIT_STATES,
        (
            Transition(("planned",), "in_progress", prepare=prepare_start),
            Transition(("in_progress",), "report"),
            Transition(("report",), "in_progress", note_required=True),
            Transition(
                ("report",),
                "closed",
                permission="approve",
                guard=guard_close_audit,
                prepare=prepare_close_audit,
            ),
        ),
        locked_states=("closed",),
    )
)


def guard_to_remediation(f, user, note):
    if not services.active_actions(f):
        raise ApiError("finding_needs_action", 409)


def guard_close_without_actions(f, user, note):
    if f.finding_type in services.NEEDS_REMEDIATION:
        raise ApiError("finding_needs_remediation", 409)


def guard_close(f, user, note):
    acts = services.active_actions(f)
    if f.finding_type in services.NEEDS_REMEDIATION and not acts:
        raise ApiError("finding_needs_remediation", 409)
    pending = [a for a in acts if a.status != "verified"]
    if pending:
        raise ApiError("actions_not_verified", 409, count=len(pending))


def prepare_close_finding(f, user, note):
    f.closure_note = note.strip()


register_machine(
    Machine(
        "finding",
        "open",
        FINDING_STATES,
        (
            Transition(("open",), "in_remediation", guard=guard_to_remediation),
            Transition(
                ("open",),
                "closed",
                note_required=True,
                guard=guard_close_without_actions,
                prepare=prepare_close_finding,
            ),
            Transition(
                ("in_remediation",), "closed", guard=guard_close, prepare=prepare_close_finding
            ),
            Transition(("closed",), "in_remediation", permission="approve", note_required=True),
        ),
        locked_states=("closed",),
    )
)


def guard_fulfill(r, user, note):
    if not r.delivered and not (r.notes or "").strip() and not note.strip():
        raise ApiError("request_needs_delivery", 409)


def prepare_fulfill(r, user, note):
    r.delivered_at = r.delivered_at or timezone.localdate()


register_machine(
    Machine(
        "inspection_request",
        "open",
        REQUEST_STATES,
        (
            Transition(("open",), "fulfilled", guard=guard_fulfill, prepare=prepare_fulfill),
            Transition(("fulfilled",), "open", note_required=True),
        ),
    )
)
