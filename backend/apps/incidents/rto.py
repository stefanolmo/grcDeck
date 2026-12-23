"""Indisponibilità oltre l'RTO → incidente da notificare (§10.5).

L'RTO applicabile segue la regola prudenziale (minimo tra gli RTO toccati, §20.1quater: punto aperto, isolata in
``apps.bcm.calculations.applicable_rto``). Al superamento GRaCe **propone** l'incidente significativo NIS: lo conferma l'analista."""

from __future__ import annotations

from datetime import datetime, timedelta

from django.utils import timezone

from apps.bcm import calculations as calc
from apps.bcm.calculations import format_minutes
from apps.core.exceptions import ApiError
from apps.entities import services as entity_services
from apps.entities.registry import get_spec
from apps.jobs.registry import job, register_schedule
from apps.notifications.kinds import Kind, register_kind
from apps.notifications.services import notify

from . import services
from .models import Incident, IncidentActivityImpact

register_kind(Kind("rto_breach", mandatory=True, default_email="immediate"))
WARN_MINUTES = 30  # avviso ai responsabili prima del superamento


def compute(impact: IncidentActivityImpact, at: datetime | None = None) -> dict:
    """RTO applicabile, momento del superamento e se è superato (in corso: rispetto ad ora; concluso: dalla durata)."""
    at = at or timezone.now()
    a = impact.activity
    start = impact.outage_start
    if start is None:
        return {
            "applicable_rto": None,
            "rto_basis": {},
            "rto_breach_at": None,
            "rto_breached": False,
        }
    end = impact.outage_end or max(at, start)
    rto, basis = calc.applicable_rto(
        a.sl_homogeneous,
        a.rto_single,
        a.rto_outside,
        a.critical_windows or [],
        timezone.localtime(start),
        timezone.localtime(end),
    )
    if not rto:
        return {
            "applicable_rto": None,
            "rto_basis": basis,
            "rto_breach_at": None,
            "rto_breached": False,
        }
    breach_at = start + timedelta(minutes=rto)
    breached = (end - start) > timedelta(minutes=rto)
    return {
        "applicable_rto": rto,
        "rto_basis": basis,
        "rto_breach_at": breach_at.isoformat(),
        "rto_breached": breached,
    }


def refresh(impact: IncidentActivityImpact, at: datetime | None = None) -> IncidentActivityImpact:
    values = compute(impact, at)
    return entity_services.set_computed(
        get_spec("incident_activity_impact"), impact, values, note="rto"
    )


def proposal_for(inc: Incident) -> dict | None:
    """Proposta di significatività: la prima indisponibilità (per momento di superamento) oltre l'RTO, non ancora scartata."""
    state = inc.rto_proposal or {}
    dismissed = set(state.get("dismissed", []))
    breached = [
        i
        for i in inc.activity_impacts.select_related("activity").order_by("rto_breach_at")
        if i.rto_breached and str(i.pk) not in dismissed
    ]
    if not breached or inc.significant_nis:
        return None
    i = breached[0]
    breach_at = i.rto_breach_at
    base = inc.detected_at or breach_at
    awareness = max(base, breach_at) if base else breach_at
    return {
        "impact": str(i.pk),
        "activity": i.activity.name,
        "rto": i.applicable_rto,
        "breach_at": breach_at.isoformat(),
        "awareness_at": awareness.isoformat(),
        "rationale": f"Indisponibilità di {i.activity.name} oltre l'RTO di {format_minutes(i.applicable_rto)}.",
    }


def evaluate(inc: Incident, *, notify_users: bool = True) -> None:
    """Aggiorna la proposta sull'incidente; la prima volta che compare avvisa chi gestisce l'incidente."""
    inc.refresh_from_db()
    current = inc.rto_proposal or {}
    prop = proposal_for(inc)
    state = {"dismissed": current.get("dismissed", [])}
    if prop:
        state["proposal"] = prop
    if state == current:
        return
    entity_services.set_computed(get_spec("incident"), inc, {"rto_proposal": state}, note="rto")
    if prop and notify_users and (current.get("proposal") or {}).get("impact") != prop["impact"]:
        for u in services.recipients(inc):
            notify(
                u,
                "rto_breach",
                title={
                    "it": f"RTO superato: {prop['activity']} ({inc.name}). Valuta se l'incidente è significativo ai sensi NIS.",
                    "en": f"RTO exceeded: {prop['activity']} ({inc.name}). Assess whether the incident is significant under NIS.",
                },
                link=f"/incidents/incidents?open={inc.pk}",
            )


def apply_proposal(inc: Incident, user) -> Incident:
    """Conferma: l'incidente diventa significativo NIS, con motivazione e momento di conoscenza proposti (da lì parte il countdown)."""
    prop = (inc.rto_proposal or {}).get("proposal")
    if not prop:
        raise ApiError("no_rto_proposal", 409)
    updated = entity_services.update(
        get_spec("incident"),
        inc,
        user,
        fields={
            "significant_nis": True,
            "significance_rationale": prop["rationale"],
            "awareness_at": prop["awareness_at"],
        },
    )
    evaluate(updated, notify_users=False)  # confermata: la proposta non serve più
    return updated


def dismiss_proposal(inc: Incident) -> None:
    state = inc.rto_proposal or {}
    prop = state.get("proposal")
    if not prop:
        raise ApiError("no_rto_proposal", 409)
    new = {"dismissed": [*state.get("dismissed", []), prop["impact"]]}
    entity_services.set_computed(get_spec("incident"), inc, {"rto_proposal": new}, note="rto")


def suggestions(inc: Incident) -> list[dict]:
    """Attività e servizi proposti dai sistemi coinvolti (dipendenze a cascata, §12.8), non ancora registrati."""
    from django.apps import apps as django_apps

    if not django_apps.is_installed(
        "apps.bcm"
    ):  # modulo Continuità spento: nessuna proposta dalle dipendenze
        return []
    from apps.bcm import derived

    sspec, pspec = get_spec("system"), get_spec("process")
    have = set(inc.activity_impacts.values_list("activity_id", flat=True))
    system_ids = services.linked_ids("incident-system", inc.pk)
    served = derived.served_activities(system_ids)
    systems = {s.pk: s for s in sspec.model.objects.filter(pk__in=system_ids)}
    out: dict = {}
    for sid, acts in served.items():
        for a in acts:
            if a.pk in have:
                continue
            row = out.setdefault(
                a.pk,
                {
                    "id": str(a.pk),
                    "code": pspec.code(a.incremental_id),
                    "name": a.name,
                    "rto_reference": a.rto_reference,
                    "via": [],
                },
            )
            row["via"].append(systems[sid].name)
    return sorted(
        out.values(), key=lambda r: (r["rto_reference"] is None, r["rto_reference"] or 0, r["code"])
    )


def watch(at: datetime | None = None) -> None:
    """Ogni 5 minuti, per le indisponibilità in corso: riallinea l'RTO (può scendere se tocca altre fasce), avvisa prima del
    superamento e al superamento, propone la significatività."""
    at = at or timezone.now()
    qs = (
        IncidentActivityImpact.objects.filter(outage_end__isnull=True, outage_start__isnull=False)
        .exclude(incident__status="closed")
        .select_related("incident", "activity")
    )
    for impact in qs:
        impact = refresh(impact, at)
        impact.refresh_from_db()
        inc = impact.incident
        if impact.rto_breach_at and not impact.rto_breached:
            left = (impact.rto_breach_at - at).total_seconds() / 60
            if 0 <= left <= WARN_MINUTES and impact.warned_at is None:
                IncidentActivityImpact.objects.filter(pk=impact.pk).update(warned_at=at)
                for u in services.recipients(inc):
                    notify(
                        u,
                        "rto_breach",
                        title={
                            "it": f"Superamento RTO tra {int(left)} minuti: {impact.activity.name} ({inc.name})",
                            "en": f"RTO exceeded in {int(left)} minutes: {impact.activity.name} ({inc.name})",
                        },
                        link=f"/incidents/incidents?open={inc.pk}",
                    )
        evaluate(inc)


@job("incidents.rto_watch")
def watch_job(payload=None):
    watch()


register_schedule("incidents.rto_watch", "incidents.rto_watch", every_seconds=300)
