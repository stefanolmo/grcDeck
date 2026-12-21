from django.conf import settings
from django.db import models

from apps.entities.modelfields import FieldSpec
from apps.entities.models import EntityBase
from apps.entities.registry import register_entity

DPIA_STATES = ("draft", "dpo_review", "concluded")
BREACH_STATES = ("detected", "in_evaluation", "notified", "not_notified", "closed", "not_relevant")
REQUEST_STATES = ("received", "in_progress", "fulfilled", "rejected")
REQUEST_TYPES = ("access", "rectification", "erasure", "restriction", "portability", "objection")
PROCESSING_ROLES = ("controller", "joint_controller", "processor")


def _user_fk():
    return models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )


class ProcessingActivity(EntityBase):
    """Trattamento del registro (art. 30 GDPR). ``name`` = denominazione; dati, processi, sistemi, contratti, misure e documenti sono collegamenti."""

    processing_role = models.CharField(max_length=20, blank=True)
    purposes = models.TextField(blank=True)
    legal_basis = models.CharField(max_length=60, blank=True)
    data_subjects = models.JSONField(default=list, blank=True)
    special_categories = models.BooleanField(default=False)
    judicial_data = models.BooleanField(default=False)
    art9_basis = models.CharField(max_length=60, blank=True)
    recipients = models.TextField(blank=True)
    transfers_extra_eu = models.BooleanField(default=False)
    transfer_countries = models.JSONField(default=list, blank=True)
    transfer_safeguards = models.TextField(blank=True)
    retention = models.TextField(blank=True)
    dpia_required = models.BooleanField(default=False)
    dpia_rationale = models.TextField(blank=True)
    owner = _user_fk()
    last_review_date = models.DateField(null=True, blank=True)
    review_period_months = models.PositiveSmallIntegerField(null=True, blank=True)
    next_review_date = models.DateField(null=True, blank=True)
    review_notified_at = models.DateField(null=True, blank=True)
    review_overdue_notified_at = models.DateField(null=True, blank=True)

    class Meta(EntityBase.Meta):
        pass


class Dpia(EntityBase):
    """Valutazione d'impatto: questionario (uso «dpia») + rischi per gli interessati + parere del DPO."""

    processing = models.ForeignKey(
        ProcessingActivity, on_delete=models.PROTECT, related_name="dpias"
    )
    response = models.ForeignKey(
        "questionnaires.QuestionnaireResponse",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    status = models.CharField(max_length=20, blank=True, db_index=True)
    dpo_opinion = models.TextField(blank=True)
    dpo_opinion_date = models.DateField(null=True, blank=True)
    dpo_outcome = models.CharField(max_length=20, blank=True)
    final_outcome = models.CharField(max_length=30, blank=True)

    class Meta(EntityBase.Meta):
        pass


class DpiaRisk(EntityBase):
    """Rischio per gli interessati: ``name`` = descrizione; punteggio = probabilità × gravità, inerente e residuo."""

    dpia = models.ForeignKey(Dpia, on_delete=models.CASCADE, related_name="risks")
    probability = models.CharField(max_length=60, blank=True)
    severity = models.CharField(max_length=60, blank=True)
    score = models.PositiveSmallIntegerField(null=True, blank=True)
    band = models.CharField(max_length=60, blank=True)
    measures = models.TextField(blank=True)
    residual_probability = models.CharField(max_length=60, blank=True)
    residual_severity = models.CharField(max_length=60, blank=True)
    residual_score = models.PositiveSmallIntegerField(null=True, blank=True)
    residual_band = models.CharField(max_length=60, blank=True)

    class Meta(EntityBase.Meta):
        pass


class DataBreach(EntityBase):
    """Violazione di dati personali (registro art. 33.5). Nasce da un incidente con ``personal_data_breach`` o a mano."""

    incident = models.ForeignKey(
        "incidents.Incident", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    awareness_at = models.DateTimeField(null=True, blank=True)
    subject_categories = models.JSONField(default=list, blank=True)
    subjects_count = models.PositiveIntegerField(null=True, blank=True)
    records_count = models.PositiveIntegerField(null=True, blank=True)
    consequences = models.TextField(blank=True)
    risk_level = models.CharField(max_length=12, blank=True)
    authority_decision = models.CharField(max_length=12, blank=True)
    authority_rationale = models.TextField(blank=True)
    subjects_decision = models.CharField(max_length=14, blank=True)
    subjects_rationale = models.TextField(blank=True)
    notified_at = models.DateTimeField(null=True, blank=True)
    authority_protocol = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=20, blank=True, db_index=True)

    class Meta(EntityBase.Meta):
        constraints = [
            *EntityBase.Meta.constraints,
            models.UniqueConstraint(
                fields=["incident"],
                condition=models.Q(incident__isnull=False),
                name="breach_unique_incident",
            ),
        ]


class DataSubjectRequest(EntityBase):
    """Richiesta di un interessato (artt. 15-22): si registra solo un riferimento, non i dati dell'interessato."""

    request_type = models.CharField(max_length=20, blank=True, db_index=True)
    reference = models.CharField(max_length=120, blank=True)
    channel = models.CharField(max_length=60, blank=True)
    received_at = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    extended = models.BooleanField(default=False)
    extension_reason = models.TextField(blank=True)
    identity_verified = models.BooleanField(default=False)
    identity_verified_at = models.DateField(null=True, blank=True)
    identity_verified_by = _user_fk()
    response = models.JSONField(default=list, blank=True)
    rejection_reason = models.TextField(blank=True)
    status = models.CharField(max_length=20, blank=True, db_index=True)
    half_notified_at = models.DateField(null=True, blank=True)
    soon_notified_at = models.DateField(null=True, blank=True)
    overdue_notified_at = models.DateField(null=True, blank=True)

    class Meta(EntityBase.Meta):
        pass


register_entity(
    ProcessingActivity,
    key="processing_activity",
    module="privacy",
    plural="processing",
    prefix="TRT",
    unit_connection="processing-organization",
    assigned_fields=("owner",),
    fields=[
        FieldSpec("processing_role", "select", required=True, choices=PROCESSING_ROLES),
        FieldSpec("purposes", "long_text"),
        FieldSpec("legal_basis", "catalog", catalog="legal_bases"),
        FieldSpec("data_subjects", "multi_catalog", catalog="data_subject_categories"),
        FieldSpec("special_categories", "bool"),
        FieldSpec("judicial_data", "bool"),
        FieldSpec("art9_basis", "catalog", catalog="art9_conditions"),
        FieldSpec("recipients", "long_text"),
        FieldSpec("transfers_extra_eu", "bool"),
        FieldSpec("transfer_countries", "text_list"),
        FieldSpec("transfer_safeguards", "long_text"),
        FieldSpec("retention", "long_text"),
        FieldSpec("dpia_required", "bool"),
        FieldSpec("dpia_rationale", "long_text"),
        FieldSpec("owner", "user"),
        FieldSpec("last_review_date", "date"),
        FieldSpec("review_period_months", "number", min_value=1, max_value=60, default=12),
        FieldSpec("next_review_date", "date", editable=False),
    ],
    list_fields=(
        "processing_role",
        "legal_basis",
        "special_categories",
        "dpia_required",
        "next_review_date",
    ),
    filter_fields=("processing_role", "legal_basis", "dpia_required"),
)
register_entity(
    Dpia,
    key="dpia",
    module="privacy",
    plural="dpias",
    prefix="DPIA",
    name_derived=True,
    fields=[
        FieldSpec("processing", "ref", required=True, ref_entity="processing_activity"),
        FieldSpec("response", "ref", editable=False, ref_entity="questionnaire_response"),
        FieldSpec("status", "select", editable=False, choices=DPIA_STATES),
        FieldSpec("dpo_opinion", "long_text"),
        FieldSpec("dpo_opinion_date", "date"),
        FieldSpec(
            "dpo_outcome", "select", choices=("favorable", "with_reservations", "unfavorable")
        ),
        FieldSpec(
            "final_outcome", "select", choices=("no_high_residual", "high_residual_consultation")
        ),
    ],
    list_fields=("processing", "status", "dpo_outcome", "final_outcome"),
    filter_fields=("status", "processing"),
)
register_entity(
    DpiaRisk,
    key="dpia_risk",
    module="privacy",
    plural="dpia-risks",
    nav=False,
    fields=[
        FieldSpec("dpia", "ref", required=True, ref_entity="dpia"),
        FieldSpec("probability", "catalog", catalog="dpia_levels"),
        FieldSpec("severity", "catalog", catalog="dpia_levels"),
        FieldSpec("score", "number", editable=False),
        FieldSpec("band", "catalog", editable=False, catalog="dpia_bands"),
        FieldSpec("measures", "long_text"),
        FieldSpec("residual_probability", "catalog", catalog="dpia_levels"),
        FieldSpec("residual_severity", "catalog", catalog="dpia_levels"),
        FieldSpec("residual_score", "number", editable=False),
        FieldSpec("residual_band", "catalog", editable=False, catalog="dpia_bands"),
    ],
    list_fields=("dpia", "probability", "severity", "score", "band"),
    filter_fields=("dpia",),
)
register_entity(
    DataBreach,
    key="data_breach",
    module="privacy",
    plural="breaches",
    prefix="DBR",
    fields=[
        FieldSpec("incident", "ref", editable=False, ref_entity="incident"),
        FieldSpec("awareness_at", "datetime"),
        FieldSpec("subject_categories", "multi_catalog", catalog="data_subject_categories"),
        FieldSpec("subjects_count", "number", min_value=0),
        FieldSpec("records_count", "number", min_value=0),
        FieldSpec("consequences", "long_text"),
        FieldSpec("risk_level", "select", choices=("none", "unlikely", "likely", "high")),
        FieldSpec("authority_decision", "select", choices=("notify", "not_notify")),
        FieldSpec("authority_rationale", "long_text"),
        FieldSpec(
            "subjects_decision", "select", choices=("communicate", "not_required", "deferred")
        ),
        FieldSpec("subjects_rationale", "long_text"),
        FieldSpec("notified_at", "datetime"),
        FieldSpec("authority_protocol", "text", max_length=200),
        FieldSpec("status", "select", editable=False, choices=BREACH_STATES),
    ],
    list_fields=("status", "risk_level", "authority_decision", "awareness_at"),
    filter_fields=("status", "risk_level", "authority_decision"),
)
register_entity(
    DataSubjectRequest,
    key="data_subject_request",
    module="privacy",
    plural="requests",
    prefix="RIC",
    name_derived=True,
    fields=[
        FieldSpec("request_type", "select", required=True, choices=REQUEST_TYPES),
        FieldSpec("reference", "text", max_length=120),
        FieldSpec("channel", "text", max_length=60),
        FieldSpec("received_at", "date", required=True),
        FieldSpec("due_date", "date", editable=False),
        FieldSpec("extended", "bool", editable=False),
        FieldSpec("extension_reason", "long_text", editable=False),
        FieldSpec("identity_verified", "bool"),
        FieldSpec("identity_verified_at", "date", editable=False),
        FieldSpec("identity_verified_by", "user", editable=False),
        FieldSpec("response", "files"),
        FieldSpec("rejection_reason", "long_text"),
        FieldSpec("status", "select", editable=False, choices=REQUEST_STATES),
    ],
    list_fields=("request_type", "received_at", "due_date", "status", "identity_verified"),
    filter_fields=("request_type", "status"),
)
