"""Campagne BIA: avvio (schede per attività foglia), aggiunta di attività, chiusura (scrittura valori, sistemi, esiti), avanzamento."""

from __future__ import annotations

from datetime import date, time

from django.utils import timezone

from apps.accounts.models import User
from apps.core.exceptions import ApiError
from apps.entities import connections, scoping
from apps.entities import services as entity_services
from apps.entities.models import Connection, ConnectionDefinition
from apps.entities.registry import get_spec
from apps.jobs.registry import job, register_schedule
from apps.notifications.services import notify

from . import derived
from . import services as bcm_services
from .models import BiaCampaign, BiaRecord, BiaSystemResult

RECORD_FIELDS = (
    "sl_homogeneous",
    "critical_windows",
    "rto_single",
    "rto_outside",
    "rpo",
    "impact_table",
    "nis_macro_areas",
    "specific_regulations",
)


def current_campaign() -> BiaCampaign | None:
    return (
        BiaCampaign.objects.filter(status="in_progress")
        .order_by("-year", "-incremental_id")
        .first()
    )


def last_closed() -> BiaCampaign | None:
    return BiaCampaign.objects.filter(status="closed").order_by("-closed_at").first()


def _links_of(activity_id) -> list:
    d = ConnectionDefinition.objects.filter(name="system-process").first()
    if d is None:
        return []
    return list(
        Connection.objects.filter(definition=d, to_id=activity_id).values_list("from_id", flat=True)
    )


def _ancestors(activity) -> list:
    out, cur = [], activity
    while cur.parent_id:
        cur = type(activity).objects.get(pk=cur.parent_id)
        out.append(cur)
    return out


def suggested_systems(activity) -> list:
    """Sistemi collegati all'attività e (suggeriti) a quelle dei livelli superiori (§ decisione 3)."""
    ids = list(_links_of(activity.pk))
    for a in _ancestors(activity):
        ids += [s for s in _links_of(a.pk) if s not in ids]
    return ids


def create_record(campaign: BiaCampaign, activity, user=None, template: dict | None = None):
    """Crea la scheda di un'attività foglia, precompilata dai valori dell'attività (= ultima campagna chiusa) o da ``template``."""
    spec = get_spec("bia_record")
    src = template or {f: getattr(activity, f) for f in RECORD_FIELDS}
    if template is None:
        src["rto_single"] = activity.rto_single
    fields = {
        "campaign": str(campaign.pk),
        "activity": str(activity.pk),
        "owner_unit": str(activity.owner_unit_id) if activity.owner_unit_id else None,
        "owner": str(activity.owner_id) if activity.owner_id else None,
        **{
            k: v
            for k, v in src.items()
            if not k.startswith("_") and (v not in (None, [], {}) or k == "sl_homogeneous")
        },
    }
    systems = suggested_systems(activity) if template is None else template.get("_systems", [])
    return entity_services.create(
        spec,
        user,
        name=activity.name,
        fields=fields,
        connections_payload={"bia-record-system": [str(s) for s in systems]},
    )


def start(campaign: BiaCampaign, user, note: str = "") -> None:
    """Avvio (bozza → in corso): snapshot del perimetro e una scheda per ogni attività foglia attiva."""
    pspec = get_spec("process")
    leaves = list(
        pspec.model.objects.filter(is_leaf=True, status="attiva").order_by("incremental_id")
    )
    perimeter = []
    for a in leaves:
        perimeter.append(str(a.pk))
    entity_services.set_computed(
        get_spec("bia_campaign"), campaign, {"perimeter": perimeter}, note="perimeter"
    )
    campaign.refresh_from_db()
    for a in leaves:
        create_record(campaign, a, user)
    for u in User.objects.filter(pk__in={r.owner_id for r in campaign.records.all() if r.owner_id}):
        notify(
            u,
            "assignment",
            title={
                "it": f"Campagna BIA {campaign.code}: ci sono schede da compilare nella tua area",
                "en": f"BIA campaign {campaign.code}: there are records to fill in for your area",
            },
            link=f"/bcm/campaigns/{campaign.pk}",
        )


def ensure_record(activity) -> BiaRecord | None:
    """Durante una campagna in corso, le attività foglia nuove entrano automaticamente (§12.3)."""
    campaign = current_campaign()
    if campaign is None or not activity.is_leaf or activity.status != "attiva":
        return None
    existing = BiaRecord.objects.filter(campaign=campaign, activity=activity).first()
    if existing is not None:
        return existing
    parent_record = None
    if activity.parent_id:
        parent_record = BiaRecord.objects.filter(
            campaign=campaign, activity_id=activity.parent_id
        ).first()
    template = None
    if (
        parent_record is not None
    ):  # il padre era una foglia con scheda: i figli partono dai suoi valori
        template = {f: getattr(parent_record, f) for f in RECORD_FIELDS}
        template["_systems"] = _link_systems_of_record(parent_record)
    return create_record(campaign, activity, None, template)


def supersede(record: BiaRecord) -> None:
    if not record.superseded:
        entity_services.set_computed(
            get_spec("bia_record"), record, {"superseded": True}, note="superseded"
        )


# --- chiusura ---------------------------------------------------------------------------------------------------------------
def _link_systems_of_record(rec: BiaRecord) -> list:
    d = ConnectionDefinition.objects.filter(name="bia-record-system").first()
    if d is None:
        return []
    return list(
        Connection.objects.filter(definition=d, from_id=rec.pk).values_list("to_id", flat=True)
    )


def close(campaign: BiaCampaign, user, note: str = "") -> None:
    """Chiusura: scrive i valori sulle attività, aggrega i livelli superiori, ricalcola i sistemi e salva l'esito nella campagna."""
    pspec, sspec = get_spec("process"), get_spec("system")
    now = timezone.now()
    source = {"campaign": str(campaign.pk), "code": campaign.code, "closed_at": now.isoformat()}
    entity_services.set_computed(
        get_spec("bia_campaign"), campaign, {"closed_at": now.isoformat()}, note="closed"
    )
    campaign.refresh_from_db()
    for rec in campaign.records.filter(superseded=False).select_related("activity"):
        a = rec.activity
        values = {
            "sl_homogeneous": rec.sl_homogeneous,
            "critical_windows": rec.critical_windows,
            "rto_single": rec.rto_single,
            "rto_outside": rec.rto_outside,
            "rto_reference": rec.rto_reference,
            "rpo": rec.rpo,
            "impact_table": rec.impact_table,
            "nis_macro_areas": rec.nis_macro_areas,
            "specific_regulations": rec.specific_regulations,
            "bia_source": source,
        }
        entity_services.set_computed(pspec, a, values, note="bia")
        # responsabile e area: se la scheda li ha cambiati vale la scheda
        a.refresh_from_db()
        if (a.owner_unit_id, a.owner_id) != (rec.owner_unit_id, rec.owner_id):
            entity_services.set_computed(
                pspec,
                a,
                {
                    "owner_unit": str(rec.owner_unit_id) if rec.owner_unit_id else None,
                    "owner": str(rec.owner_id) if rec.owner_id else None,
                },
                note="bia",
            )
        connections.apply(
            "process", a.pk, {"system-process": [str(s) for s in _link_systems_of_record(rec)]}
        )
    derived.recompute_nodes()
    systems = list(sspec.model.objects.exclude(status="dismesso"))
    derived.recompute_relevance([s.pk for s in sspec.model.objects.all()])
    bcm_services.apply_official(
        [s.pk for s in systems], {"id": str(campaign.pk), "code": campaign.code}
    )
    store_system_results(campaign)
    notify_closed(campaign)
    flag_risk_campaigns(user)


def store_system_results(campaign: BiaCampaign) -> None:
    """Congela le righe di riepilogo per sistema (§12.6ter) con il dettaglio del calcolo."""
    campaign.system_results.all().delete()
    sspec, pspec = get_spec("system"), get_spec("process")
    served = derived.served_activities([s.pk for s in sspec.model.objects.all()])
    rows = []
    for s in sspec.model.objects.exclude(status="dismesso"):
        acts = served.get(s.pk, [])
        rpos = [a.rpo for a in acts if a.rpo is not None]
        rtos = [a.rto_reference for a in acts if a.rto_reference is not None]
        quals = set(s.regulatory_qualifications or [])
        rows.append(
            BiaSystemResult(
                campaign=campaign,
                system_id=s.pk,
                system_code=sspec.code(s.incremental_id),
                system_name=s.name,
                criticality=s.bia_criticality or "",
                criticality_source=s.bia_criticality_source or "",
                detail=s.bia_detail or {},
                served=[
                    {
                        "id": str(a.pk),
                        "code": pspec.code(a.incremental_id),
                        "name": a.name,
                        "rto_reference": a.rto_reference,
                        "rpo": a.rpo,
                    }
                    for a in acts
                ],
                rto_min=min(rtos) if rtos else None,
                rpo_min=min(rpos) if rpos else None,
                psnc="BENE_ICT" in quals,
                nis2="SIGNIFICATIVO" in quals,
                relevance_category=s.relevance_category or "",
                mitigation_level=s.mitigation_level_applied or "",
            )
        )
    BiaSystemResult.objects.bulk_create(rows)


def flag_risk_campaigns(user) -> int:
    """«Nuova BIA disponibile: riacquisisci» (§12.3 punto 4): nelle campagne di rischio aperte segna i sistemi la cui criticità è cambiata."""
    from django.apps import apps as django_apps

    if not django_apps.is_installed("apps.risk"):
        return 0
    from apps.risk.models import CampaignSystem

    spec = get_spec("campaign_system")
    flagged = 0
    qs = CampaignSystem.objects.filter(
        campaign__status__in=("draft", "in_progress"), included=True, system__isnull=False
    ).select_related("system", "campaign")
    campaigns_hit: dict = {}
    for cs in qs:
        if (cs.bia_criticality or "") != (cs.system.bia_criticality or "") and not cs.to_review:
            entity_services.set_computed(spec, cs, {"to_review": True}, note="bia")
            flagged += 1
            campaigns_hit[cs.campaign_id] = cs.campaign
    for rc in campaigns_hit.values():
        for u in User.objects.filter(is_active=True, role__in=("ciso", "risk_analyst")):
            notify(
                u,
                "state_change",
                title={
                    "it": f"Nuova BIA disponibile: riacquisisci i sistemi nella campagna di rischio {rc.name}",
                    "en": f"New BIA available: re-acquire the systems in the risk campaign {rc.name}",
                },
                link=f"/risk/campaigns/{rc.pk}",
            )
    return flagged


def notify_closed(campaign: BiaCampaign) -> None:
    users = {r.owner_id for r in campaign.records.all() if r.owner_id}
    if campaign.coordinator_id:
        users.add(campaign.coordinator_id)
    for u in User.objects.filter(pk__in=users, is_active=True):
        notify(
            u,
            "state_change",
            title={
                "it": f"Campagna BIA {campaign.code} chiusa: valori e criticità dei sistemi aggiornati",
                "en": f"BIA campaign {campaign.code} closed: values and system criticality updated",
            },
            link=f"/bcm/campaigns/{campaign.pk}",
        )


# --- avanzamento per area ---------------------------------------------------------------------------------------------------
def progress(campaign: BiaCampaign, user=None) -> dict:
    """Avanzamento (da compilare / in compilazione / convalidate) per area e responsabile."""
    spec = get_spec("bia_record")
    qs = campaign.records.filter(superseded=False).select_related("owner_unit", "owner")
    if user is not None:
        qs = scoping.restrict(qs, spec, user, "view")
    areas: dict = {}
    totals = {"to_fill": 0, "filling": 0, "validated": 0}
    for r in qs:
        key = str(r.owner_unit_id or "")
        a = areas.setdefault(
            key,
            {
                "unit_id": key or None,
                "unit": r.owner_unit.name if r.owner_unit_id else None,
                "owners": {},
                "to_fill": 0,
                "filling": 0,
                "validated": 0,
            },
        )
        a[r.status or "to_fill"] += 1
        totals[r.status or "to_fill"] += 1
        if r.owner_id:
            a["owners"][str(r.owner_id)] = r.owner.full_name or r.owner.email
    out = []
    for a in areas.values():
        a["owners"] = [{"id": k, "name": v} for k, v in a["owners"].items()]
        a["total"] = a["to_fill"] + a["filling"] + a["validated"]
        out.append(a)
    out.sort(key=lambda x: (x["unit"] is None, x["unit"] or ""))
    total = sum(totals.values())
    return {"areas": out, "totals": {**totals, "total": total}}


# --- aggiunta di attività dalla pagina della campagna -------------------------------------------------------------------------
def add_activity(
    campaign: BiaCampaign, user, *, name: str, parent=None, kind=None, owner_unit=None
):
    if campaign.status == "closed":
        raise ApiError("bia_campaign_closed", 409)
    spec = get_spec("process")
    fields = {"kind": kind or None, "owner_unit": owner_unit or None}
    conns = {f"process-children{connections.REV}": [str(parent)]} if parent else None
    obj = entity_services.create(
        spec,
        user,
        name=name,
        fields={k: v for k, v in fields.items() if v},
        connections_payload=conns,
    )
    obj.refresh_from_db()
    return obj


def due_soon(campaign: BiaCampaign, day: date) -> bool:
    return bool(campaign.due_date and 0 <= (campaign.due_date - day).days <= 7)


def reminders(day: date | None = None) -> None:
    """Solleciti ai responsabili delle schede non convalidate: a 7 giorni dalla scadenza e alla scadenza superata (una volta ciascuno)."""
    day = day or timezone.localdate()
    c = current_campaign()
    if c is None or c.due_date is None:
        return
    for r in c.records.filter(superseded=False).exclude(status="validated").select_related("owner"):
        if not r.owner_id:
            continue
        link = f"/bcm/campaigns/{c.pk}"
        if day > c.due_date and r.overdue_notified_at is None:
            BiaRecord.objects.filter(pk=r.pk).update(overdue_notified_at=day)
            notify(
                r.owner,
                "overdue",
                title={
                    "it": f"Scheda BIA scaduta: {r.name}",
                    "en": f"BIA record overdue: {r.name}",
                },
                link=link,
            )
        elif 0 <= (c.due_date - day).days <= 7 and r.soon_notified_at is None:
            BiaRecord.objects.filter(pk=r.pk).update(soon_notified_at=day)
            left = (c.due_date - day).days
            notify(
                r.owner,
                "due_soon",
                title={
                    "it": f"Scheda BIA da convalidare entro {left} giorni: {r.name}",
                    "en": f"BIA record to validate within {left} days: {r.name}",
                },
                link=link,
            )


@job("bcm.reminders")
def reminders_job(payload=None):
    reminders()


register_schedule("bcm.reminders", "bcm.reminders", at_time=time(7, 45))
