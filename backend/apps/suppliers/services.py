"""Terze parti: regole di pianificazione, invio, sincronizzazione con la compilazione, solleciti (§9, §16)."""

from __future__ import annotations

import re
from datetime import date, time, timedelta

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.catalogs import queries
from apps.core.exceptions import ApiError
from apps.entities import services as entity_services
from apps.entities.registry import get_spec
from apps.jobs.registry import job, register_schedule
from apps.notifications.kinds import Kind, register_kind
from apps.notifications.services import notify
from apps.questionnaires import services as qservices

from .models import OPEN_STATES, AssessmentInstance

register_kind(Kind("assessment_blocked", default_email="digest"))

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def today() -> date:
    return timezone.localdate()


def add_months(d: date, n: int) -> date:
    from apps.tasks.actions import add_months as _add

    return _add(d, n)


def spec():
    return get_spec("assessment_instance")


def link(inst) -> str:
    return f"/suppliers/assessments?open={inst.pk}"


# --- catalogo: tipi e regole --------------------------------------------------------------------------------------------------------
def type_info(code: str) -> dict:
    item = queries.get("assessment_types", code)
    return dict(item.data) if item else {}


def label(catalog: str, code: str, lang: str = "it") -> str:
    item = queries.get(catalog, code)
    if item is None:
        return code
    return (item.labels or {}).get(lang) or (item.labels or {}).get("it") or code


def rules(trigger: str):
    return [r for r in queries.items("assessment_rules") if r.data.get("trigger") == trigger]


def contract_date(contract, name: str) -> date | None:
    """Date del contratto (inizio/fine): sono campi personalizzati già presenti nell'Inventario."""
    v = (contract.custom_fields or {}).get(name)
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def active_supply(contract) -> bool:
    return contract.supply_status != "cessata"


# --- destinatari -----------------------------------------------------------------------------------------------------------------------
def supplier_contact(contract) -> dict:
    for c in contract.supplier_contacts or []:
        if isinstance(c, dict) and EMAIL_RE.match(str(c.get("email", "")).strip()):
            return {k: c.get(k, "") for k in ("name", "role", "email", "phone", "language")}
    return {}


def resolve_recipient(contract, rule_data: dict | None, type_code: str) -> dict:
    """Campi destinatario per una nuova istanza: dalla regola, altrimenti dal tipo di assessment."""
    mode = (rule_data or {}).get("recipient")
    if mode is None:
        mode = (
            "supplier_contact"
            if type_info(type_code).get("recipient") == "fornitore"
            else "technical_referent"
        )
    if mode == "supplier_contact":
        return {"recipient_kind": "supplier", "recipient_contact": supplier_contact(contract)}
    if mode == "role":
        return {"recipient_kind": "internal", "recipient_role": rule_data["recipient_role"]}
    ref = contract.technical_referent_id
    return {"recipient_kind": "internal", "recipient_user": str(ref) if ref else None}


def role_users(role: str):
    return list(User.objects.filter(role=role, is_active=True)) if role else []


# --- creazione --------------------------------------------------------------------------------------------------------------------------
def create_instance(
    contract,
    type_code: str,
    *,
    rule=None,
    period_key: str = "",
    planned: date | None = None,
    user=None,
):
    """Crea un'istanza programmata. Con ``period_key`` è idempotente: la stessa regola/periodo non genera due istanze."""
    from .models import AssessmentInstance as M

    with transaction.atomic():
        if period_key and M.objects.filter(contract=contract, period_key=period_key).exists():
            return None
        data = rule.data if rule is not None else {}
        recipient = {
            k: v for k, v in resolve_recipient(contract, data or None, type_code).items() if v
        }
        kind = recipient.pop("recipient_kind")
        fields = {
            "contract": str(contract.pk),
            "assessment_type": type_code,
            "planned_date": (planned or today()).isoformat(),
            **recipient,
        }
        inst = entity_services.create(
            spec(),
            user,
            name="",
            fields=fields,
            internal_fields={
                "recipient_kind": kind,
                "rule_code": rule.code if rule is not None else "",
                "period_key": period_key,
                "deadline_days": data.get("deadline_days"),
                "reminder_every_days": data.get("reminder_every_days"),
                "escalation_after_days": data.get("escalation_after_days"),
                "escalation_role": data.get("escalation_role") or "",
            },
        )
    return inst


def run_for_contract_created(contract, user=None) -> list:
    out = []
    if not active_supply(contract):
        return out
    for r in rules("on_contract_created"):
        inst = create_instance(
            contract, r.data["assessment_type"], rule=r, period_key=f"created:{r.code}", user=user
        )
        if inst:
            out.append(inst)
    return out


# --- invio --------------------------------------------------------------------------------------------------------------------------------
def resolve_template_version(type_code: str):
    from apps.questionnaires.models import QuestionnaireTemplate, TemplateVersion

    code = type_info(type_code).get("template") or type_code
    t = QuestionnaireTemplate.objects.filter(code=code).first()
    v = (
        TemplateVersion.objects.filter(template=t, status="published").order_by("-number").first()
        if t
        else None
    )
    if v is None:
        raise ApiError("template_not_published", 409, template=code)
    return v


def check_can_send(inst) -> None:
    c = inst.contract
    if not active_supply(c):
        raise ApiError("supply_ceased", 409)
    if not c.technical_referent_id:
        raise ApiError("technical_referent_required", 409)
    resolve_template_version(inst.assessment_type)
    if inst.recipient_kind == "supplier":
        if not EMAIL_RE.match(str((inst.recipient_contact or {}).get("email", ""))):
            raise ApiError("recipient_missing", 409)
    elif not inst.recipient_user_id and not inst.recipient_role:
        raise ApiError("recipient_missing", 409)


def prepare_send(inst, user, note):
    inst.sent_at = today()
    if inst.due_date is None and inst.deadline_days:
        inst.due_date = inst.sent_at + timedelta(days=inst.deadline_days)
    inst.template_version = resolve_template_version(inst.assessment_type)


def effect_send(inst, user, note):
    """Crea la compilazione e avvisa il destinatario (utente interno o contatto del fornitore via portale)."""
    from apps.portal import services as portal

    rspec = get_spec("questionnaire_response")
    resp = entity_services.create(
        rspec,
        None,
        name="",
        fields={
            "template_version": str(inst.template_version_id),
            "subject_type": "contract",
            "subject_id": str(inst.contract_id),
            **({"respondent": str(inst.recipient_user_id)} if inst.recipient_user_id else {}),
        },
    )
    entity_services.set_computed(spec(), inst, {"response": str(resp.pk)}, note="send")
    inst.refresh_from_db()
    if inst.recipient_kind == "supplier":
        portal.issue_access(inst, kind="invite")
        return
    it = f"Assessment da compilare: {inst.name}"
    en = f"Assessment to complete: {inst.name}"
    people = [inst.recipient_user] if inst.recipient_user_id else role_users(inst.recipient_role)
    target = f"/questionnaires/responses/{resp.pk}" if inst.recipient_user_id else link(inst)
    for u in people:
        notify(u, "assignment", title={"it": it, "en": en}, link=target)


def try_send(inst, user=None) -> bool:
    """Invio automatico: se manca qualcosa avvisa una volta sola e lascia l'istanza «programmata»."""
    inst.refresh_from_db()
    if inst.status != "planned":
        return False
    try:
        check_can_send(inst)
    except ApiError as e:
        if inst.blocked_notified_at != today():
            AssessmentInstance.objects.filter(pk=inst.pk).update(blocked_notified_at=today())
            for u in role_users("ciso") + (
                [inst.contract.technical_referent] if inst.contract.technical_referent_id else []
            ):
                notify(
                    u,
                    "assessment_blocked",
                    title={
                        "it": f"Assessment non inviabile: {inst.name} ({e.code})",
                        "en": f"Assessment cannot be sent: {inst.name} ({e.code})",
                    },
                    link=link(inst),
                )
        return False
    entity_services.transition(spec(), inst, user, "sent")
    return True


# --- sincronizzazione con la compilazione -----------------------------------------------------------------------------------
def _set_status(inst, status: str, **extra):
    entity_services.set_computed(spec(), inst, {"status": status, **extra}, note="questionnaire")


def sync_from_response(resp) -> None:
    inst = AssessmentInstance.objects.filter(response_id=resp.pk).first()
    if inst is None or inst.status in ("closed", "cancelled", "planned"):
        return
    st, cur = resp.status, inst.status
    if st == "draft":
        if cur == "rejected" or (cur == "sent" and resp.answers):
            _set_status(inst, "in_progress")
    elif st == "submitted" and cur in ("sent", "in_progress", "rejected"):
        _set_status(inst, "completed")
    elif st == "in_review" and cur != "in_review":
        _set_status(inst, "in_review")
    elif st == "rejected" and cur != "rejected":
        _set_status(inst, "rejected")
    elif st == "approved":
        code = (resp.outcome or {}).get("code") or inst.outcome
        if code:
            _set_status(inst, "closed", outcome=code, closed_at=today().isoformat())
            on_closed(AssessmentInstance.objects.get(pk=inst.pk))
        elif cur != "in_review":
            _set_status(inst, "in_review")


def on_closed(inst) -> None:
    from apps.portal import services as portal

    portal.revoke(inst, reason="closed")
    contract = inst.contract
    if not active_supply(contract):
        return
    # prossimo riesame: chiusura + mesi della regola periodica che vale per la classificazione attuale
    months = [
        r.data["months"]
        for r in rules("periodic")
        if r.data["assessment_type"] == inst.assessment_type
        and (
            not r.data.get("classification")
            or r.data["classification"] == contract.supply_classification
        )
    ]
    if months:
        entity_services.set_computed(
            get_spec("contract"),
            contract,
            {"next_review_date": add_months(inst.closed_at or today(), min(months)).isoformat()},
            note="assessment",
        )
    for r in rules("after_assessment"):
        d = r.data
        if d.get("after_type") != inst.assessment_type:
            continue
        only = [x.strip() for x in (d.get("only_outcomes") or "").split(",") if x.strip()]
        if only and inst.outcome not in only:
            continue
        new = create_instance(
            contract, d["assessment_type"], rule=r, period_key=f"after:{inst.pk}:{r.code}"
        )
        if new:
            try_send(new)


# --- esito → campi della fornitura (§8: mappatura dichiarata nel template) ---------------------------------------------------
def _write_contract_field(field: str):
    def fn(subject_id, value, user):
        from apps.inventory.models import Contract

        c = Contract.objects.filter(pk=subject_id).first()
        if c is None:
            raise ApiError("subject_unknown", 400)
        catalog = {
            "supply_classification": "supply_classification",
            "supply_risk_level": "supply_risk_level",
        }[field]
        if value not in queries.codes(catalog, active_only=False):
            raise ApiError("outcome_value_invalid", 400, value=value, field=field)
        entity_services.set_computed(get_spec("contract"), c, {field: value}, note="assessment")

    return fn


qservices.register_outcome_target(
    "contract", "supply_classification", _write_contract_field("supply_classification")
)
qservices.register_outcome_target(
    "contract", "supply_risk_level", _write_contract_field("supply_risk_level")
)


# --- job giornaliero ------------------------------------------------------------------------------------------------------------------
def run_rules(day: date | None = None) -> int:
    from apps.inventory.models import Contract

    day = day or today()
    made = 0
    contracts = list(Contract.objects.exclude(supply_status="cessata"))
    for c in contracts:
        made += len(run_for_contract_created(c))
        for r in rules("days_before_contract_end"):
            d = r.data
            end = contract_date(c, "end_date")
            if end and end - timedelta(days=d["days"]) <= day <= end:
                made += bool(
                    create_instance(
                        c,
                        d["assessment_type"],
                        rule=r,
                        period_key=f"end:{r.code}:{end}",
                        planned=day,
                    )
                )
        for r in rules("periodic"):
            d = r.data
            if d.get("classification") and d["classification"] != c.supply_classification:
                continue
            last = (
                AssessmentInstance.objects.filter(
                    contract=c, assessment_type=d["assessment_type"], status="closed"
                )
                .order_by("-closed_at", "-incremental_id")
                .first()
            )
            if last is None or last.closed_at is None:
                continue
            if AssessmentInstance.objects.filter(
                contract=c, assessment_type=d["assessment_type"], status__in=OPEN_STATES
            ).exists():
                continue
            if day >= add_months(last.closed_at, d["months"]):
                made += bool(
                    create_instance(
                        c,
                        d["assessment_type"],
                        rule=r,
                        period_key=f"periodic:{r.code}:{last.pk}",
                        planned=day,
                    )
                )
    return made


def send_due(day: date | None = None) -> int:
    day = day or today()
    sent = 0
    for inst in AssessmentInstance.objects.filter(
        status="planned", planned_date__lte=day
    ).select_related("contract"):
        sent += try_send(inst)
    return sent


def reminders(day: date | None = None) -> None:
    from apps.notifications.models import NotificationSettings
    from apps.portal import services as portal

    day = day or today()
    lead = NotificationSettings.load().default_reminder_days
    qs = AssessmentInstance.objects.filter(
        status__in=("sent", "in_progress", "rejected")
    ).select_related("contract")
    for inst in qs:
        recipients = (
            [inst.recipient_user] if inst.recipient_user_id else role_users(inst.recipient_role)
        )
        it, en = f"{inst.name}", f"{inst.name}"
        due = inst.due_date
        if due and due >= day and (due - day).days <= lead and inst.due_soon_notified_at is None:
            AssessmentInstance.objects.filter(pk=inst.pk).update(due_soon_notified_at=day)
            for u in recipients:
                notify(
                    u,
                    "due_soon",
                    title={
                        "it": f"Assessment in scadenza: {it}",
                        "en": f"Assessment due soon: {en}",
                    },
                    link=link(inst),
                )
        if due and due < day and inst.overdue_notified_at is None:
            AssessmentInstance.objects.filter(pk=inst.pk).update(overdue_notified_at=day)
            for u in recipients:
                notify(
                    u,
                    "overdue",
                    title={"it": f"Assessment scaduto: {it}", "en": f"Assessment overdue: {en}"},
                    link=link(inst),
                )
        every = inst.reminder_every_days
        if every and inst.sent_at:
            ref = inst.last_reminder_at or inst.sent_at
            if (day - ref).days >= every:
                AssessmentInstance.objects.filter(pk=inst.pk).update(last_reminder_at=day)
                if inst.recipient_kind == "supplier":
                    portal.issue_access(inst, kind="reminder")
                else:
                    for u in recipients:
                        notify(
                            u,
                            "assignment",
                            title={
                                "it": f"Promemoria: assessment da completare {it}",
                                "en": f"Reminder: assessment to complete {en}",
                            },
                            link=link(inst),
                        )
        if (
            inst.escalation_after_days
            and inst.sent_at
            and inst.escalated_at is None
            and (day - inst.sent_at).days >= inst.escalation_after_days
        ):
            AssessmentInstance.objects.filter(pk=inst.pk).update(escalated_at=day)
            for u in role_users(inst.escalation_role):
                notify(
                    u,
                    "escalation",
                    title={
                        "it": f"Escalation: assessment non completato {it}",
                        "en": f"Escalation: assessment not completed {en}",
                    },
                    link=link(inst),
                )


@job("suppliers.daily")
def daily_job(payload=None):
    run_rules()
    send_due()
    reminders()


register_schedule("suppliers.daily", "suppliers.daily", at_time=time(6, 30))
