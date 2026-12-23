"""Continuità operativa (§12): campagne BIA, schede BIA per attività foglia, esito per sistema alla chiusura."""

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.entities.modelfields import FieldSpec
from apps.entities.models import EntityBase
from apps.entities.registry import register_entity

CAMPAIGN_STATES = ("draft", "in_progress", "closed")
TEST_STATES = ("planned", "in_progress", "executed", "closed", "cancelled")
TEST_OUTCOMES = ("passed", "partial", "failed")
ITEM_OUTCOMES = ("passed", "failed")
RECORD_STATES = ("to_fill", "filling", "validated")


def _user_fk():
    return models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )


class BiaCampaign(EntityBase):
    """Campagna BIA (``BIA-AAAA``). Non c'è un'approvazione complessiva: si chiude quando tutte le aree hanno convalidato."""

    code = models.CharField(max_length=24, blank=True)
    year = models.PositiveSmallIntegerField(null=True, blank=True, db_index=True)
    start_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    coordinator = _user_fk()
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=20, blank=True, db_index=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    perimeter = models.JSONField(default=list, blank=True)  # attività foglia all'avvio (snapshot)

    class Meta(EntityBase.Meta):
        pass


class BiaRecord(EntityBase):
    """Scheda BIA di un'attività foglia in una campagna: ciò che si compila e si convalida (§12.4)."""

    campaign = models.ForeignKey(BiaCampaign, on_delete=models.PROTECT, related_name="records")
    activity = models.ForeignKey(
        "inventory.Process", on_delete=models.PROTECT, related_name="bia_records"
    )
    owner_unit = models.ForeignKey(
        "inventory.Organization", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    owner = _user_fk()
    status = models.CharField(max_length=20, blank=True, db_index=True)
    superseded = models.BooleanField(
        default=False
    )  # l'attività ha ora dei figli: scheda solo storica
    sl_homogeneous = models.BooleanField(default=True)
    critical_windows = models.JSONField(default=list, blank=True)
    rto_single = models.PositiveIntegerField(null=True, blank=True)
    rto_outside = models.PositiveIntegerField(null=True, blank=True)
    rto_reference = models.PositiveIntegerField(null=True, blank=True)
    rpo = models.PositiveIntegerField(null=True, blank=True)
    impact_table_proposed = models.JSONField(default=dict, blank=True)
    impact_table = models.JSONField(default=dict, blank=True)
    nis_macro_areas = models.JSONField(default=list, blank=True)
    specific_regulations = models.JSONField(default=list, blank=True)
    other_dependencies = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    soon_notified_at = models.DateField(null=True, blank=True)
    overdue_notified_at = models.DateField(null=True, blank=True)

    class Meta(EntityBase.Meta):
        constraints = [
            *EntityBase.Meta.constraints,
            models.UniqueConstraint(fields=["campaign", "activity"], name="biarecord_unique"),
        ]


class BiaSystemResult(models.Model):
    """Esito per sistema alla chiusura di una campagna (§12.3 punto 2, §12.6ter): righe congelate, con il dettaglio del calcolo."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(
        BiaCampaign, on_delete=models.CASCADE, related_name="system_results"
    )
    system_id = models.UUIDField(db_index=True)
    system_code = models.CharField(max_length=24)
    system_name = models.CharField(max_length=255)
    criticality = models.CharField(max_length=60, blank=True)
    criticality_source = models.CharField(max_length=10, blank=True)
    detail = models.JSONField(default=dict, blank=True)
    served = models.JSONField(default=list, blank=True)  # [{code, name, rto_reference, rpo}]
    rto_min = models.PositiveIntegerField(null=True, blank=True)
    rpo_min = models.PositiveIntegerField(null=True, blank=True)
    psnc = models.BooleanField(default=False)
    nis2 = models.BooleanField(default=False)
    relevance_category = models.CharField(max_length=60, blank=True)
    mitigation_level = models.CharField(max_length=60, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["system_code"]
        constraints = [
            models.UniqueConstraint(fields=["campaign", "system_id"], name="biasystemresult_unique")
        ]

    def __str__(self):
        return f"{self.campaign_id} {self.system_code}"


class ContinuityPlan(EntityBase):
    """Piano di continuità (``PCO-###``): il contenuto è un Documento (§7); qui i dati di continuità (§12.9)."""

    plan_type = models.CharField(max_length=60, blank=True)
    document = models.ForeignKey(
        "policies.Document", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    strategies = models.TextField(blank=True)
    activation_criteria = models.TextField(blank=True)
    escalation = models.TextField(blank=True)
    team = models.JSONField(default=list, blank=True)  # [{person, role}]
    test_frequency_months = models.PositiveSmallIntegerField(null=True, blank=True)
    last_test_date = models.DateField(null=True, blank=True)
    next_test_date = models.DateField(null=True, blank=True)
    status = models.CharField(
        max_length=12, blank=True, db_index=True
    )  # current | not_current (dal documento)
    test_due_notified_at = models.DateField(null=True, blank=True)

    class Meta(EntityBase.Meta):
        pass


class ContinuityTestProgram(EntityBase):
    """Programma annuale dei test di continuità."""

    year = models.PositiveSmallIntegerField(null=True, blank=True, db_index=True)
    notes = models.TextField(blank=True)

    class Meta(EntityBase.Meta):
        pass


class ContinuityTest(EntityBase):
    """Test di ripristino o esercitazione (``TST-AAAA-nn``)."""

    code = models.CharField(max_length=24, blank=True)
    program = models.ForeignKey(
        ContinuityTestProgram,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="tests",
    )
    test_type = models.CharField(max_length=60, blank=True)
    planned_date = models.DateField(null=True, blank=True)
    executed_date = models.DateField(null=True, blank=True)
    overall_outcome = models.CharField(max_length=10, blank=True)
    summary = models.TextField(blank=True)
    report = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=20, blank=True, db_index=True)
    soon_notified_at = models.DateField(null=True, blank=True)

    class Meta(EntityBase.Meta):
        pass


class ContinuityTestItem(EntityBase):
    """Voce di un test: un sistema o un'attività, con obiettivi (dalla BIA) e risultati misurati."""

    test = models.ForeignKey(ContinuityTest, on_delete=models.CASCADE, related_name="items")
    system = models.ForeignKey(
        "inventory.System", null=True, blank=True, on_delete=models.CASCADE, related_name="+"
    )
    activity = models.ForeignKey(
        "inventory.Process", null=True, blank=True, on_delete=models.CASCADE, related_name="+"
    )
    expected_rto = models.PositiveIntegerField(null=True, blank=True)
    expected_rpo = models.PositiveIntegerField(null=True, blank=True)
    measured_recovery = models.PositiveIntegerField(null=True, blank=True)
    measured_data_loss = models.PositiveIntegerField(null=True, blank=True)
    outcome = models.CharField(max_length=10, blank=True)
    notes = models.TextField(blank=True)
    proposal_applied = models.BooleanField(default=False)

    class Meta(EntityBase.Meta):
        pass


register_entity(
    BiaCampaign,
    key="bia_campaign",
    module="bcm",
    plural="campaigns",
    name_derived=True,
    search_fields=("code",),
    fields=[
        FieldSpec("code", "text", editable=False),
        FieldSpec("year", "number", required=True, min_value=2000, max_value=2100),
        FieldSpec("start_date", "date"),
        FieldSpec("due_date", "date"),
        FieldSpec("coordinator", "user"),
        FieldSpec("notes", "long_text"),
        FieldSpec("status", "select", editable=False, choices=CAMPAIGN_STATES),
        FieldSpec("closed_at", "datetime", editable=False),
        FieldSpec("perimeter", "json", editable=False),
    ],
    list_fields=("year", "status", "due_date"),
    filter_fields=("status", "year"),
)
register_entity(
    BiaRecord,
    key="bia_record",
    module="bcm",
    plural="records",
    nav=False,
    name_derived=True,
    unit_connection="bia-record-organization",
    assigned_fields=("owner",),
    fields=[
        FieldSpec("campaign", "ref", required=True, ref_entity="bia_campaign"),
        FieldSpec("activity", "ref", required=True, ref_entity="process"),
        FieldSpec("owner_unit", "ref", ref_entity="organization"),
        FieldSpec("owner", "user"),
        FieldSpec("status", "select", editable=False, choices=RECORD_STATES),
        FieldSpec("superseded", "bool", editable=False),
        FieldSpec("sl_homogeneous", "bool", default=True),
        FieldSpec("critical_windows", "json"),
        FieldSpec("rto_single", "number", min_value=0, unit="minutes"),
        FieldSpec("rto_outside", "number", min_value=0, unit="minutes"),
        FieldSpec("rto_reference", "number", editable=False, unit="minutes"),
        FieldSpec("rpo", "number", min_value=0, unit="minutes"),
        FieldSpec("impact_table_proposed", "json", editable=False),
        FieldSpec("impact_table", "json"),
        FieldSpec("nis_macro_areas", "json"),
        FieldSpec("specific_regulations", "multi_catalog", catalog="specific_regulations"),
        FieldSpec("other_dependencies", "long_text"),
        FieldSpec("notes", "long_text"),
    ],
    list_fields=("activity", "owner_unit", "status", "rto_reference"),
    filter_fields=("campaign", "status", "owner_unit"),
)

register_entity(
    ContinuityPlan,
    key="continuity_plan",
    module="bcm",
    plural="plans",
    prefix="PCO",
    fields=[
        FieldSpec("plan_type", "catalog", required=True, catalog="continuity_plan_types"),
        FieldSpec("document", "ref", ref_entity="document"),
        FieldSpec("strategies", "long_text"),
        FieldSpec("activation_criteria", "long_text"),
        FieldSpec("escalation", "long_text"),
        FieldSpec("team", "json"),
        FieldSpec("test_frequency_months", "number", min_value=1, max_value=120),
        FieldSpec("last_test_date", "date", editable=False),
        FieldSpec("next_test_date", "date", editable=False),
        FieldSpec("status", "select", editable=False, choices=("current", "not_current")),
    ],
    list_fields=("plan_type", "status", "last_test_date", "next_test_date"),
    filter_fields=("plan_type", "status"),
)
register_entity(
    ContinuityTestProgram,
    key="continuity_test_program",
    module="bcm",
    plural="test-programs",
    name_derived=True,
    business_key=("year",),
    fields=[
        FieldSpec("year", "number", required=True, min_value=2000, max_value=2100),
        FieldSpec("notes", "long_text"),
    ],
    list_fields=("year",),
)
register_entity(
    ContinuityTest,
    key="continuity_test",
    module="bcm",
    plural="tests",
    name_derived=True,
    search_fields=("code",),
    fields=[
        FieldSpec("code", "text", editable=False),
        FieldSpec("program", "ref", ref_entity="continuity_test_program"),
        FieldSpec("test_type", "catalog", required=True, catalog="continuity_test_types"),
        FieldSpec("planned_date", "date"),
        FieldSpec("executed_date", "date"),
        FieldSpec("overall_outcome", "select", choices=TEST_OUTCOMES),
        FieldSpec("summary", "long_text"),
        FieldSpec("report", "files"),
        FieldSpec("status", "select", editable=False, choices=TEST_STATES),
    ],
    list_fields=("test_type", "planned_date", "status", "overall_outcome"),
    filter_fields=("status", "test_type", "program"),
)
register_entity(
    ContinuityTestItem,
    key="continuity_test_item",
    module="bcm",
    plural="test-items",
    nav=False,
    name_derived=True,
    fields=[
        FieldSpec("test", "ref", required=True, ref_entity="continuity_test"),
        FieldSpec("system", "ref", editable=False, ref_entity="system"),
        FieldSpec("activity", "ref", editable=False, ref_entity="process"),
        FieldSpec("expected_rto", "number", min_value=0, unit="minutes"),
        FieldSpec("expected_rpo", "number", min_value=0, unit="minutes"),
        FieldSpec("measured_recovery", "number", min_value=0, unit="minutes"),
        FieldSpec("measured_data_loss", "number", min_value=0, unit="minutes"),
        FieldSpec("outcome", "select", choices=ITEM_OUTCOMES),
        FieldSpec("notes", "long_text"),
        FieldSpec("proposal_applied", "bool", editable=False),
    ],
    list_fields=("system", "activity", "measured_recovery", "outcome"),
    filter_fields=("test",),
)
