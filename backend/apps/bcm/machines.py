"""Macchine a stati della Continuità operativa (§15): campagna BIA e scheda BIA."""

from __future__ import annotations

from apps.core.exceptions import ApiError
from apps.core.statemachine import Machine, Transition, register_machine
from apps.entities import scoping
from apps.entities.registry import get_spec

from . import campaigns, continuity, records
from .models import CAMPAIGN_STATES, RECORD_STATES, TEST_STATES


# --- campagna ----------------------------------------------------------------------------------------------------------------
def _guard_start(c, user, note):
    if campaigns.current_campaign() is not None:
        raise ApiError("bia_campaign_already_open", 409)
    if not c.coordinator_id:
        raise ApiError("bia_coordinator_required", 400)


def _guard_close(c, user, note):
    pending = c.records.filter(superseded=False).exclude(status="validated").count()
    if pending:
        raise ApiError("bia_records_pending", 409, count=pending)


register_machine(
    Machine(
        "bia_campaign",
        "draft",
        CAMPAIGN_STATES,
        (
            Transition(
                ("draft",),
                "in_progress",
                permission="approve",
                guard=_guard_start,
                effects=(campaigns.start,),
            ),
            Transition(
                ("in_progress",),
                "closed",
                permission="approve",
                guard=_guard_close,
                effects=(campaigns.close,),
            ),
        ),
        locked_states=("closed",),
    )
)


# --- scheda ------------------------------------------------------------------------------------------------------------------
def _in_scope(rec, user):
    """Il responsabile dell'area convalida solo le schede della propria articolazione (ambito «mia articolazione», §12.4)."""
    if user is None:
        return
    spec = get_spec("bia_record")
    if not scoping.restrict(spec.model.objects.filter(pk=rec.pk), spec, user, "edit").exists():
        raise ApiError("permission_denied", 403)


def _open_campaign(rec):
    if rec.campaign.status != "in_progress":
        raise ApiError("bia_campaign_not_open", 409)
    if rec.superseded:
        raise ApiError("bia_record_superseded", 409)


def _guard_validate(rec, user, note):
    _in_scope(rec, user)
    _open_campaign(rec)
    errors = records.record_errors(rec)
    if errors:
        raise ApiError("bia_record_invalid", 409, errors=errors)


def _guard_start_filling(rec, user, note):
    _in_scope(rec, user)
    _open_campaign(rec)


def _guard_reopen(rec, user, note):
    _open_campaign(rec)


register_machine(
    Machine(
        "bia_record",
        "to_fill",
        RECORD_STATES,
        (
            Transition(("to_fill",), "filling", guard=_guard_start_filling),
            Transition(("filling",), "validated", guard=_guard_validate),
            # solo il coordinatore riapre una scheda convalidata, con nota
            Transition(
                ("validated",),
                "filling",
                permission="approve",
                note_required=True,
                guard=_guard_reopen,
            ),
        ),
        locked_states=("validated",),
    )
)


# --- test di continuità (§15) -----------------------------------------------------------------------------------------------------
def _guard_execute(t, user, note):
    errors = continuity.test_errors_for_execution(t)
    if errors:
        raise ApiError("continuity_test_invalid", 409, errors=errors)


def _guard_close(t, user, note):
    if not continuity.findings_handled(t):
        raise ApiError("continuity_findings_pending", 409)


def _effect_executed(t, user, note):
    continuity.apply_executed(t, user, note)


register_machine(
    Machine(
        "continuity_test",
        "planned",
        TEST_STATES,
        (
            Transition(("planned",), "in_progress"),
            Transition(
                ("in_progress",), "executed", guard=_guard_execute, effects=(_effect_executed,)
            ),
            Transition(("executed",), "closed", permission="approve", guard=_guard_close),
            Transition(("planned", "in_progress"), "cancelled", note_required=True),
        ),
        locked_states=("closed", "cancelled"),
    )
)
