from django.conf import settings
from django.db import models

from apps.entities.modelfields import FieldSpec
from apps.entities.models import EntityBase
from apps.entities.registry import register_entity

PROGRAM_STATES = ("draft", "approved", "closed")
AUDIT_STATES = ("planned", "in_progress", "report", "closed")
AUDIT_TYPES = ("internal", "external", "supplier")
FINDING_TYPES = ("major", "minor", "observation", "improvement")
FINDING_STATES = ("open", "in_remediation", "closed")
RESULTS = ("not_verified", "compliant", "non_compliant", "observation")
REQUEST_STATES = ("open", "fulfilled")


class AuditProgram(EntityBase):
    """Piano annuale di audit: un programma per anno."""

    year = models.PositiveSmallIntegerField(null=True, blank=True, db_index=True)
    objectives = models.TextField(blank=True)
    document = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=20, blank=True, db_index=True)

    class Meta(EntityBase.Meta):
        pass


class Audit(EntityBase):
    """Audit interno, verifica esterna/ispezione o audit su fornitore. Codice ``AUD-AAAA-nn`` (progressivo per anno)."""

    code = models.CharField(max_length=24, blank=True)
    audit_type = models.CharField(max_length=12, blank=True, db_index=True)
    program = models.ForeignKey(
        AuditProgram, null=True, blank=True, on_delete=models.SET_NULL, related_name="audits"
    )
    planned_start = models.DateField(null=True, blank=True)
    planned_end = models.DateField(null=True, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    external_auditors = models.JSONField(default=list, blank=True)
    report = models.JSONField(default=list, blank=True)
    no_findings = models.BooleanField(default=False)
    no_findings_reason = models.TextField(blank=True)
    status = models.CharField(max_length=20, blank=True, db_index=True)

    class Meta(EntityBase.Meta):
        pass


class AuditChecklistItem(EntityBase):
    """Voce di checklist: nata da un requisito o da una domanda di un template di questionario (uso «audit»)."""

    audit = models.ForeignKey(Audit, on_delete=models.CASCADE, related_name="checklist")
    item_key = models.CharField(
        max_length=80
    )  # req:<id> | tpl:<codice domanda>: rende la generazione idempotente
    source = models.CharField(max_length=12, blank=True)
    requirement = models.ForeignKey(
        "compliance.Requirement", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    position = models.PositiveIntegerField(default=0)
    question = models.TextField(blank=True)
    result = models.CharField(max_length=20, blank=True, db_index=True)
    notes = models.TextField(blank=True)
    evidence = models.JSONField(default=list, blank=True)

    class Meta(EntityBase.Meta):
        pass


class Finding(EntityBase):
    """Rilievo. ``name`` = titolo, ``description`` = descrizione. I requisiti e l'articolazione responsabile sono collegamenti."""

    audit = models.ForeignKey(Audit, on_delete=models.PROTECT, related_name="findings")
    checklist_item = models.ForeignKey(
        AuditChecklistItem, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    finding_type = models.CharField(max_length=20, blank=True, db_index=True)
    due_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, blank=True, db_index=True)
    closure_note = models.TextField(blank=True)
    proposal_sent_for = models.JSONField(
        default=list, blank=True
    )  # requisiti già avvisati (fuori dallo storico)

    class Meta(EntityBase.Meta):
        pass


class InspectionRequest(EntityBase):
    """Richiesta dell'ispettore (verifiche esterne) e documenti consegnati."""

    audit = models.ForeignKey(Audit, on_delete=models.CASCADE, related_name="requests")
    requested_at = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    status = models.CharField(max_length=20, blank=True, db_index=True)
    delivered = models.JSONField(default=list, blank=True)
    delivered_at = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta(EntityBase.Meta):
        pass


register_entity(
    AuditProgram,
    key="audit_program",
    module="audit",
    plural="programs",
    name_derived=True,
    business_key=("year",),
    fields=[
        FieldSpec("year", "number", required=True, min_value=2000, max_value=2100),
        FieldSpec("objectives", "long_text"),
        FieldSpec("document", "files"),
        FieldSpec("status", "select", editable=False, choices=PROGRAM_STATES),
    ],
    list_fields=("year", "status"),
    filter_fields=("status",),
)
register_entity(
    Audit,
    key="audit",
    module="audit",
    plural="audits",
    search_fields=("code",),
    assigned_fields=(),
    fields=[
        FieldSpec("code", "text", editable=False),
        FieldSpec("audit_type", "select", required=True, choices=AUDIT_TYPES),
        FieldSpec("program", "ref", ref_entity="audit_program"),
        FieldSpec("planned_start", "date"),
        FieldSpec("planned_end", "date"),
        FieldSpec("start_date", "date", editable=False),
        FieldSpec("end_date", "date", editable=False),
        FieldSpec("external_auditors", "text_list"),
        FieldSpec("report", "files"),
        FieldSpec("no_findings", "bool"),
        FieldSpec("no_findings_reason", "long_text"),
        FieldSpec("status", "select", editable=False, choices=AUDIT_STATES),
    ],
    list_fields=("code", "audit_type", "status", "planned_start", "planned_end"),
    filter_fields=("audit_type", "status"),
)
register_entity(
    AuditChecklistItem,
    key="audit_checklist_item",
    module="audit",
    plural="checklist",
    nav=False,
    name_derived=True,
    business_key=("audit", "item_key"),
    fields=[
        FieldSpec("audit", "ref", required=True, ref_entity="audit"),
        FieldSpec("item_key", "text", editable=False, max_length=80),
        FieldSpec("source", "select", editable=False, choices=("requirement", "template")),
        FieldSpec("requirement", "ref", editable=False, ref_entity="requirement"),
        FieldSpec("position", "number", editable=False),
        FieldSpec("question", "long_text"),
        FieldSpec("result", "select", choices=RESULTS, default="not_verified"),
        FieldSpec("notes", "long_text"),
        FieldSpec("evidence", "files"),
    ],
    list_fields=("audit", "result"),
    filter_fields=("audit", "result", "source"),
)
register_entity(
    Finding,
    key="finding",
    module="audit",
    plural="findings",
    prefix="FND",
    code_digits=4,
    unit_connection="finding-organization",
    fields=[
        FieldSpec("audit", "ref", required=True, ref_entity="audit"),
        FieldSpec("checklist_item", "ref", ref_entity="audit_checklist_item"),
        FieldSpec("finding_type", "select", required=True, choices=FINDING_TYPES),
        FieldSpec("due_date", "date"),
        FieldSpec("status", "select", editable=False, choices=FINDING_STATES),
        FieldSpec("closure_note", "long_text", editable=False),
    ],
    list_fields=("finding_type", "status", "audit", "due_date"),
    filter_fields=("finding_type", "status", "audit"),
)
register_entity(
    InspectionRequest,
    key="inspection_request",
    module="audit",
    plural="requests",
    nav=False,
    assigned_fields=("owner",),
    fields=[
        FieldSpec("audit", "ref", required=True, ref_entity="audit"),
        FieldSpec("requested_at", "date"),
        FieldSpec("due_date", "date"),
        FieldSpec("owner", "user"),
        FieldSpec("status", "select", editable=False, choices=REQUEST_STATES),
        FieldSpec("delivered", "files"),
        FieldSpec("delivered_at", "date"),
        FieldSpec("notes", "long_text"),
    ],
    list_fields=("audit", "due_date", "status"),
    filter_fields=("audit", "status"),
)
