"""Macchine a stati del modulo Rischi (specifica §15): campagna, valutazione, piano di trattamento."""

from __future__ import annotations

from datetime import date

from django.utils import timezone

from apps.core.exceptions import ApiError
from apps.core.statemachine import Machine, Transition, register_machine
from apps.entities import services as entity_services
from apps.entities.registry import get_spec

from . import calculations as calc
from . import services
from .models import ASSESSMENT_STATES, CAMPAIGN_STATES, PLAN_STATES


def _campaign_of(obj):
    return obj if obj._meta.model_name == "riskcampaign" else obj.campaign


# --- campagna -----------------------------------------------------------------------------------------------------------------
def effect_start(obj, user, note):
    services.start_campaign(obj, user)


def guard_plan_submitted(obj, user, note):
    from .models import TreatmentPlan

    if not TreatmentPlan.objects.filter(
        campaign=obj, status__in=["submitted", "approved", "superseded"]
    ).exists():
        raise ApiError("campaign_needs_submitted_plan", 409)


def guard_close(obj, user, note):
    from .models import TreatmentPlan

    if not TreatmentPlan.objects.filter(campaign=obj, status="approved").exists():
        raise ApiError(
            "campaign_needs_approved_plan", 409
        )  # §5.8: chiusura solo con piano approvato


register_machine(
    Machine(
        "risk_campaign",
        "draft",
        CAMPAIGN_STATES,
        (
            Transition(("draft",), "in_progress", permission="approve", effects=(effect_start,)),
            Transition(
                ("in_progress",), "plan_submitted", permission="approve", guard=guard_plan_submitted
            ),
            Transition(("plan_submitted",), "closed", permission="approve", guard=guard_close),
        ),
        locked_states=("closed",),
    )
)


# --- valutazione -----------------------------------------------------------------------------------------------------------------
def _dims(a) -> list[str]:
    return [d.lower() for d in (a.scenario.cia_dimensions or [])]


def guard_evaluate(obj, user, note):
    if obj.campaign.status == "closed":
        raise ApiError("campaign_closed", 409)
    if obj.applicability == "excluded":
        return
    missing = []
    if not obj.inherent_probability:
        missing.append("inherent_probability")
    missing += [
        f"inherent_impact_{d}" for d in _dims(obj) if not getattr(obj, f"inherent_impact_{d}")
    ]
    if missing:
        raise ApiError("assessment_incomplete", 409, fields=missing)


def prepare_evaluate(obj, user, note):
    """Alla prima valutazione il residuo attuale parte uguale all'inerente (§5.6); si registra chi ha valutato."""
    if obj.applicability == "applicable" and not obj.current_probability:
        obj.current_probability = obj.inherent_probability
        for d in "rid":
            setattr(obj, f"current_impact_{d}", getattr(obj, f"inherent_impact_{d}"))
        snap = services.snap_of(obj.campaign)
        obj.current_impact = obj.inherent_impact
        obj.current_score = calc.risk_score(obj.current_probability, obj.current_impact, snap)
        obj.current_band = calc.band_for(obj.current_score, snap) or ""
        obj.above_threshold = calc.above_threshold(obj.current_score, snap)
    obj.evaluated_by = user
    obj.evaluated_at = timezone.localdate()
    obj.to_review = False


def guard_open_campaign(obj, user, note):
    if obj.campaign.status == "closed":
        raise ApiError("campaign_closed", 409)


register_machine(
    Machine(
        "risk_assessment",
        "to_evaluate",
        ASSESSMENT_STATES,
        (
            Transition(
                ("to_evaluate",), "evaluated", guard=guard_evaluate, prepare=prepare_evaluate
            ),
            Transition(("evaluated",), "reviewed", guard=guard_open_campaign),
            Transition(
                ("evaluated", "reviewed"),
                "to_evaluate",
                note_required=True,
                guard=guard_open_campaign,
            ),
        ),
    )
)


# --- piano -----------------------------------------------------------------------------------------------------------------------------
def guard_submit(obj, user, note):
    """§5.8: tutte le valutazioni applicabili «valutato» e tutte le righe obbligatorie complete."""
    if obj.campaign.status == "closed":
        raise ApiError("campaign_closed", 409)
    services.sync_items(obj, user)
    problems = services.plan_problems(obj)
    if problems:
        raise ApiError("plan_not_ready", 409, count=len(problems), problems=problems[:25])


def prepare_submit(obj, user, note):
    obj.submitted_at = timezone.localdate()


def effect_submit(obj, user, note):
    """All'invio: snapshot dello stato dei requisiti (§5.8) e campagna → «piano inviato»."""
    from apps.compliance.models import RequirementStatus

    camp = obj.campaign
    snap = {
        s.requirement_id.hex: {"state": s.state, "next_review": str(s.next_review_date or "")}
        for s in RequirementStatus.objects.all()
    }
    entity_services.set_computed(
        get_spec("risk_campaign"), camp, {"requirements_snapshot": snap}, note="plan-submit"
    )
    camp.refresh_from_db()
    if camp.status == "in_progress":
        entity_services.transition(
            get_spec("risk_campaign"),
            camp,
            user,
            "plan_submitted",
            note=f"Invio del piano rev. {obj.revision}",
        )


def guard_approve(obj, user, note):
    """Registrazione della delibera (approvazione fuori da GRaCe): data, estremi e verbale sono obbligatori."""
    data = getattr(obj, "_transition_data", {})
    if (
        not data.get("approval_date")
        or not str(data.get("resolution_reference") or "").strip()
        or not data.get("resolution_file")
    ):
        raise ApiError("plan_approval_data_required", 400)
    try:
        date.fromisoformat(str(data["approval_date"])[:10])
    except ValueError as exc:
        raise ApiError("plan_approval_data_required", 400) from exc


def prepare_approve(obj, user, note):
    from apps.entities import modelfields

    data = obj._transition_data
    obj.approval_date = date.fromisoformat(str(data["approval_date"])[:10])
    obj.resolution_reference = str(data["resolution_reference"]).strip()[:300]
    f = get_spec("treatment_plan").field("resolution_file")
    obj.resolution_file = modelfields.clean(f, data["resolution_file"])
    obj.approved_recorded_by = user


def effect_approve(obj, user, note):
    """La revisione approvata sostituisce le precedenti approvate della stessa campagna."""
    from .models import TreatmentPlan

    spec = get_spec("treatment_plan")
    for old in TreatmentPlan.objects.filter(campaign=obj.campaign, status="approved").exclude(
        pk=obj.pk
    ):
        entity_services.transition(
            spec, old, user, "superseded", note=f"Superato dalla revisione {obj.revision}"
        )


register_machine(
    Machine(
        "treatment_plan",
        "draft",
        PLAN_STATES,
        (
            Transition(("draft",), "in_review"),
            Transition(("in_review",), "draft"),
            Transition(
                ("in_review",),
                "submitted",
                permission="approve",
                guard=guard_submit,
                prepare=prepare_submit,
                effects=(effect_submit,),
            ),
            Transition(("submitted",), "draft", permission="approve", note_required=True),
            Transition(
                ("submitted",),
                "approved",
                permission="approve",
                guard=guard_approve,
                prepare=prepare_approve,
                effects=(effect_approve,),
            ),
            Transition(("approved",), "superseded", permission="approve"),
        ),
        locked_states=("submitted", "approved", "superseded"),
    )
)
