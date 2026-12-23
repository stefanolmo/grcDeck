from django.db import models
from django.utils import timezone

from apps.entities.modelfields import FieldSpec
from apps.entities.models import EntityBase
from apps.entities.registry import register_entity
from apps.risk.models import RiskScenario

SCOPES = ("organization", "qualified_systems")
CLASSIFICATIONS = ("direct", "support", "direct_support", "transversal", "rule")
LINK_TYPES = ("direct", "support")


class Framework(EntityBase):
    """Framework normativo (NIS, PSNC…). ``name`` = codice breve."""

    framework_version = models.CharField(max_length=60, blank=True)
    source = models.CharField(max_length=300, blank=True)
    effective_date = models.DateField(null=True, blank=True)
    default_scope = models.CharField(max_length=30, blank=True)
    default_scope_qualifications = models.JSONField(default=list, blank=True)
    active = models.BooleanField(default=True)

    class Meta(EntityBase.Meta):
        pass


class Requirement(EntityBase):
    """Requisito di un framework. ``name`` = codice (``PR.AA-03.3``), ``description`` = testo completo."""

    framework = models.ForeignKey(Framework, on_delete=models.PROTECT, related_name="requirements")
    function = models.CharField(max_length=4, blank=True, db_index=True)
    category = models.CharField(max_length=12, blank=True, db_index=True)
    measure = models.CharField(max_length=20, blank=True, db_index=True)
    point = models.CharField(max_length=8, blank=True)
    classification = models.CharField(max_length=20, blank=True)
    scope = models.CharField(max_length=30, blank=True)
    scope_qualifications = models.JSONField(default=list, blank=True)
    status_obsolete = models.BooleanField(default=False)
    # misure rafforzate NIS (§6.2, §12.6bis): livello L1–L4 e condizioni di applicabilità specifiche del requisito
    mitigation_level = models.CharField(max_length=60, blank=True, db_index=True)
    applicability_conditions = models.TextField(blank=True)
    # il requisito richiede una procedura documentata (colonna «Proc.» delle misure rafforzate): si copre con un documento di tipo procedura
    requires_procedure = models.BooleanField(default=False, db_index=True)

    class Meta(EntityBase.Meta):
        pass


class RequirementStatus(EntityBase):
    """Stato di attuazione di un requisito a livello GME (una riga per requisito, creata alla prima valutazione)."""

    requirement = models.OneToOneField(
        Requirement, on_delete=models.CASCADE, related_name="status_row"
    )
    state = models.CharField(max_length=40, blank=True, db_index=True)
    na_rationale = models.TextField(blank=True)
    implementation_description = models.TextField(blank=True)
    evidence = models.JSONField(default=list, blank=True)
    last_review_date = models.DateField(null=True, blank=True)
    next_review_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta(EntityBase.Meta):
        pass


class RequirementException(models.Model):
    """Eccezione allo stato GME su un gruppo omogeneo (codice di catalogo) o su un sistema (id)."""

    class Target(models.TextChoices):
        GROUP = "group", "Group"
        SYSTEM = "system", "System"

    status = models.ForeignKey(
        RequirementStatus, on_delete=models.CASCADE, related_name="exceptions"
    )
    target_type = models.CharField(max_length=10, choices=Target.choices)
    target = models.CharField(max_length=64)
    state = models.CharField(max_length=40)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["target_type", "target"]
        constraints = [
            models.UniqueConstraint(
                fields=["status", "target_type", "target"], name="reqexception_unique"
            )
        ]

    def __str__(self):
        return f"{self.status_id} {self.target_type}:{self.target}={self.state}"


class RiskRequirementLink(models.Model):
    """Mappatura rischio ↔ requisito (diretto / di supporto)."""

    scenario = models.ForeignKey(
        RiskScenario, on_delete=models.CASCADE, related_name="requirement_links"
    )
    requirement = models.ForeignKey(
        Requirement, on_delete=models.CASCADE, related_name="risk_links"
    )
    link_type = models.CharField(max_length=10)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["scenario", "requirement"], name="risklink_unique")
        ]

    def __str__(self):
        return f"{self.scenario_id}→{self.requirement_id} {self.link_type}"


register_entity(
    Framework,
    key="framework",
    module="compliance",
    plural="frameworks",
    prefix="FW",
    fields=[
        FieldSpec("framework_version", "text", max_length=60),
        FieldSpec("source", "text", max_length=300),
        FieldSpec("effective_date", "date"),
        FieldSpec("default_scope", "select", choices=SCOPES, default="organization"),
        FieldSpec(
            "default_scope_qualifications", "multi_catalog", catalog="regulatory_qualifications"
        ),
        FieldSpec("active", "bool", default=True),
    ],
    list_fields=("framework_version", "default_scope", "active"),
    business_key=("name",),
)
register_entity(
    Requirement,
    key="requirement",
    module="compliance",
    plural="requirements",
    prefix="REQ",
    business_key=("framework", "name"),
    fields=[
        FieldSpec("framework", "ref", required=True, ref_entity="framework"),
        FieldSpec("function", "text", editable=False),
        FieldSpec("category", "text", editable=False),
        FieldSpec("measure", "text", editable=False),
        FieldSpec("point", "text", editable=False),
        FieldSpec("classification", "select", choices=CLASSIFICATIONS),
        FieldSpec("scope", "select", choices=SCOPES),
        FieldSpec("scope_qualifications", "multi_catalog", catalog="regulatory_qualifications"),
        FieldSpec("status_obsolete", "bool"),
        FieldSpec("mitigation_level", "catalog", catalog="mitigation_levels"),
        FieldSpec("applicability_conditions", "long_text"),
        FieldSpec("requires_procedure", "bool"),
    ],
    list_fields=("framework", "function", "category", "classification", "scope"),
    filter_fields=(
        "framework",
        "function",
        "classification",
        "scope",
        "mitigation_level",
        "requires_procedure",
    ),
)
register_entity(
    RequirementStatus,
    key="requirement_status",
    module="compliance",
    plural="requirement-statuses",
    prefix="ATT",
    code_digits=4,
    unit_connection="requirement-status-organization",
    name_derived=True,
    business_key=("requirement",),
    fields=[
        FieldSpec("requirement", "ref", required=True, ref_entity="requirement"),
        FieldSpec("state", "catalog", required=True, catalog="requirement_status_weights"),
        FieldSpec("na_rationale", "long_text"),
        FieldSpec("implementation_description", "long_text"),
        FieldSpec("evidence", "files"),
        FieldSpec("last_review_date", "date"),
        FieldSpec("next_review_date", "date"),
        FieldSpec("notes", "long_text"),
    ],
    list_fields=("requirement", "state", "next_review_date"),
    filter_fields=("state",),
)
