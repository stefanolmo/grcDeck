from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.entities.modelfields import FieldSpec
from apps.entities.models import EntityBase
from apps.entities.registry import register_entity

DOCUMENT_STATES = ("draft", "in_review", "in_approval", "published", "withdrawn")
VERSION_STATES = ("draft", "in_review", "in_approval", "published", "superseded", "withdrawn")
IN_FLIGHT = ("draft", "in_review", "in_approval")
EXTRACTION = ("pending", "done", "empty", "failed", "unsupported")


def _user_fk():
    return models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )


class Document(EntityBase):
    """Politica, procedura, istruzione o piano. Il ciclo di vita sta sulle versioni (``DocumentVersion``);
    ``status`` e ``current_version`` ne sono lo specchio calcolato (più «ritirato», impostato sul documento)."""

    code = models.CharField(max_length=24, blank=True)
    doc_type = models.CharField(max_length=60, blank=True)
    policy_areas = models.JSONField(default=list, blank=True)
    owner = _user_fk()
    approver = _user_fk()
    review_period_months = models.PositiveSmallIntegerField(null=True, blank=True)
    next_review_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, blank=True, db_index=True)
    current_version = models.ForeignKey(
        "policies.DocumentVersion",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    # promemoria di revisione già inviati (contabilità interna, fuori dallo storico)
    review_notified_at = models.DateField(null=True, blank=True)
    review_overdue_notified_at = models.DateField(null=True, blank=True)

    class Meta(EntityBase.Meta):
        pass


class DocumentVersion(EntityBase):
    """Versione di un documento: immutabile dall'invio in approvazione in poi. Il testo estratto non fa parte dell'API."""

    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="versions")
    number = models.CharField(max_length=20)
    file = models.JSONField(default=list, blank=True)  # un solo FileEntry
    change_notes = models.TextField(blank=True)
    status = models.CharField(max_length=20, blank=True, db_index=True)
    extraction_status = models.CharField(max_length=12, blank=True)
    extracted_file_id = models.CharField(
        max_length=40, blank=True
    )  # file da cui deriva extracted_text
    extracted_text = models.TextField(blank=True)
    approved_by = _user_fk()
    approved_at = models.DateField(null=True, blank=True)
    resolution_reference = models.CharField(max_length=300, blank=True)
    resolution_file = models.JSONField(default=list, blank=True)
    published_at = models.DateField(null=True, blank=True)

    class Meta(EntityBase.Meta):
        pass


class Distribution(models.Model):
    """Evidenza della diffusione di una versione alle articolazioni destinatarie (GV.PO-01.3)."""

    version = models.ForeignKey(
        DocumentVersion, on_delete=models.CASCADE, related_name="distributions"
    )
    created_at = models.DateTimeField(default=timezone.now)
    units = models.JSONField(default=list)  # [{"id", "name"}]
    recipients = models.PositiveIntegerField(default=0)
    unreachable = models.JSONField(default=list)  # persone delle articolazioni senza utente GRaCe
    by = _user_fk()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.version_id} {self.created_at:%Y-%m-%d}"


class Acknowledgement(models.Model):
    """Presa visione individuale: da leggere → letto (data e ora)."""

    version = models.ForeignKey(
        DocumentVersion, on_delete=models.CASCADE, related_name="acknowledgements"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="acknowledgements"
    )
    created_at = models.DateTimeField(default=timezone.now)
    opened_at = models.DateTimeField(null=True, blank=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    last_reminder_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(
        null=True, blank=True
    )  # versione ritirata o superata prima della lettura

    class Meta:
        constraints = [models.UniqueConstraint(fields=["version", "user"], name="ack_unique")]
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.version_id}:{self.user_id}"


register_entity(
    Document,
    key="document",
    module="policies",
    plural="documents",
    unit_connection="document-owner-unit",
    search_fields=("code",),
    fields=[
        FieldSpec("code", "text", editable=False),
        FieldSpec("doc_type", "catalog", required=True, catalog="document_types"),
        FieldSpec("policy_areas", "multi_catalog", catalog="policy_areas"),
        FieldSpec("owner", "user"),
        FieldSpec("approver", "user"),
        FieldSpec("review_period_months", "number", min_value=1, max_value=120),
        FieldSpec("next_review_date", "date", editable=False),
        FieldSpec("status", "select", editable=False, choices=DOCUMENT_STATES),
        FieldSpec("current_version", "ref", editable=False, ref_entity="document_version"),
    ],
    list_fields=("code", "doc_type", "status", "owner", "next_review_date"),
    filter_fields=("doc_type", "status"),
    assigned_fields=("owner",),
)
register_entity(
    DocumentVersion,
    key="document_version",
    module="policies",
    plural="versions",
    nav=False,
    name_derived=True,
    business_key=("document", "number"),
    fields=[
        FieldSpec("document", "ref", required=True, ref_entity="document"),
        FieldSpec("number", "text", required=True, max_length=20),
        FieldSpec("file", "files"),
        FieldSpec("change_notes", "long_text", required=True),
        FieldSpec("status", "select", editable=False, choices=VERSION_STATES),
        FieldSpec("extraction_status", "select", editable=False, choices=EXTRACTION),
        FieldSpec("approved_by", "user", editable=False),
        FieldSpec("approved_at", "date", editable=False),
        FieldSpec("resolution_reference", "text", editable=False, max_length=300),
        FieldSpec("resolution_file", "files", editable=False),
        FieldSpec("published_at", "date", editable=False),
    ],
    list_fields=("document", "number", "status", "published_at"),
    filter_fields=("document", "status"),
)
