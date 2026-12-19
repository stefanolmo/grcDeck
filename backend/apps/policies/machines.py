"""Macchine a stati dei documenti (§15): il ciclo sta sulla versione, il documento ne è lo specchio più «ritirato»."""

from __future__ import annotations

from datetime import date

from django.utils import timezone

from apps.core.exceptions import ApiError
from apps.core.statemachine import Machine, Transition, register_machine
from apps.entities import modelfields
from apps.entities import services as entity_services
from apps.entities.registry import get_spec

from . import services
from .models import DOCUMENT_STATES, VERSION_STATES


def _designated(obj, user) -> bool:
    return user is not None and obj.document.approver_id == user.pk


def _by_organs(obj) -> bool:
    return services.type_rules(obj.document.doc_type).get("approver") == "organi"


def guard_to_approval(obj, user, note):
    if not obj.file or not (obj.change_notes or "").strip():
        raise ApiError("version_needs_file_and_notes", 409)
    if not _by_organs(obj) and not obj.document.approver_id:
        raise ApiError("document_approver_required", 409)


def effect_notify_approver(obj, user, note):
    from apps.notifications.services import notify

    doc = obj.document
    if not _by_organs(obj) and doc.approver and doc.approver.is_active:
        notify(
            doc.approver,
            "approval_requested",
            title={
                "it": f"Approvazione richiesta: {doc.code} {doc.name} (v{obj.number})",
                "en": f"Approval requested: {doc.code} {doc.name} (v{obj.number})",
            },
            link=f"/policies/documents?open={doc.pk}",
        )


def allow_designated(obj, user) -> bool:
    """L'approvatore designato (tipi «responsabile di funzione») può approvare senza il permesso generale `approve`."""
    return not _by_organs(obj) and _designated(obj, user)


def guard_publish(obj, user, note):
    if not obj.file or not (obj.change_notes or "").strip():
        raise ApiError(
            "version_needs_file_and_notes", 409
        )  # §15: pubblicazione = versione con file e note
    if _by_organs(obj):
        d = getattr(obj, "_transition_data", {})
        if (
            not d.get("approval_date")
            or not str(d.get("resolution_reference") or "").strip()
            or not d.get("resolution_file")
        ):
            raise ApiError("approval_data_required", 400)
        try:
            date.fromisoformat(str(d["approval_date"])[:10])
        except ValueError as exc:
            raise ApiError("approval_data_required", 400) from exc
    elif not _designated(obj, user):
        raise ApiError("only_designated_approver", 403)  # approva in app solo l'utente designato


def prepare_publish(obj, user, note):
    today = timezone.localdate()
    obj.published_at = today
    if _by_organs(obj):
        d = obj._transition_data
        obj.approved_at = date.fromisoformat(str(d["approval_date"])[:10])
        obj.resolution_reference = str(d["resolution_reference"]).strip()[:300]
        obj.resolution_file = modelfields.clean(
            get_spec("document_version").field("resolution_file"), d["resolution_file"]
        )
    else:
        obj.approved_by, obj.approved_at = user, today


def effect_publish(obj, user, note):
    """Le versioni pubblicate precedenti diventano «superate» (e le loro prese visione pendenti decadono); poi la diffusione."""
    from .models import DocumentVersion

    spec = get_spec("document_version")
    old = list(
        DocumentVersion.objects.filter(document=obj.document, status="published").exclude(pk=obj.pk)
    )
    for v in old:
        entity_services.set_computed(spec, v, {"status": "superseded"}, note="superseded")
    services.cancel_pending_acks(old)
    services.distribute(obj, user)


register_machine(
    Machine(
        "document_version",
        "draft",
        VERSION_STATES,
        (
            Transition(("draft",), "in_review"),
            Transition(("in_review",), "draft"),
            Transition(
                ("in_review",),
                "in_approval",
                guard=guard_to_approval,
                effects=(effect_notify_approver,),
            ),
            Transition(
                ("in_approval",),
                "draft",
                permission="approve",
                allow=lambda o, u: _designated(o, u),
                note_required=True,
            ),
            Transition(
                ("in_approval",),
                "published",
                permission="approve",
                allow=allow_designated,
                guard=guard_publish,
                prepare=prepare_publish,
                effects=(effect_publish,),
            ),
            Transition(("published",), "withdrawn", permission="approve", note_required=True),
        ),
        locked_states=("in_approval", "published", "superseded", "withdrawn"),
    )
)


def effect_withdraw(obj, user, note):
    """Il documento ritirato ritira le versioni pubblicate; le prese visione pendenti decadono."""
    from .models import DocumentVersion

    spec = get_spec("document_version")
    pub = list(DocumentVersion.objects.filter(document=obj, status="published"))
    for v in pub:
        entity_services.set_computed(spec, v, {"status": "withdrawn"}, note="withdrawn")
    services.cancel_pending_acks(pub)


register_machine(
    Machine(
        "document",
        "draft",
        DOCUMENT_STATES,
        (
            Transition(
                ("published",),
                "withdrawn",
                permission="approve",
                note_required=True,
                effects=(effect_withdraw,),
            ),
        ),
        locked_states=("withdrawn",),
    )
)
