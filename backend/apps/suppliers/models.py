from django.conf import settings
from django.db import models

from apps.entities.modelfields import FieldSpec
from apps.entities.models import EntityBase
from apps.entities.registry import register_entity

STATES = (
    "planned",
    "sent",
    "in_progress",
    "completed",
    "in_review",
    "closed",
    "rejected",
    "cancelled",
)
OPEN_STATES = ("planned", "sent", "in_progress", "completed", "in_review", "rejected")
RECIPIENT_KINDS = ("internal", "supplier")


def _user_fk():
    return models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )


class AssessmentInstance(EntityBase):
    """Assessment su una fornitura (§9.4). Dopo l'invio lo stato segue la compilazione (``QuestionnaireResponse``)."""

    contract = models.ForeignKey("inventory.Contract", on_delete=models.CASCADE, related_name="+")
    assessment_type = models.CharField(max_length=60, blank=True)
    template_version = models.ForeignKey(
        "questionnaires.TemplateVersion",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    recipient_kind = models.CharField(max_length=10, blank=True)
    recipient_user = _user_fk()
    recipient_role = models.CharField(max_length=60, blank=True)
    recipient_contact = models.JSONField(default=dict, blank=True)  # {name, email, role, language}
    planned_date = models.DateField(null=True, blank=True)
    sent_at = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    closed_at = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, blank=True, db_index=True)
    response = models.ForeignKey(
        "questionnaires.QuestionnaireResponse",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    outcome = models.CharField(max_length=60, blank=True)
    reviewer = _user_fk()
    review_notes = models.TextField(blank=True)
    # come è nata e come si sollecita (copiato dalla regola alla creazione)
    rule_code = models.CharField(max_length=60, blank=True)
    period_key = models.CharField(max_length=120, blank=True)
    deadline_days = models.PositiveSmallIntegerField(null=True, blank=True)
    reminder_every_days = models.PositiveSmallIntegerField(null=True, blank=True)
    escalation_after_days = models.PositiveSmallIntegerField(null=True, blank=True)
    escalation_role = models.CharField(max_length=60, blank=True)
    # contabilità dei promemoria già inviati (fuori dallo storico)
    last_reminder_at = models.DateField(null=True, blank=True)
    due_soon_notified_at = models.DateField(null=True, blank=True)
    overdue_notified_at = models.DateField(null=True, blank=True)
    escalated_at = models.DateField(null=True, blank=True)
    blocked_notified_at = models.DateField(null=True, blank=True)

    class Meta(EntityBase.Meta):
        constraints = [
            *EntityBase.Meta.constraints,
            models.UniqueConstraint(
                fields=["contract", "period_key"],
                condition=~models.Q(period_key=""),
                name="assessment_unique_period",
            ),
        ]


register_entity(
    AssessmentInstance,
    key="assessment_instance",
    module="suppliers",
    plural="assessments",
    prefix="ASM",
    name_derived=True,
    assigned_fields=(
        "recipient_user",
        "contract__technical_referent",
    ),  # anche il referente della fornitura
    fields=[
        FieldSpec("contract", "ref", required=True, ref_entity="contract"),
        FieldSpec("assessment_type", "catalog", required=True, catalog="assessment_types"),
        FieldSpec("template_version", "ref", editable=False, ref_entity="questionnaire_version"),
        FieldSpec("recipient_kind", "select", editable=False, choices=RECIPIENT_KINDS),
        FieldSpec("recipient_user", "user"),
        FieldSpec("recipient_role", "text", max_length=60),
        FieldSpec("recipient_contact", "json"),
        FieldSpec("planned_date", "date"),
        FieldSpec("sent_at", "date", editable=False),
        FieldSpec("due_date", "date"),
        FieldSpec("closed_at", "date", editable=False),
        FieldSpec("status", "select", editable=False, choices=STATES),
        FieldSpec("response", "ref", editable=False, ref_entity="questionnaire_response"),
        FieldSpec("outcome", "text", max_length=60),
        FieldSpec("reviewer", "user", editable=False),
        FieldSpec("review_notes", "long_text"),
        FieldSpec("rule_code", "text", editable=False, max_length=60),
        FieldSpec("period_key", "text", editable=False, max_length=120),
        FieldSpec("deadline_days", "number", editable=False),
        FieldSpec("reminder_every_days", "number", editable=False),
        FieldSpec("escalation_after_days", "number", editable=False),
        FieldSpec("escalation_role", "text", editable=False, max_length=60),
    ],
    list_fields=("contract", "assessment_type", "status", "planned_date", "due_date", "outcome"),
    filter_fields=("contract", "assessment_type", "status"),
)
