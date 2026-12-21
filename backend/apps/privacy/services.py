"""Privacy: verifiche del registro, DPIA, data breach (da incidente), richieste degli interessati, promemoria."""

from __future__ import annotations

from datetime import date, time, timedelta

from django.utils import timezone

from apps.accounts.models import User
from apps.catalogs import queries
from apps.core.exceptions import ApiError
from apps.entities import services as entity_services
from apps.entities.models import Connection, ConnectionDefinition
from apps.entities.registry import get_spec
from apps.jobs.registry import job, register_schedule
from apps.notifications.kinds import Kind, register_kind
from apps.notifications.services import notify

from .models import DataBreach, DataSubjectRequest, Dpia, DpiaRisk, ProcessingActivity

register_kind(Kind("breach_detected", mandatory=True, default_email="immediate"))
PRIVACY_ROLES = ("dpo", "ciso")


def today() -> date:
    return timezone.localdate()


def add_months(d: date, n: int) -> date:
    from apps.tasks.actions import add_months as _add

    return _add(d, n)


def linked(def_name: str, from_id) -> list:
    d = ConnectionDefinition.objects.filter(name=def_name).first()
    return (
        list(
            Connection.objects.filter(definition=d, from_id=from_id).values_list("to_id", flat=True)
        )
        if d
        else []
    )


def reverse_linked(def_name: str, to_id) -> list:
    d = ConnectionDefinition.objects.filter(name=def_name).first()
    return (
        list(Connection.objects.filter(definition=d, to_id=to_id).values_list("from_id", flat=True))
        if d
        else []
    )


def privacy_users():
    return list(User.objects.filter(is_active=True, role__in=PRIVACY_ROLES))


# --- trattamenti: controlli di coerenza (avvisi, non blocchi) ---------------------------------------------------------------
def checks(p: ProcessingActivity) -> list[dict]:
    out: list[dict] = []
    if (p.special_categories or p.judicial_data) and not p.art9_basis:
        out.append({"code": "art9_basis_missing"})
    if p.transfers_extra_eu and (
        not (p.transfer_countries or []) or not (p.transfer_safeguards or "").strip()
    ):
        out.append({"code": "transfer_safeguards_missing"})
    contracts = set(linked("processing-contract", p.pk))
    appointed = set(linked("processing-art28", p.pk))
    missing = contracts - appointed
    if missing:
        names = (
            get_spec("contract").model.objects.filter(pk__in=missing).values_list("name", flat=True)
        )
        out.append({"code": "art28_missing", "contracts": list(names)})
    if p.dpia_required and not Dpia.objects.filter(processing=p).exists():
        out.append({"code": "dpia_missing"})
    if not p.legal_basis:
        out.append({"code": "legal_basis_missing"})
    if p.next_review_date and p.next_review_date < today():
        out.append({"code": "review_overdue", "date": p.next_review_date.isoformat()})
    return out


# --- DPIA ----------------------------------------------------------------------------------------------------------------------------------
def levels() -> dict[str, int]:
    return {i.code: i.data["value"] for i in queries.items("dpia_levels", active_only=False)}


def band_for(score: int | None) -> str:
    if score is None:
        return ""
    for b in queries.items("dpia_bands", active_only=False):
        if b.data["min"] <= score <= b.data["max"]:
            return b.code
    return ""


def risk_scores(prob: str, sev: str) -> tuple[int | None, str]:
    lv = levels()
    if prob in lv and sev in lv:
        score = lv[prob] * lv[sev]
        return score, band_for(score)
    return None, ""


def start_questionnaire(dpia: Dpia, template_code: str, user) -> object:
    from apps.questionnaires.models import QuestionnaireTemplate, TemplateVersion

    if dpia.response_id:
        raise ApiError("dpia_questionnaire_exists", 409)
    t = QuestionnaireTemplate.objects.filter(code=template_code, usage="dpia").first()
    v = (
        TemplateVersion.objects.filter(template=t, status="published").order_by("-number").first()
        if t
        else None
    )
    if v is None:
        raise ApiError("template_not_published", 409, template=template_code)
    resp = entity_services.create(
        get_spec("questionnaire_response"),
        user,
        name="",
        fields={
            "template_version": str(v.pk),
            "subject_type": "dpia",
            "subject_id": str(dpia.pk),
            "respondent": str(user.pk),
        },
    )
    entity_services.set_computed(
        get_spec("dpia"), dpia, {"response": str(resp.pk)}, note="questionnaire"
    )
    return resp


def create_dpia_action(user, dpia: Dpia, title: str, **kw):
    from apps.tasks.actions import create_from_origin

    return create_from_origin(
        user,
        origin_type="dpia",
        origin_id=dpia.pk,
        title=title,
        action_type="adempimento_normativo",
        **kw,
    )


# --- data breach da incidente ----------------------------------------------------------------------------------------------------------
def gdpr_step(b: DataBreach):
    from apps.incidents.models import IncidentNotification

    return (
        IncidentNotification.objects.filter(incident_id=b.incident_id, step="GDPR_NOTIF").first()
        if b.incident_id
        else None
    )


def candidate_processing(incident) -> list:
    sys_ids = []
    d = ConnectionDefinition.objects.filter(name="incident-system").first()
    if d:
        sys_ids = list(
            Connection.objects.filter(definition=d, from_id=incident.pk).values_list(
                "to_id", flat=True
            )
        )
    out: list = []
    for sid in sys_ids:
        out += reverse_linked("processing-system", sid)
    return list(dict.fromkeys(out))


def sync_breach(incident) -> None:
    """Incidente con ``personal_data_breach`` → violazione collegata (una sola); flag spento → «non pertinente» se ancora in valutazione."""
    spec = get_spec("data_breach")
    b = DataBreach.objects.filter(incident=incident).first()
    if incident.personal_data_breach:
        if b is None:
            b = entity_services.create(
                spec,
                None,
                name=incident.name[:255],
                description=incident.description,
                fields={
                    "awareness_at": incident.awareness_at.isoformat()
                    if incident.awareness_at
                    else None
                },
                internal_fields={"incident": str(incident.pk)},
                connections_payload={
                    "breach-processing": [str(x) for x in candidate_processing(incident)]
                },
            )
            for u in privacy_users():
                notify(
                    u,
                    "breach_detected",
                    title={
                        "it": f"Possibile violazione di dati personali: {incident.name} ({spec.code(b.incremental_id)})",
                        "en": f"Possible personal data breach: {incident.name} ({spec.code(b.incremental_id)})",
                    },
                    link=f"/privacy/breaches?open={b.pk}",
                )
        elif b.status == "not_relevant":
            entity_services.transition(
                spec, b, None, "detected", "Il flag è stato riattivato sull'incidente"
            )
        elif (
            b.status in ("detected", "in_evaluation")
            and incident.awareness_at
            and b.awareness_at != incident.awareness_at
        ):
            entity_services.set_computed(
                spec, b, {"awareness_at": incident.awareness_at.isoformat()}, note="incident"
            )
    elif b is not None and b.status in ("detected", "in_evaluation"):
        entity_services.transition(
            spec,
            b,
            None,
            "not_relevant",
            "Il flag «violazione di dati personali» è stato disattivato sull'incidente",
        )
    elif b is not None and b.status not in ("closed", "not_relevant"):
        for u in privacy_users():
            notify(
                u,
                "breach_detected",
                title={
                    "it": f"Il flag violazione è stato tolto dall'incidente {incident.name}, ma la violazione {spec.code(b.incremental_id)} è già stata gestita: verifica",
                    "en": f"The breach flag was removed from incident {incident.name}, but breach {spec.code(b.incremental_id)} was already handled: please check",
                },
                link=f"/privacy/breaches?open={b.pk}",
            )


# --- richieste degli interessati --------------------------------------------------------------------------------------------------------
def extend_request(r: DataSubjectRequest, reason: str) -> DataSubjectRequest:
    if r.status not in ("received", "in_progress"):
        raise ApiError("entity_locked", 409)
    if r.extended:
        raise ApiError("request_already_extended", 409)
    if not reason.strip():
        raise ApiError("extension_reason_required", 400)
    new_due = add_months(r.received_at, 3)  # 1 mese + proroga fino a 2 mesi
    entity_services.set_computed(
        get_spec("data_subject_request"),
        r,
        {"due_date": new_due.isoformat(), "extended": True, "extension_reason": reason.strip()},
        note="extension",
    )
    DataSubjectRequest.objects.filter(pk=r.pk).update(
        half_notified_at=None, soon_notified_at=None, overdue_notified_at=None
    )
    r.refresh_from_db()
    return r


# --- promemoria ---------------------------------------------------------------------------------------------------------------------------
def _recipients(obj) -> list:
    users = {u.pk: u for u in obj.responsible_users.filter(is_active=True)}
    for u in privacy_users():
        users.setdefault(u.pk, u)
    return list(users.values())


def remind(day: date | None = None) -> None:
    day = day or today()
    rspec = get_spec("data_subject_request")
    for r in DataSubjectRequest.objects.filter(
        status__in=("received", "in_progress"), due_date__isnull=False
    ):
        code = rspec.code(r.incremental_id)
        link = f"/privacy/requests?open={r.pk}"
        days_left = (r.due_date - day).days
        half = r.received_at + (r.due_date - r.received_at) / 2
        flags = []
        if day > r.due_date and r.overdue_notified_at is None:
            flags.append(
                (
                    "overdue_notified_at",
                    "overdue",
                    f"Richiesta {code} scaduta",
                    f"Request {code} overdue",
                )
            )
        elif 0 <= days_left <= 5 and r.soon_notified_at is None:
            flags.append(
                (
                    "soon_notified_at",
                    "due_soon",
                    f"Richiesta {code}: scade tra {days_left} giorni",
                    f"Request {code}: due in {days_left} days",
                )
            )
        elif day >= half and days_left > 5 and r.half_notified_at is None:
            flags.append(
                (
                    "half_notified_at",
                    "due_soon",
                    f"Richiesta {code}: metà del tempo trascorsa",
                    f"Request {code}: half of the time has passed",
                )
            )
        for field, kind, it, en in flags:
            DataSubjectRequest.objects.filter(pk=r.pk).update(**{field: day})
            for u in _recipients(r):
                notify(u, kind, title={"it": it, "en": en}, link=link)
    pspec = get_spec("processing_activity")
    soon = day + timedelta(days=30)
    for p in ProcessingActivity.objects.filter(
        next_review_date__isnull=False, next_review_date__lte=soon
    ):
        link = f"/privacy/processing?open={p.pk}"
        users = list({u.pk: u for u in ([p.owner] if p.owner_id else []) + _recipients(p)}.values())
        if p.next_review_date < day and p.review_overdue_notified_at is None:
            ProcessingActivity.objects.filter(pk=p.pk).update(review_overdue_notified_at=day)
            for u in users:
                notify(
                    u,
                    "overdue",
                    title={
                        "it": f"Revisione del trattamento scaduta: {p.name}",
                        "en": f"Processing review overdue: {p.name}",
                    },
                    link=link,
                )
        elif p.next_review_date >= day and p.review_notified_at is None:
            ProcessingActivity.objects.filter(pk=p.pk).update(review_notified_at=day)
            for u in users:
                notify(
                    u,
                    "due_soon",
                    title={
                        "it": f"Revisione del trattamento in scadenza: {p.name}",
                        "en": f"Processing review due soon: {p.name}",
                    },
                    link=link,
                )
    _ = (pspec, DpiaRisk)


@job("privacy.reminders")
def reminders_job(payload=None):
    remind()


register_schedule("privacy.reminders", "privacy.reminders", at_time=time(7, 15))
