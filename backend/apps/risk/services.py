"""Servizi del modulo Rischi: snapshot, avvio campagna, gruppi, valutazioni, piano di trattamento (specifica §5)."""

from __future__ import annotations

from django.db import transaction

from apps.catalogs import queries
from apps.core.exceptions import ApiError
from apps.entities import services
from apps.entities.models import Connection, ConnectionDefinition
from apps.entities.registry import get_spec

from . import calculations as calc

_BATCH = [0]


class batch:
    """Sospende la propagazione a valle (gruppi, valutazioni, righe di piano) durante operazioni massive;
    chi lo usa ricalcola una sola volta alla fine."""

    def __enter__(self):
        _BATCH[0] += 1

    def __exit__(self, *exc):
        _BATCH[0] -= 1


def batching() -> bool:
    return _BATCH[0] > 0


# --- snapshot dei cataloghi (§5.3) ---------------------------------------------------------------------------------------
def snapshot_catalogs() -> dict:
    """Congela i dati da cui dipendono i calcoli: una campagna chiusa resta leggibile anche se l'admin cambia i cataloghi."""

    def lst(key, *fields):
        return [
            {"code": i.code, **{f: i.data.get(f) for f in fields}}
            for i in queries.items(key, active_only=False)
        ]

    labels = {
        k: {i.code: i.labels for i in queries.items(k, active_only=False)}
        for k in (
            "probability_scale",
            "impact_scale",
            "risk_bands",
            "homogeneous_groups",
            "context_factors",
            "bia_scale",
            "treatment_options",
            "regulatory_qualifications",
            "action_priorities",
        )
    }
    thr = queries.get("acceptance_threshold", "threshold")
    return {
        "probability_scale": lst("probability_scale", "value"),
        "impact_scale": lst("impact_scale", "value"),
        "risk_bands": lst("risk_bands", "min", "max", "tone", "action_priority"),
        "threshold": thr.data.get("score", 0) if thr else 0,
        "context_factors": lst("context_factors"),
        "homogeneous_groups": lst("homogeneous_groups", "rule_factor", "rule_priority"),
        "bia_scale": lst("bia_scale"),
        "bia_impact_map": {
            i.code: i.data.get("impact") for i in queries.items("bia_impact_map", active_only=False)
        },
        "treatment_options": {
            i.code: {
                k: i.data.get(k)
                for k in ("measures", "rationale_required", "expected_equals_current")
            }
            for i in queries.items("treatment_options", active_only=False)
        },
        "action_priorities": [
            i.code for i in queries.items("action_priorities", active_only=False)
        ],
        "labels": labels,
    }


def snap_of(campaign) -> dict:
    """Snapshot della campagna; in bozza (senza snapshot) valgono i cataloghi correnti."""
    return campaign.scale_snapshot or snapshot_catalogs()


def label(snap: dict, catalog: str, code: str | None, lang: str = "it") -> str:
    labels = (snap.get("labels", {}).get(catalog, {}) or {}).get(code or "", {})
    return labels.get(lang) or labels.get("it") or (code or "")


# --- gruppi ----------------------------------------------------------------------------------------------------------------
def group_systems(group) -> list:
    from .models import CampaignSystem

    return list(
        CampaignSystem.objects.filter(
            campaign_id=group.campaign_id, group=group.group, included=True
        )
    )


def sync_groups(campaign, user=None) -> dict:
    """Crea i gruppi mancanti (uno per gruppo del catalogo con almeno un sistema incluso) e ricalcola i derivati."""
    from .models import CampaignGroup, CampaignSystem

    spec = get_spec("campaign_group")
    used = set(
        CampaignSystem.objects.filter(campaign=campaign, included=True)
        .exclude(group="")
        .values_list("group", flat=True)
    )
    existing = {g.group: g for g in CampaignGroup.objects.filter(campaign=campaign)}
    created = 0
    for code in sorted(used):
        if code not in existing:
            existing[code] = services.create(
                spec, user, name="-", fields={"campaign": str(campaign.pk), "group": code}
            )
            created += 1
    for g in existing.values():
        services.update(spec, g, user)  # before_save ricalcola criticità, fattori e flag ICT
    return {"created": created, "groups": len(existing)}


def recompute_assessments(campaign, user=None) -> int:
    """Riallinea proposte e punteggi di tutte le valutazioni della campagna (dopo modifiche a sistemi o gruppi)."""
    from .models import RiskAssessment

    spec = get_spec("risk_assessment")
    n = 0
    with batch():
        for a in RiskAssessment.objects.filter(campaign=campaign):
            before = a.version
            services.update(spec, a, user)
            n += a.version != before
    sync_open_plans(campaign, user)
    return n


def sync_open_plans(campaign, user=None):
    from .models import TreatmentPlan

    for plan in TreatmentPlan.objects.filter(campaign=campaign, status__in=["draft", "in_review"]):
        sync_items(plan, user)


# --- avvio e rigenerazione -------------------------------------------------------------------------------------------------------
@transaction.atomic
def start_campaign(campaign, user) -> dict:
    """Congela i cataloghi e porta nel perimetro i sistemi in esercizio dell'Inventario, poi crea i gruppi."""
    from .models import CampaignSystem

    spec = get_spec("risk_campaign")
    services.set_computed(spec, campaign, {"scale_snapshot": snapshot_catalogs()}, note="snapshot")
    campaign.refresh_from_db()
    sys_spec, cs_spec = get_spec("system"), get_spec("campaign_system")
    have = set(CampaignSystem.objects.filter(campaign=campaign).values_list("system_id", flat=True))
    added = 0
    with batch():
        for s in sys_spec.model.objects.filter(status__in=["in_esercizio", ""]).order_by(
            "incremental_id"
        ):
            if s.pk in have:
                continue
            services.create(
                cs_spec,
                user,
                name=s.name,
                fields={"campaign": str(campaign.pk), "system": str(s.pk), **system_snapshot(s)},
            )
            added += 1
    out = sync_groups(campaign, user)
    return {"systems": added, **out}


def system_snapshot(system) -> dict:
    return {
        "system_type": system.system_type or None,
        "bia_criticality": system.bia_criticality or None,
        "regulatory_qualifications": list(system.regulatory_qualifications),
        "context_factors": list(system.context_factors),
        "operation_types": list(system.operation_types),
    }


@transaction.atomic
def reacquire_system(cs, user, factors: bool = False):
    """«Riacquisisci»: aggiorna lo snapshot dai dati correnti dell'Inventario (i fattori solo se richiesto)."""
    if cs.system is None:
        raise ApiError("campaign_system_without_source", 409)
    data = {**system_snapshot(cs.system), "to_review": False}
    if not factors:
        data.pop("context_factors")
    services.update(get_spec("campaign_system"), cs, user, name=cs.system.name, fields=data)
    sync_groups(cs.campaign, user)
    recompute_assessments(cs.campaign, user)


@transaction.atomic
def push_factors_to_system(cs, user):
    """«Riporta sul Sistema»: i fattori scelti nella campagna diventano quelli del sistema dell'Inventario."""
    if cs.system is None:
        raise ApiError("campaign_system_without_source", 409)
    services.update(
        get_spec("system"), cs.system, user, fields={"context_factors": list(cs.context_factors)}
    )


@transaction.atomic
def generate_assessments(campaign, user) -> dict:
    """Fase 5: una valutazione per (gruppo × scenario di sistema attivo) e una per ogni scenario trasversale (GME)."""
    from .models import CampaignGroup, RiskAssessment, RiskScenario

    spec = get_spec("risk_assessment")
    have = set(
        RiskAssessment.objects.filter(campaign=campaign).values_list("scenario_id", "group_id")
    )
    created = 0
    scenarios = list(RiskScenario.objects.filter(active=True).order_by("code"))
    groups = [g for g in CampaignGroup.objects.filter(campaign=campaign) if group_systems(g)]
    with batch():
        for sc in scenarios:
            targets = groups if sc.scope == "system" else [None]
            for g in targets:
                if (sc.pk, g.pk if g else None) in have:
                    continue
                fields = {"campaign": str(campaign.pk), "scenario": str(sc.pk)}
                if g:
                    fields["group"] = str(g.pk)
                services.create(spec, user, name="-", fields=fields)
                created += 1
    sync_open_plans(campaign, user)
    return {"created": created, "total": RiskAssessment.objects.filter(campaign=campaign).count()}


def active_assessments(campaign):
    """Valutazioni che contano: i gruppi senza più sistemi inclusi non sono obbligatori."""
    from .models import RiskAssessment

    out = []
    for a in RiskAssessment.objects.filter(campaign=campaign).select_related("group", "scenario"):
        if a.group_id and not group_systems(a.group):
            continue
        out.append(a)
    return out


# --- piano di trattamento ----------------------------------------------------------------------------------------------------------
def _def(name):
    return ConnectionDefinition.objects.filter(name=name).first()


def item_links(item) -> tuple[list, list]:
    """(id organizzazioni owner, id azioni collegate) di una riga."""
    d_org, d_act = _def("treatment-item-organization"), _def("treatment-item-action")
    owners = (
        list(
            Connection.objects.filter(definition=d_org, from_id=item.pk).values_list(
                "to_id", flat=True
            )
        )
        if d_org
        else []
    )
    actions = (
        list(
            Connection.objects.filter(definition=d_act, from_id=item.pk).values_list(
                "to_id", flat=True
            )
        )
        if d_act
        else []
    )
    return owners, actions


def latest_action_due(item):
    spec = get_spec("action")
    _, actions = item_links(item)
    return (
        calc.default_implementation_date(
            spec.model.objects.filter(pk__in=actions).values_list("due_date", flat=True)
        )
        if spec
        else None
    )


@transaction.atomic
def ensure_plan(campaign, user):
    """Piano della campagna (revisione 1 alla prima chiamata); ritorna il piano più recente."""
    from .models import TreatmentPlan

    plan = TreatmentPlan.objects.filter(campaign=campaign).order_by("-revision").first()
    if plan is None:
        plan = services.create(
            get_spec("treatment_plan"), user, name="-", fields={"campaign": str(campaign.pk)}
        )
    return plan


@transaction.atomic
def sync_items(plan, user=None) -> dict:
    """Righe obbligatorie per i rischi applicabili sopra soglia; aggiorna i dati copiati finché il piano è modificabile."""
    from .models import TreatmentItem

    if plan.status not in ("draft", "in_review"):
        raise ApiError("plan_locked", 409)
    spec = get_spec("treatment_item")
    have = {i.assessment_id: i for i in TreatmentItem.objects.filter(plan=plan)}
    created = 0
    for a in active_assessments(plan.campaign):
        mandatory = a.applicability == "applicable" and a.above_threshold
        item = have.get(a.pk)
        if item is None and mandatory:
            item = services.create(
                spec,
                user,
                name="-",
                fields={"plan": str(plan.pk), "assessment": str(a.pk)},
                internal_fields={"mandatory": True},
            )
            created += 1
        elif item is not None:
            services.update(
                spec, item, user
            )  # before_save ricopia punteggi e ricalcola il residuo atteso
            if item.mandatory != mandatory:
                services.set_computed(spec, item, {"mandatory": mandatory}, note="plan-sync")
    recompute_ranks(plan)
    return {"created": created, "items": TreatmentItem.objects.filter(plan=plan).count()}


def recompute_ranks(plan):
    """Priorità (§5.7.1) e data di implementazione proposta; si propaga alle azioni collegate. Non versiona le righe."""
    from .models import TreatmentItem

    items = list(TreatmentItem.objects.filter(plan=plan).select_related("assessment__scenario"))
    ranks = calc.rank_items(
        [
            {
                "id": i.pk,
                "current_score": i.current_score,
                "inherent_score": i.inherent_score,
                "scenario_code": i.assessment.scenario.code,
            }
            for i in items
        ]
    )
    for i in items:
        due = latest_action_due(i)
        TreatmentItem.objects.filter(pk=i.pk).update(
            priority_rank=ranks[i.pk], implementation_date_proposed=due
        )
    sync_action_priorities(plan)


def sync_action_priorities(plan):
    """Le azioni ereditano la priorità della riga (la più alta se collegate a più righe), dalla fascia del residuo attuale."""
    from .models import TreatmentItem

    snap = snap_of(plan.campaign)
    order = snap.get("action_priorities", [])
    pos = {c: n for n, c in enumerate(order)}
    act_spec = get_spec("action")
    best: dict = {}
    for i in TreatmentItem.objects.filter(plan=plan):
        pr = calc.band_priority(i.current_band, snap)
        if pr is None:
            continue
        for aid in item_links(i)[1]:
            if aid not in best or pos.get(pr, 99) < pos.get(best[aid], 99):
                best[aid] = pr
    from apps.tasks.actions import set_inherited_priority

    for aid, pr in best.items():
        a = act_spec.model.objects.filter(pk=aid).first()
        if a is not None and a.status not in ("verified", "cancelled"):
            set_inherited_priority(a, pr)


def item_view(item) -> dict:
    owners, actions = item_links(item)
    return {
        "option": item.option,
        "rationale": item.rationale,
        "measures": len(actions),
        "owners": len(owners),
        "expected_score": item.expected_score,
        "current_score": item.current_score,
        "implementation_date": item.implementation_date,
        "latest_action_due": latest_action_due(item),
    }


def plan_problems(plan) -> list[dict]:
    """Cosa impedisce l'invio del piano agli Organi (§5.8)."""
    from .models import TreatmentItem

    snap = snap_of(plan.campaign)
    problems = []
    for a in active_assessments(plan.campaign):
        if a.applicability == "applicable" and a.status == "to_evaluate":
            problems.append({"type": "assessment_not_evaluated", "id": str(a.pk), "name": a.name})
    mandatory = {
        a.pk
        for a in active_assessments(plan.campaign)
        if a.applicability == "applicable" and a.above_threshold
    }
    items = {i.assessment_id: i for i in TreatmentItem.objects.filter(plan=plan)}
    for aid in mandatory - set(items):
        problems.append({"type": "item_missing", "id": str(aid), "name": ""})
    for i in items.values():
        if i.assessment_id not in mandatory and not i.option:
            continue  # riga facoltativa lasciata vuota: non blocca
        for code in calc.validate_item(
            snap.get("treatment_options", {}).get(i.option), item_view(i)
        ):
            problems.append({"type": code, "id": str(i.pk), "name": i.name})
    return problems


@transaction.atomic
def new_revision(plan, user):
    """Nuova revisione (bozza) di un piano già inviato/approvato: copia righe, proprietari e misure."""
    from .models import TreatmentItem, TreatmentPlan

    if plan.campaign.status == "closed":
        raise ApiError("campaign_closed", 409)
    if plan.status not in ("submitted", "approved"):
        raise ApiError("plan_revision_not_allowed", 409)
    if TreatmentPlan.objects.filter(
        campaign=plan.campaign, status__in=["draft", "in_review"]
    ).exists():
        raise ApiError("plan_revision_exists", 409)
    spec, ispec = get_spec("treatment_plan"), get_spec("treatment_item")
    new = services.create(spec, user, name="-", fields={"campaign": str(plan.campaign_id)})
    for i in TreatmentItem.objects.filter(plan=plan):
        owners, actions = item_links(i)
        fields = {
            "plan": str(new.pk),
            "assessment": str(i.assessment_id),
            "option": i.option or None,
            "rationale": i.rationale,
            "implementation_date": i.implementation_date.isoformat()
            if i.implementation_date
            else None,
            "expected_probability": i.expected_probability or None,
        }
        for d in "rid":
            fields[f"expected_impact_{d}"] = getattr(i, f"expected_impact_{d}") or None
        conn = {
            "treatment-item-organization": [str(x) for x in owners],
            "treatment-item-action": [str(x) for x in actions],
        }
        services.create(
            ispec,
            user,
            name="-",
            fields=fields,
            internal_fields={"mandatory": i.mandatory},
            connections_payload=conn,
        )
    sync_items(new, user)
    return new


# --- proposta di misure dai requisiti (§5.7) --------------------------------------------------------------------------------------------
def candidate_requirements(item) -> list[dict]:
    """Requisiti collegati allo scenario (diretti prima, poi di supporto) non attuati o parzialmente attuati.
    Per il gruppo della riga vale l'eccezione, se c'è, al posto dello stato GME."""
    from apps.compliance.models import RequirementException, RequirementStatus, RiskRequirementLink

    a = item.assessment
    group_code = a.group.group if a.group_id else None
    out = []
    links = RiskRequirementLink.objects.filter(scenario=a.scenario).select_related(
        "requirement__framework"
    )
    for lk in sorted(
        links,
        key=lambda x: (x.link_type != "direct", x.requirement.framework.name, x.requirement.name),
    ):
        req = lk.requirement
        if req.status_obsolete:
            continue
        st = RequirementStatus.objects.filter(requirement=req).first()
        state = st.state if st else None
        if st and group_code:
            exc = RequirementException.objects.filter(
                status=st, target_type="group", target=group_code
            ).first()
            if exc:
                state = exc.state
        if state in ("non_attuato", "parzialmente_attuato"):
            out.append(
                {
                    "requirement": str(req.pk),
                    "framework": req.framework.name,
                    "name": req.name,
                    "link_type": lk.link_type,
                    "state": state,
                }
            )
    return out


@transaction.atomic
def create_measures(item, requirement_ids: list[str], user) -> list:
    """Crea un'azione per ciascun requisito scelto, collegata alla riga (origine) e al requisito."""
    from apps.compliance.models import Requirement
    from apps.tasks import actions as logic

    if item.plan.status not in ("draft", "in_review"):
        raise ApiError("plan_locked", 409)
    cands = {c["requirement"] for c in candidate_requirements(item)}
    created = []
    owners, existing = item_links(item)
    for rid in requirement_ids:
        if rid not in cands:
            raise ApiError("invalid_measure_requirement", 400, value=rid)
        req = Requirement.objects.get(pk=rid)
        act = logic.create_from_origin(
            user,
            origin_type="treatment_item",
            origin_id=item.pk,
            title=f"{req.framework.name} {req.name}",
            action_type="misura_trattamento",
            description=req.description,
            connections_payload={"action-requirement": [str(req.pk)]},
        )
        created.append(act)
    if created:
        payload = [str(x) for x in existing] + [str(a.pk) for a in created]
        services.update(
            get_spec("treatment_item"), item, user, connections={"treatment-item-action": payload}
        )
        recompute_ranks(item.plan)
    return created
