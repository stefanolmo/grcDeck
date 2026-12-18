"""Logica dell'entità Azione: guard e passaggi di stato, ricorrenza, origine, promemoria di scadenza."""

from __future__ import annotations

import calendar
from datetime import date, time

from django.utils import timezone

from apps.core.exceptions import ApiError
from apps.entities import origins, services
from apps.entities.registry import get_spec
from apps.jobs.registry import job, register_schedule


# --- guard e prepare delle transizioni -------------------------------------------------
def guard_complete(obj, user, note):
    """Per completare serve almeno un'evidenza allegata o una nota."""
    if not (obj.evidence or note):
        raise ApiError("action_needs_evidence_or_note", 409)


def prepare_complete(obj, user, note):
    obj.progress = 100
    obj.completed_at = timezone.localdate()


def prepare_reopen_completed(obj, user, note):
    obj.completed_at = None


def guard_verify(obj, user, note):
    """Il verificatore non può essere l'assegnatario (chi ha eseguito non verifica sé stesso)."""
    if user is not None and obj.assignee_id and obj.assignee_id == user.pk:
        raise ApiError("action_verifier_is_assignee", 409)


def prepare_verify(obj, user, note):
    obj.verified_by = user
    obj.verified_at = timezone.localdate()


def prepare_reopen_verified(obj, user, note):
    obj.verified_by = None
    obj.verified_at = None
    obj.completed_at = None


# --- ricorrenza -------------------------------------------------------------------------
def add_months(d: date, months: int) -> date:
    """d + N mesi, riducendo il giorno se il mese di arrivo è più corto (31 gen + 1 mese = 28/29 feb)."""
    m = d.month - 1 + months
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def next_due_date(due: date, months: int, today: date) -> date:
    """Scadenza successiva = precedente + N mesi (ritmo costante); se è già passata si avanza fino al futuro."""
    nxt = add_months(due, months)
    k = 1
    while nxt <= today:
        k += 1
        nxt = add_months(due, months * k)
    return nxt


def effect_recurrence(obj, user, note):
    """Al completamento di un'azione ricorrente genera l'occorrenza successiva."""
    if not obj.recurrence_months or not obj.due_date:
        return
    spec = get_spec("action")
    nxt = services.create(
        spec,
        user,
        name=obj.name,
        description=obj.description,
        responsible_users=[u.pk for u in obj.responsible_users.all()],
        fields={
            "action_type": obj.action_type or None,
            "assignee": str(obj.assignee_id) if obj.assignee_id else None,
            "priority": obj.priority or None,
            "due_date": next_due_date(
                obj.due_date, obj.recurrence_months, timezone.localdate()
            ).isoformat(),
            "recurrence_months": obj.recurrence_months,
        },
        internal_fields={
            "recurrence_of": spec.code(obj.incremental_id),
            "origin_type": obj.origin_type or None,
            "origin_id": obj.origin_id or None,
            "origin_label": obj.origin_label or None,
        },
        connections_payload=_copy_links(obj),
    )
    return nxt


def _copy_links(obj) -> dict:
    from apps.entities import connections as conns

    payload = {}
    for key, ids in conns.read_one("action", obj.pk).items():
        if ids and key in ("action-organization", "action-requirement"):
            payload[key] = ids
    return payload


# --- creazione da altri moduli ---------------------------------------------------------------
def create_from_origin(
    user, *, origin_type: str, origin_id, title: str, action_type: str = "generica", **kw
):
    """Crea un'azione collegata all'oggetto che l'ha generata (misura di trattamento, rilievo, incidente…).

    ``kw`` accetta: description, assignee (id utente), priority, due_date, start_date, responsible_users,
    connections_payload (es. {"action-requirement": [...]}).
    """
    if not origins.is_known_origin_type(origin_type):
        raise ApiError("unknown_origin_type", 400, value=origin_type)
    res = origins.resolve_origin(origin_type, origin_id)
    if res is None:
        raise ApiError("unknown_origin", 400, value=str(origin_id))
    label = f"{res.get('code', '')} {res['label']}".strip()
    spec = get_spec("action")
    fields = {"action_type": action_type}
    for k in ("assignee", "priority", "due_date", "start_date", "recurrence_months"):
        if kw.get(k):
            fields[k] = kw[k]
    return services.create(
        spec,
        user,
        name=title,
        description=kw.get("description", ""),
        responsible_users=kw.get("responsible_users"),
        connections_payload=kw.get("connections_payload"),
        fields=fields,
        internal_fields={
            "origin_type": origin_type,
            "origin_id": str(origin_id),
            "origin_label": label[:300],
            **({"priority_source": "manual"} if kw.get("priority") else {}),
        },
    )


def set_inherited_priority(action, priority_code: str):
    """Priorità ereditata dalla riga di piano (§5.7.1). Non tocca le azioni con priorità impostata a mano."""
    if action.priority_source == "manual":
        return action
    return services.set_computed(
        get_spec("action"),
        action,
        {"priority": priority_code, "priority_source": "inherited"},
        note="priority",
    )


def _resolve_action_origin(obj, user):
    if not obj.origin_type or not obj.origin_id:
        return []
    res = origins.resolve_origin(obj.origin_type, obj.origin_id)
    label = obj.origin_label or (res or {}).get("label", "")
    return [
        {
            "key": "origin",
            "labels": {"it": "Origine", "en": "Origin"},
            "forward": True,
            "hierarchical": False,
            "target": obj.origin_type,
            "count": 1,
            "hidden": 0,
            "items": [
                {
                    "id": obj.origin_id,
                    "incremental_id": (res or {}).get("incremental_id", 0),
                    "code": (res or {}).get("code", ""),
                    "name": (res or {}).get("label", label),
                    "type": obj.origin_type,
                    "path": (res or {}).get("path", ""),
                }
            ]
            if res
            else [],
        }
    ]


origins.register_relation_provider("action", _resolve_action_origin)


# --- promemoria di scadenza (job giornaliero) -------------------------------------------------
@job("tasks.deadlines")
def deadlines_job(payload):
    from datetime import timedelta

    from apps.notifications.models import NotificationSettings
    from apps.notifications.services import notify

    from .models import ACTIVE_STATES, Action

    today = timezone.localdate()
    lead = NotificationSettings.load().default_reminder_days
    qs = Action.objects.filter(status__in=ACTIVE_STATES, due_date__isnull=False).select_related(
        "assignee"
    )

    def recipients(a):
        users = {u.pk: u for u in a.responsible_users.all()}
        if a.assignee and a.assignee.is_active:
            users[a.assignee.pk] = a.assignee
        return users.values()

    def send(a, kind, it, en):
        for u in recipients(a):
            notify(u, kind, title={"it": it, "en": en}, link=f"/tasks/actions?open={a.pk}")

    for a in qs.filter(due_date__lt=today, overdue_notified_at__isnull=True):
        code = f"AZ-{a.incremental_id:04d}"
        send(a, "overdue", f"Azione scaduta: {code} {a.name}", f"Action overdue: {code} {a.name}")
        Action.objects.filter(pk=a.pk).update(overdue_notified_at=today)
    soon = qs.filter(
        due_date__gte=today,
        due_date__lte=today + timedelta(days=lead),
        due_notified_at__isnull=True,
    )
    for a in soon:
        code = f"AZ-{a.incremental_id:04d}"
        send(
            a,
            "due_soon",
            f"Azione in scadenza il {a.due_date:%d/%m/%Y}: {code} {a.name}",
            f"Action due on {a.due_date:%Y-%m-%d}: {code} {a.name}",
        )
        Action.objects.filter(pk=a.pk).update(due_notified_at=today)


register_schedule("tasks.deadlines", "tasks.deadlines", at_time=time(7, 0))
