from django.conf import settings
from django.db import models

from apps.entities.modelfields import FieldSpec
from apps.entities.models import EntityBase
from apps.entities.registry import register_entity

VERSION_STATES = ("draft", "published", "withdrawn")
RESPONSE_STATES = ("draft", "submitted", "in_review", "approved", "rejected")


class QuestionnaireTemplate(EntityBase):
    """Modello di questionario (§8): il contenuto sta nelle sue versioni (``TemplateVersion``)."""

    code = models.CharField(max_length=40, blank=True)
    usage = models.CharField(max_length=60, blank=True)

    class Meta(EntityBase.Meta):
        pass


class TemplateVersion(EntityBase):
    """Versione di un template: modificabile in bozza, immutabile da «pubblicata». ``structure`` = JSON di ``engine``."""

    template = models.ForeignKey(
        QuestionnaireTemplate, on_delete=models.CASCADE, related_name="versions"
    )
    number = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=20, blank=True, db_index=True)
    structure = models.JSONField(default=dict, blank=True)
    published_at = models.DateField(null=True, blank=True)

    class Meta(EntityBase.Meta):
        pass


class QuestionnaireResponse(EntityBase):
    """Compilazione di una versione per un oggetto valutato generico (``subject_type``/``subject_id``)."""

    template_version = models.ForeignKey(
        TemplateVersion, on_delete=models.PROTECT, related_name="responses"
    )
    subject_type = models.CharField(max_length=60, blank=True)
    subject_id = models.CharField(max_length=40, blank=True, db_index=True)
    respondent = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    answers = models.JSONField(default=dict, blank=True)
    review_comments = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=20, blank=True, db_index=True)
    score = models.FloatField(null=True, blank=True)
    max_score = models.FloatField(null=True, blank=True)
    outcome = models.JSONField(default=dict, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)

    class Meta(EntityBase.Meta):
        pass


register_entity(
    QuestionnaireTemplate,
    key="questionnaire_template",
    module="questionnaires",
    plural="templates",
    business_key=("code",),
    search_fields=("code",),
    fields=[
        FieldSpec("code", "text", required=True, max_length=40),
        FieldSpec("usage", "catalog", required=True, catalog="questionnaire_usages"),
    ],
    list_fields=("code", "usage"),
    filter_fields=("usage",),
)
register_entity(
    TemplateVersion,
    key="questionnaire_version",
    module="questionnaires",
    plural="versions",
    nav=False,
    name_derived=True,
    business_key=("template", "number"),
    fields=[
        FieldSpec("template", "ref", required=True, ref_entity="questionnaire_template"),
        FieldSpec("number", "number", editable=False),
        FieldSpec("status", "select", editable=False, choices=VERSION_STATES),
        FieldSpec("structure", "json", default={"sections": []}),
        FieldSpec("published_at", "date", editable=False),
    ],
    list_fields=("template", "number", "status", "published_at"),
    filter_fields=("template", "status"),
)
register_entity(
    QuestionnaireResponse,
    key="questionnaire_response",
    module="questionnaires",
    plural="responses",
    nav=False,
    name_derived=True,
    assigned_fields=("respondent",),
    fields=[
        FieldSpec("template_version", "ref", required=True, ref_entity="questionnaire_version"),
        FieldSpec("subject_type", "text", max_length=60),
        FieldSpec("subject_id", "text", max_length=40),
        FieldSpec("respondent", "user"),
        FieldSpec("answers", "json", default={}),
        FieldSpec("review_comments", "json", default={}),
        FieldSpec("status", "select", editable=False, choices=RESPONSE_STATES),
        FieldSpec("score", "number", editable=False),
        FieldSpec("max_score", "number", editable=False),
        FieldSpec("outcome", "json", editable=False),
        FieldSpec("submitted_at", "date", editable=False),
    ],
    list_fields=("template_version", "status", "score", "respondent"),
    filter_fields=("template_version", "status", "subject_type", "subject_id", "respondent"),
)
