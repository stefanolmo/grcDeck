"""Incidenti: regimi di notifica e countdown (§10.4), solleciti, proposte, azioni."""

from __future__ import annotations

from datetime import datetime, timedelta

from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.catalogs import queries
from apps.core.exceptions import ApiError
from apps.entities import services as entity_services
from apps.entities.registry import get_spec
from apps.jobs.registry import job, register_schedule
from apps.notifications.services import notify

from .models import Incident, IncidentNotification

REGIME_FLAGS = {"nis": "significant_nis", "psnc": "psnc_relevant", "gdpr": "personal_data_breach"}
RESOLVED = ("sent", "not_due")


def now() -> datetime:
    return timezone.now()


def steps() -> list:
    return queries.items("notification_regimes", active_only=False)


def active_regimes(inc: Incident) -> set[str]:
    return {r for r, flag in REGIME_FLAGS.items() if getattr(inc, flag)}


def label(item, lang="it") -> str:
    return (item.labels or {}).get(lang) or (item.labels or {}).get("it") or item.code


def add_months(d: datetime, n: int) -> datetime:
    from apps.tasks.actions import add_months as _add

    return datetime.combine(_add(d.date(), n), d.timetz())


def _step_applies(item, inc: Incident) -> bool:
    d = item.data
    if d.get("regime") not in active_regimes(inc):
        return False
    table = (d.get("psnc_table") or "").strip()
    return not table or table == inc.psnc_table


def compute_window(item, inc: Incident, by_step: dict) -> tuple[datetime | None, datetime | None]:
    """(inizio del termine, scadenza). Senza offset (relazione su richiesta) o con passo precedente non ancora inviato: scadenza vuota."""
    d = item.data
    hours, months = d.get("offset_hours"), d.get("offset_months")
    if d.get("base") == "previous":
        prev = by_step.get(d.get("previous_step"))
        if prev is None or prev.status != "sent" or prev.sent_at is None:
            return None, None
        start = prev.sent_at
    else:
        start = inc.awareness_at
        if start is None:
            return None, None
    if not hours and not months:
        return start, None
    due = start
    if months:
        due = add_months(due, months)
    if hours:
        due = due + timedelta(hours=hours)
    return start, due


def sync_notifications(inc: Incident) -> None:
    """Allinea i passi di notifica ai regimi attivi: crea i mancanti, ricalcola le scadenze dei passi ancora da inviare e
    mette «non dovuta» (automatica) i passi di un regime disattivato, riattivandoli se il regime torna attivo."""
    spec = get_spec("incident_notification")
    rows = {n.step: n for n in IncidentNotification.objects.filter(incident=inc)}
    items = steps()
    for item in items:
        n = rows.get(item.code)
        if _step_applies(item, inc):
            if n is None:
                n = entity_services.create(
                    spec,
                    None,
                    name="",
                    fields={"incident": str(inc.pk)},
                    internal_fields={
                        "regime": item.data["regime"],
                        "step": item.code,
                        "status": "to_send",
                    },
                )
                rows[item.code] = n
            elif n.status == "not_due" and n.auto_not_due:
                entity_services.set_computed(
                    spec, n, {"status": "to_send", "not_due_reason": ""}, note="regime"
                )
                IncidentNotification.objects.filter(pk=n.pk).update(auto_not_due=False)
        elif n is not None and n.status == "to_send":
            entity_services.set_computed(
                spec,
                n,
                {"status": "not_due", "not_due_reason": "Regime non più applicabile all'incidente"},
                note="regime",
            )
            IncidentNotification.objects.filter(pk=n.pk).update(auto_not_due=True)
    for _ in range(2):  # due passate: un passo «dopo il precedente» dipende da un altro passo
        for item in items:
            n = IncidentNotification.objects.filter(incident=inc, step=item.code).first()
            if n is None or n.status != "to_send":
                continue
            start, due = compute_window(item, inc, rows)
            if (n.window_start, n.due_at) != (start, due):
                entity_services.set_computed(
                    spec,
                    n,
                    {
                        "window_start": start.isoformat() if start else None,
                        "due_at": due.isoformat() if due else None,
                    },
                    note="deadline",
                )
                IncidentNotification.objects.filter(pk=n.pk).update(
                    half_notified_at=None, before_notified_at=None, overdue_notified_at=None
                )
            rows[item.code] = IncidentNotification.objects.get(pk=n.pk)


def pending_notifications(inc: Incident):
    return IncidentNotification.objects.filter(incident=inc, status="to_send")


# --- proposte e viste ----------------------------------------------------------------------------------------------------------------------
def linked_ids(def_name: str, inc_id) -> list:
    from apps.entities.models import Connection, ConnectionDefinition

    d = ConnectionDefinition.objects.filter(name=def_name).first()
    if d is None:
        return []
    return list(
        Connection.objects.filter(definition=d, from_id=inc_id).values_list("to_id", flat=True)
    )


def system_hints(inc: Incident) -> dict:
    """Bene ICT tra i sistemi collegati (propone PSNC) e gruppi omogenei della campagna corrente (calcolati, non salvati)."""
    ids = linked_ids("incident-system", inc.pk)
    out = {"ict_systems": [], "groups": [], "campaign": None}
    sspec = get_spec("system")
    if not ids or sspec is None:
        return out
    systems = list(sspec.model.objects.filter(pk__in=ids))
    out["ict_systems"] = [
        {"id": str(s.pk), "name": s.name}
        for s in systems
        if "BENE_ICT" in (s.regulatory_qualifications or [])
    ]
    try:
        from apps.risk.models import CampaignSystem, RiskCampaign
    except ImportError:  # modulo spento
        return out
    camp = (
        RiskCampaign.objects.filter(status__in=("in_progress", "plan_sent"))
        .order_by("-created_at")
        .first()
    )
    if camp is None:
        return out
    out["campaign"] = {"id": str(camp.pk), "name": camp.name}
    rows = CampaignSystem.objects.filter(campaign=camp, system_id__in=ids, included=True)
    groups = sorted({r.group or r.group_proposed for r in rows if (r.group or r.group_proposed)})
    out["groups"] = groups
    return out


def create_action(user, inc: Incident, title: str, **kw):
    from apps.tasks.actions import create_from_origin

    return create_from_origin(
        user,
        origin_type="incident",
        origin_id=inc.pk,
        title=title,
        action_type="azione_incidente",
        **kw,
    )


# --- promemoria ---------------------------------------------------------------------------------------------------------------------------------
def recipients(inc: Incident) -> list:
    users = {u.pk: u for u in inc.responsible_users.filter(is_active=True)}
    for u in User.objects.filter(is_active=True, role__in=(Role.ADMIN, "ciso", "risk_analyst")):
        users.setdefault(u.pk, u)
    return list(users.values())


def _notify_all(inc, it: str, en: str) -> None:
    for u in recipients(inc):
        notify(
            u,
            "incident_deadline",
            title={"it": it, "en": en},
            link=f"/incidents/incidents?open={inc.pk}",
        )


def deadline_reminders(at: datetime | None = None) -> None:
    at = at or now()
    catalog = {i.code: i for i in steps()}
    qs = IncidentNotification.objects.filter(status="to_send", due_at__isnull=False).select_related(
        "incident"
    )
    for n in qs:
        item = catalog.get(n.step)
        if item is None or n.incident.status == "closed":
            continue
        it_lbl, en_lbl = label(item, "it"), label(item, "en")
        inc = n.incident
        due = n.due_at
        start = n.window_start or inc.awareness_at or n.created_at
        total = due - start
        tag = f"{inc.name}"
        if at > due:
            if n.overdue_notified_at is None:
                IncidentNotification.objects.filter(pk=n.pk).update(overdue_notified_at=at)
                _notify_all(
                    inc,
                    f"Scadenza SUPERATA: {it_lbl} – {tag}",
                    f"Deadline PASSED: {en_lbl} – {tag}",
                )
            continue
        remaining = due - at
        before_h = item.data.get("remind_before_hours") or 0
        if (
            before_h
            and total > timedelta(hours=before_h * 2)
            and remaining <= timedelta(hours=before_h)
            and n.before_notified_at is None
        ):
            IncidentNotification.objects.filter(pk=n.pk).update(before_notified_at=at)
            _notify_all(
                inc,
                f"Mancano meno di {before_h} h: {it_lbl} – {tag}",
                f"Less than {before_h} h left: {en_lbl} – {tag}",
            )
            if n.half_notified_at is None:
                IncidentNotification.objects.filter(pk=n.pk).update(
                    half_notified_at=at
                )  # non serve anche l'avviso di metà tempo
        if item.data.get("remind_half") and remaining <= total / 2 and n.half_notified_at is None:
            IncidentNotification.objects.filter(pk=n.pk).update(half_notified_at=at)
            _notify_all(
                inc,
                f"Metà del tempo trascorsa: {it_lbl} – {tag}",
                f"Half of the time has passed: {en_lbl} – {tag}",
            )


@job("incidents.deadlines")
def deadlines_job(payload=None):
    deadline_reminders()


register_schedule("incidents.deadlines", "incidents.deadlines", every_seconds=300)


def urgent_filter() -> Q:
    return Q(status="to_send")


def ensure(inc_id) -> Incident:
    inc = Incident.objects.filter(pk=inc_id).first()
    if inc is None:
        raise ApiError("not_found", 404)
    return inc
