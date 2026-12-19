"""Vincoli e reazioni: fornitura (Contratto), istanze di assessment, compilazioni."""

from __future__ import annotations

from apps.core.exceptions import ApiError
from apps.entities import hooks
from apps.questionnaires.models import QuestionnaireResponse  # noqa: F401  (registra l'entità)

from . import services
from .models import AssessmentInstance

MAX_CONTACTS = 20
CONTACT_KEYS = ("name", "role", "email", "phone", "language")


def clean_contacts(value) -> list[dict]:
    if value in (None, ""):
        return []
    if not isinstance(value, list) or len(value) > MAX_CONTACTS:
        raise ApiError("supplier_contacts_invalid", 400)
    out = []
    for c in value:
        if not isinstance(c, dict):
            raise ApiError("supplier_contacts_invalid", 400)
        row = {k: str(c.get(k) or "").strip()[:200] for k in CONTACT_KEYS}
        if not row["name"] and not row["email"]:
            continue
        if row["email"] and not services.EMAIL_RE.match(row["email"]):
            raise ApiError("supplier_contact_email_invalid", 400, email=row["email"])
        if row["language"] not in ("", "it", "en"):
            raise ApiError("supplier_contacts_invalid", 400)
        out.append(row)
    return out


@hooks.before_save("contract")
def _contract_before_save(obj, user, event):
    obj.supplier_contacts = clean_contacts(obj.supplier_contacts)
    start, end = services.contract_date(obj, "start_date"), services.contract_date(obj, "end_date")
    if start and end and end < start:
        raise ApiError("contract_dates_invalid", 400)


@hooks.on_write("contract")
def _contract_after_write(spec, obj, user, event):
    if event == "create":
        for inst in services.run_for_contract_created(obj, user=None):
            services.try_send(inst)


@hooks.before_save("assessment_instance")
def _instance_before_save(obj, user, event):
    c = obj.contract
    if event == "create":
        if not services.active_supply(c):
            raise ApiError("supply_ceased", 409)
        if not obj.recipient_kind:  # creazione manuale: destinatario dal tipo di assessment
            for k, v in services.resolve_recipient(c, None, obj.assessment_type).items():
                if k == "recipient_user":
                    obj.recipient_user_id = v
                else:
                    setattr(obj, k, v)
        if not obj.planned_date:
            obj.planned_date = services.today()
    else:
        old = AssessmentInstance.objects.filter(pk=obj.pk).first()
        if old and (old.contract_id, old.assessment_type) != (obj.contract_id, obj.assessment_type):
            raise ApiError("assessment_immutable", 400)
    obj.recipient_contact = obj.recipient_contact or {}
    contact = obj.recipient_contact
    if contact and not isinstance(contact, dict):
        raise ApiError("supplier_contacts_invalid", 400)
    obj.name = f"{c.name} – {services.label('assessment_types', obj.assessment_type)}"[:300]


@hooks.before_delete("assessment_instance")
def _instance_before_delete(obj, user):
    if obj.status not in ("planned", "cancelled"):
        raise ApiError("assessment_not_deletable", 409)


@hooks.on_write("questionnaire_response")
def _sync(spec, obj, user, event):
    if event != "delete":
        services.sync_from_response(obj)
