"""Campi derivati e vincoli del modulo Rischi (hook ``before_save``/``before_delete``): tutto nella stessa versione."""

from __future__ import annotations

from apps.core.exceptions import ApiError
from apps.entities import hooks
from apps.entities.models import Connection, ConnectionDefinition

from . import calculations as calc


def _snap(campaign) -> dict:
    from .services import snap_of

    return snap_of(campaign)


def _old(obj):
    return type(obj).objects.filter(pk=obj.pk).first()


def _require_open_campaign(campaign):
    if campaign.status == "closed":
        raise ApiError("campaign_closed", 409)


# --- campagna ------------------------------------------------------------------------------------------------------------
@hooks.before_save("risk_campaign")
def _campaign_before_save(obj, user, event):
    if obj.start_date and obj.end_date and obj.end_date < obj.start_date:
        raise ApiError("invalid_date_range", 400)
    if event == "create" or not obj.campaign_code:
        same_year = type(obj).objects.filter(year=obj.year).exclude(pk=obj.pk).count()
        obj.campaign_code = f"RA-{obj.year}" + (f"-{same_year + 1}" if same_year else "")


@hooks.before_delete("risk_campaign")
def _campaign_before_delete(obj, user):
    if obj.status not in ("draft", ""):
        raise ApiError("campaign_not_deletable", 409)


# --- sistemi della campagna ----------------------------------------------------------------------------------------------------------
@hooks.before_save("campaign_system")
def _cs_before_save(obj, user, event):
    _require_open_campaign(obj.campaign)
    if obj.system_id and not obj.name.strip("- "):
        obj.name = obj.system.name
    groups = _snap(obj.campaign)["homogeneous_groups"]
    old = _old(obj) if event == "update" else None
    new_proposed = calc.propose_group(obj.context_factors, groups) or ""
    obj.group_proposed = new_proposed
    # il gruppo effettivo segue la proposta finché l'analista non lo cambia a mano
    if not obj.group or (old is not None and obj.group == old.group_proposed):
        obj.group = new_proposed


# --- gruppi --------------------------------------------------------------------------------------------------------------------------
def _qualified_scope_qualifications() -> set[str]:
    from apps.compliance.models import Requirement

    out: set[str] = set()
    for q in Requirement.objects.filter(
        scope="qualified_systems", status_obsolete=False
    ).values_list("scope_qualifications", flat=True):
        out |= set(q or [])
    return out


@hooks.before_save("campaign_group")
def _group_before_save(obj, user, event):
    from .models import CampaignSystem
    from .services import label

    _require_open_campaign(obj.campaign)
    snap = _snap(obj.campaign)
    obj.name = f"{obj.group} – {label(snap, 'homogeneous_groups', obj.group)}"
    systems = list(
        CampaignSystem.objects.filter(campaign_id=obj.campaign_id, group=obj.group, included=True)
    )
    old = _old(obj) if event == "update" else None
    proposed = (
        calc.reference_criticality(
            [s.bia_criticality for s in systems], [b["code"] for b in snap["bia_scale"]]
        )
        or ""
    )
    if not obj.reference_criticality or (
        old is not None and obj.reference_criticality == old.reference_criticality_proposed
    ):
        obj.reference_criticality = proposed
    obj.reference_criticality_proposed = proposed
    obj.contains_ict_asset = any(
        set(s.regulatory_qualifications) & _qualified_scope_qualifications() for s in systems
    )
    auto = ", ".join(
        label(snap, "context_factors", f)
        for f in [c["code"] for c in snap["context_factors"]]
        if any(f in s.context_factors for s in systems)
    )
    if (
        old is not None
        and user is not None
        and obj.characterizing_factors != old.characterizing_factors
    ):
        obj.characterizing_factors_auto = False  # l'analista ha scritto il suo testo
    if event == "create" or obj.characterizing_factors_auto:
        obj.characterizing_factors, obj.characterizing_factors_auto = auto, True


@hooks.before_delete("campaign_group")
def _group_before_delete(obj, user):
    _require_open_campaign(obj.campaign)


@hooks.before_delete("campaign_system")
def _cs_before_delete(obj, user):
    _require_open_campaign(obj.campaign)


# --- valutazioni ---------------------------------------------------------------------------------------------------------------------------
AUTO_EXCLUSION = "Non applicabile: nessun sistema del gruppo presenta i fattori di contesto richiesti dallo scenario."


@hooks.before_save("risk_assessment")
def _assessment_before_save(obj, user, event):
    from .models import CampaignGroup, CampaignSystem

    _require_open_campaign(obj.campaign)
    sc, snap = obj.scenario, _snap(obj.campaign)
    dims = [d.lower() for d in (sc.cia_dimensions or [])]
    if sc.scope == "system":
        if obj.group_id is None:
            raise ApiError("assessment_group_required", 400)
        obj.target_type = "group"
    else:
        if obj.group_id is not None:
            raise ApiError("assessment_group_not_allowed", 400)
        obj.target_type = "organization"
    obj.name = f"{obj.group.group if obj.group_id else 'GME'} · {sc.code} {sc.name}"[:255]
    old = _old(obj) if event == "update" else None

    # applicabilità proposta (§5.5) ed effettiva: segue la proposta finché l'analista non la cambia
    if obj.group_id:
        systems = CampaignSystem.objects.filter(
            campaign_id=obj.campaign_id, group=obj.group.group, included=True
        )
        proposed = calc.propose_applicability(
            sc.applicability_factors, [s.context_factors for s in systems]
        )
    else:
        proposed = "applicable"
    default_now = calc.default_applicability(proposed)
    manual = (
        old is not None and obj.applicability != old.applicability
    )  # l'analista ha cambiato il valore: lo si rispetta
    follows = not manual and (
        old is None
        or not old.applicability
        or old.applicability == calc.default_applicability(old.applicability_proposed or proposed)
    )
    obj.applicability_proposed = proposed
    if not obj.applicability or follows:
        obj.applicability = default_now
        if default_now == "excluded" and not obj.exclusion_note.strip():
            obj.exclusion_note = AUTO_EXCLUSION
        elif default_now == "applicable" and obj.exclusion_note == AUTO_EXCLUSION:
            obj.exclusion_note = ""
    if obj.applicability == "excluded" and not obj.exclusion_note.strip():
        raise ApiError("exclusion_note_required", 400)

    # impatto proposto da criticità BIA (§5.6): effettivo = proposto finché non lo si cambia a mano
    if obj.group_id:
        ref = obj.group.reference_criticality
    else:
        order = [b["code"] for b in snap["bia_scale"]]
        ref = calc.reference_criticality(
            [
                g.reference_criticality
                for g in CampaignGroup.objects.filter(campaign_id=obj.campaign_id)
            ],
            order,
        )
    prop = calc.proposed_impact(ref, snap) or ""
    for d in "rid":
        used = d in dims
        old_prop = getattr(old, f"inherent_impact_{d}_proposed", "") if old else ""
        setattr(obj, f"inherent_impact_{d}_proposed", prop if used else "")
        cur = getattr(obj, f"inherent_impact_{d}")
        if not used:
            setattr(obj, f"inherent_impact_{d}", "")
            setattr(obj, f"current_impact_{d}", "")
        elif not cur or (old is not None and cur == old_prop and obj.status == "to_evaluate"):
            setattr(obj, f"inherent_impact_{d}", prop)

    for kind in ("inherent", "current"):
        impact = (
            calc.max_impact_code(
                [getattr(obj, f"{kind}_impact_{d}") for d in "rid" if d in dims], snap
            )
            or ""
        )
        score = calc.risk_score(getattr(obj, f"{kind}_probability"), impact, snap)
        setattr(obj, f"{kind}_impact", impact)
        setattr(obj, f"{kind}_score", score)
        setattr(obj, f"{kind}_band", calc.band_for(score, snap) or "")
    obj.above_threshold = calc.above_threshold(obj.current_score, snap)


@hooks.before_delete("risk_assessment")
def _assessment_before_delete(obj, user):
    _require_open_campaign(obj.campaign)


# --- piano e righe -----------------------------------------------------------------------------------------------------------------------------
@hooks.before_save("treatment_plan")
def _plan_before_save(obj, user, event):
    _require_open_campaign(obj.campaign)
    if event == "create":
        last = type(obj).objects.filter(campaign_id=obj.campaign_id).order_by("-revision").first()
        obj.revision = (last.revision + 1) if last else 1
    obj.name = f"Piano {obj.campaign.campaign_code} · rev. {obj.revision}"


@hooks.before_delete("treatment_plan")
def _plan_before_delete(obj, user):
    if obj.status not in ("draft", "in_review", ""):
        raise ApiError("plan_locked", 409)


def _owner_count(item) -> int:
    d = ConnectionDefinition.objects.filter(name="treatment-item-organization").first()
    return Connection.objects.filter(definition=d, from_id=item.pk).count() if d and item.pk else 0


@hooks.before_save("treatment_item")
def _item_before_save(obj, user, event):
    from .services import latest_action_due

    if obj.plan.status not in ("draft", "in_review", ""):
        raise ApiError("plan_locked", 409)
    _require_open_campaign(obj.plan.campaign)
    a, snap = obj.assessment, _snap(obj.plan.campaign)
    if a.campaign_id != obj.plan.campaign_id:
        raise ApiError("assessment_other_campaign", 400)
    obj.name = a.name
    obj.inherent_score, obj.current_score, obj.current_band = (
        a.inherent_score,
        a.current_score,
        a.current_band,
    )
    dims = [d.lower() for d in (a.scenario.cia_dimensions or [])]
    rules = snap.get("treatment_options", {}).get(obj.option or "", {}) or {}
    if rules.get("expected_equals_current"):  # es. «accettare»: il residuo atteso è quello attuale
        obj.expected_probability = a.current_probability
        for d in "rid":
            setattr(obj, f"expected_impact_{d}", getattr(a, f"current_impact_{d}"))
    for d in "rid":
        if d not in dims:
            setattr(obj, f"expected_impact_{d}", "")
    impact = (
        calc.max_impact_code(
            [getattr(obj, f"expected_impact_{d}") for d in "rid" if d in dims], snap
        )
        or ""
    )
    score = calc.risk_score(obj.expected_probability, impact, snap)
    obj.expected_impact, obj.expected_score, obj.expected_band = (
        impact,
        score,
        calc.band_for(score, snap) or "",
    )
    if obj.pk:
        obj.implementation_date_proposed = latest_action_due(obj)
        if not obj.implementation_date:
            obj.implementation_date = obj.implementation_date_proposed


@hooks.before_delete("treatment_item")
def _item_before_delete(obj, user):
    if obj.plan.status not in ("draft", "in_review"):
        raise ApiError("plan_locked", 409)
    if (
        obj.mandatory
        and obj.assessment.applicability == "applicable"
        and obj.assessment.above_threshold
    ):
        raise ApiError("item_mandatory", 409)


# --- propagazione: modifiche a monte ricalcolano a valle -------------------------------------------------------------------------------------
@hooks.on_write("campaign_system")
def _after_system_change(spec, obj, user, event):
    from . import services

    if services.batching():
        return
    if obj.campaign.status in ("in_progress", "plan_submitted") and event in (
        "create",
        "update",
        "delete",
    ):
        services.sync_groups(obj.campaign, user)
        services.recompute_assessments(obj.campaign, user)


@hooks.on_write("campaign_group")
def _after_group_change(spec, obj, user, event):
    from . import services

    if services.batching():
        return
    if (
        event == "update"
        and obj.campaign.status in ("in_progress", "plan_submitted")
        and user is not None
    ):
        services.recompute_assessments(
            obj.campaign, user
        )  # criticità di riferimento modificata → impatti proposti


@hooks.on_write("risk_assessment")
def _after_assessment_change(spec, obj, user, event):
    from . import services

    if services.batching() or event == "delete":
        return
    services.sync_open_plans(obj.campaign, user)


@hooks.before_save("risk_scenario")
def _scenario_before_save(obj, user, event):
    """Un salvataggio manuale dello scenario convalida i fattori di applicabilità proposti dal seed."""
    if event == "update" and user is not None:
        obj.factors_to_verify = False
