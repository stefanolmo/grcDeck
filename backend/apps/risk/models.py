from django.conf import settings
from django.db import models

from apps.entities.modelfields import FieldSpec
from apps.entities.models import EntityBase
from apps.entities.registry import register_entity


class RiskScenario(EntityBase):
    """Scenario del catalogo rischi (R01…). ``name`` = titolo; ``code`` è la chiave di business (import/export).

    ``scope``: «system» = valutato per gruppo omogeneo; «transversal» = una volta a livello GME.
    I fattori di applicabilità sono una proposta da validare: ``factors_to_verify`` resta vero finché
    qualcuno non salva a mano lo scenario."""

    code = models.CharField(max_length=20, blank=True)
    scope = models.CharField(max_length=20, blank=True)
    threats = models.JSONField(default=list, blank=True)
    vulnerabilities = models.JSONField(default=list, blank=True)
    cia_dimensions = models.JSONField(default=list, blank=True)
    applicability_factors = models.JSONField(default=list, blank=True)
    active = models.BooleanField(default=True)
    factors_to_verify = models.BooleanField(default=False)
    # mostra nel pannello di supporto privilegi e tipi di operazione dei sistemi (es. rischi di autenticazione)
    show_operation_context = models.BooleanField(default=False)

    class Meta(EntityBase.Meta):
        pass


register_entity(
    RiskScenario,
    key="risk_scenario",
    module="risk",
    plural="scenarios",
    business_key=("code",),
    search_fields=("code",),
    fields=[
        FieldSpec("code", "text", required=True, max_length=20),
        FieldSpec(
            "scope", "select", required=True, choices=("system", "transversal"), default="system"
        ),
        FieldSpec("threats", "text_list"),
        FieldSpec("vulnerabilities", "text_list"),
        FieldSpec("cia_dimensions", "multi_select", choices=("R", "I", "D")),
        FieldSpec("applicability_factors", "multi_catalog", catalog="context_factors"),
        FieldSpec("active", "bool", default=True),
        FieldSpec("factors_to_verify", "bool", editable=False),
        FieldSpec("show_operation_context", "bool"),
    ],
    list_fields=("code", "scope", "cia_dimensions", "applicability_factors", "active"),
    filter_fields=("scope", "active"),
)


# --- Campagna di valutazione dei rischi (specifica §5.3–§5.8) -------------------------------------------------------------------
CAMPAIGN_STATES = ("draft", "in_progress", "plan_submitted", "closed")
ASSESSMENT_STATES = ("to_evaluate", "evaluated", "reviewed")
PLAN_STATES = ("draft", "in_review", "submitted", "approved", "superseded")
APPLICABILITY = ("applicable", "excluded")
SYSTEM_STATUS_OK = ("in_esercizio", "")  # sistemi che entrano in una nuova campagna


def _user_fk():
    return models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )


class RiskCampaign(EntityBase):
    """Campagna (es. «Risk assessment 2027»). Le analiste sono i ``responsible_users``. Gli snapshot congelano i dati da cui
    dipendono i calcoli (scale, fasce, soglia, gruppi, fattori, mappatura BIA, opzioni di trattamento)."""

    campaign_code = models.CharField(max_length=24, blank=True)
    year = models.PositiveSmallIntegerField(null=True, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    owner = _user_fk()
    status = models.CharField(max_length=20, blank=True, db_index=True)
    notes = models.TextField(blank=True)
    scale_snapshot = models.JSONField(default=dict, blank=True)
    requirements_snapshot = models.JSONField(default=dict, blank=True)

    class Meta(EntityBase.Meta):
        pass


class CampaignSystem(EntityBase):
    """Sistema nel perimetro della campagna: snapshot dei dati dell'Inventario + fattori e gruppo di questa campagna."""

    campaign = models.ForeignKey(
        RiskCampaign, on_delete=models.CASCADE, related_name="campaign_systems"
    )
    system = models.ForeignKey(
        "inventory.System", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    included = models.BooleanField(default=True)
    system_type = models.CharField(max_length=60, blank=True)
    bia_criticality = models.CharField(max_length=60, blank=True)
    regulatory_qualifications = models.JSONField(default=list, blank=True)
    context_factors = models.JSONField(default=list, blank=True)
    operation_types = models.JSONField(default=list, blank=True)
    group_proposed = models.CharField(max_length=60, blank=True)
    group = models.CharField(max_length=60, blank=True)
    exceptions_notes = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    to_review = models.BooleanField(default=False)

    class Meta(EntityBase.Meta):
        pass


class CampaignGroup(EntityBase):
    """Gruppo omogeneo nella campagna (creato per ogni gruppo del catalogo con almeno un sistema)."""

    campaign = models.ForeignKey(
        RiskCampaign, on_delete=models.CASCADE, related_name="campaign_groups"
    )
    group = models.CharField(max_length=60, blank=True)
    characterizing_factors = models.TextField(blank=True)
    characterizing_factors_auto = models.BooleanField(
        default=True
    )  # vero finché il testo è quello proposto
    reference_criticality_proposed = models.CharField(max_length=60, blank=True)
    reference_criticality = models.CharField(max_length=60, blank=True)
    contains_ict_asset = models.BooleanField(default=False)
    notes = models.TextField(blank=True)

    class Meta(EntityBase.Meta):
        pass


class RiskAssessment(EntityBase):
    """Valutazione di uno scenario per un gruppo (scenari «di sistema») o per tutto il GME (scenari trasversali)."""

    campaign = models.ForeignKey(RiskCampaign, on_delete=models.CASCADE, related_name="assessments")
    scenario = models.ForeignKey(RiskScenario, on_delete=models.PROTECT, related_name="assessments")
    group = models.ForeignKey(
        CampaignGroup, null=True, blank=True, on_delete=models.CASCADE, related_name="assessments"
    )
    target_type = models.CharField(max_length=20, blank=True)  # group | organization
    applicability_proposed = models.CharField(max_length=20, blank=True)
    applicability = models.CharField(max_length=20, blank=True)
    exclusion_note = models.TextField(blank=True)
    inherent_probability = models.CharField(max_length=60, blank=True)
    inherent_impact_r = models.CharField(max_length=60, blank=True)
    inherent_impact_i = models.CharField(max_length=60, blank=True)
    inherent_impact_d = models.CharField(max_length=60, blank=True)
    inherent_impact_r_proposed = models.CharField(max_length=60, blank=True)
    inherent_impact_i_proposed = models.CharField(max_length=60, blank=True)
    inherent_impact_d_proposed = models.CharField(max_length=60, blank=True)
    inherent_impact = models.CharField(max_length=60, blank=True)
    inherent_score = models.PositiveSmallIntegerField(null=True, blank=True)
    inherent_band = models.CharField(max_length=60, blank=True)
    current_probability = models.CharField(max_length=60, blank=True)
    current_impact_r = models.CharField(max_length=60, blank=True)
    current_impact_i = models.CharField(max_length=60, blank=True)
    current_impact_d = models.CharField(max_length=60, blank=True)
    current_impact = models.CharField(max_length=60, blank=True)
    current_score = models.PositiveSmallIntegerField(null=True, blank=True)
    current_band = models.CharField(max_length=60, blank=True)
    above_threshold = models.BooleanField(default=False)
    rationale = models.TextField(blank=True)
    evaluated_by = _user_fk()
    evaluated_at = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, blank=True, db_index=True)
    to_review = models.BooleanField(default=False)

    class Meta(EntityBase.Meta):
        pass


class TreatmentPlan(EntityBase):
    """Piano di trattamento di una campagna, con revisioni: approvato è bloccato, ogni modifica successiva è una nuova revisione."""

    campaign = models.ForeignKey(RiskCampaign, on_delete=models.CASCADE, related_name="plans")
    revision = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=20, blank=True, db_index=True)
    submitted_at = models.DateField(null=True, blank=True)
    approval_date = models.DateField(null=True, blank=True)
    resolution_reference = models.CharField(max_length=300, blank=True)
    resolution_file = models.JSONField(default=list, blank=True)
    approved_recorded_by = _user_fk()
    notes = models.TextField(blank=True)

    class Meta(EntityBase.Meta):
        pass


class TreatmentItem(EntityBase):
    """Riga del piano: una per rischio. Le misure sono collegamenti alle Azioni, i proprietari alle Organizzazioni."""

    plan = models.ForeignKey(TreatmentPlan, on_delete=models.CASCADE, related_name="items")
    assessment = models.ForeignKey(
        RiskAssessment, on_delete=models.CASCADE, related_name="treatment_items"
    )
    option = models.CharField(max_length=60, blank=True)
    rationale = models.TextField(blank=True)
    expected_probability = models.CharField(max_length=60, blank=True)
    expected_impact_r = models.CharField(max_length=60, blank=True)
    expected_impact_i = models.CharField(max_length=60, blank=True)
    expected_impact_d = models.CharField(max_length=60, blank=True)
    expected_impact = models.CharField(max_length=60, blank=True)
    expected_score = models.PositiveSmallIntegerField(null=True, blank=True)
    expected_band = models.CharField(max_length=60, blank=True)
    inherent_score = models.PositiveSmallIntegerField(null=True, blank=True)
    current_score = models.PositiveSmallIntegerField(null=True, blank=True)
    current_band = models.CharField(max_length=60, blank=True)
    implementation_date = models.DateField(null=True, blank=True)
    implementation_date_proposed = models.DateField(null=True, blank=True)
    priority_rank = models.PositiveSmallIntegerField(null=True, blank=True)
    mandatory = models.BooleanField(default=False)

    class Meta(EntityBase.Meta):
        pass


def _impact_fields(prefix: str, proposed: bool = False):
    out = [FieldSpec(f"{prefix}_impact_{d}", "catalog", catalog="impact_scale") for d in "rid"]
    if proposed:
        out += [
            FieldSpec(
                f"{prefix}_impact_{d}_proposed", "catalog", editable=False, catalog="impact_scale"
            )
            for d in "rid"
        ]
    return out


def _derived_scores(prefix: str, with_threshold: bool = False):
    out = [
        FieldSpec(f"{prefix}_impact", "catalog", editable=False, catalog="impact_scale"),
        FieldSpec(f"{prefix}_score", "number", editable=False),
        FieldSpec(f"{prefix}_band", "catalog", editable=False, catalog="risk_bands"),
    ]
    if with_threshold:
        out.append(FieldSpec("above_threshold", "bool", editable=False))
    return out


register_entity(
    RiskCampaign,
    key="risk_campaign",
    module="risk",
    plural="campaigns",
    fields=[
        FieldSpec("campaign_code", "text", editable=False),
        FieldSpec("year", "number", required=True, min_value=2000, max_value=2100),
        FieldSpec("start_date", "date"),
        FieldSpec("end_date", "date"),
        FieldSpec("owner", "user"),
        FieldSpec("status", "select", editable=False, choices=CAMPAIGN_STATES),
        FieldSpec("notes", "long_text"),
        FieldSpec("scale_snapshot", "json", editable=False),
        FieldSpec("requirements_snapshot", "json", editable=False),
    ],
    list_fields=("campaign_code", "year", "status", "owner"),
    filter_fields=("status", "year"),
)
register_entity(
    CampaignSystem,
    key="campaign_system",
    module="risk",
    plural="campaign-systems",
    nav=False,
    business_key=("campaign", "system"),
    fields=[
        FieldSpec("campaign", "ref", required=True, ref_entity="risk_campaign"),
        FieldSpec("system", "ref", ref_entity="system"),
        FieldSpec("included", "bool", default=True),
        FieldSpec("system_type", "catalog", catalog="system_types"),
        FieldSpec("bia_criticality", "catalog", catalog="bia_scale"),
        FieldSpec(
            "regulatory_qualifications", "multi_catalog", catalog="regulatory_qualifications"
        ),
        FieldSpec("context_factors", "multi_catalog", catalog="context_factors"),
        FieldSpec("operation_types", "multi_catalog", catalog="operation_types"),
        FieldSpec("group_proposed", "catalog", editable=False, catalog="homogeneous_groups"),
        FieldSpec("group", "catalog", catalog="homogeneous_groups"),
        FieldSpec("exceptions_notes", "long_text"),
        FieldSpec("notes", "long_text"),
        FieldSpec("to_review", "bool"),
    ],
    list_fields=("system_type", "bia_criticality", "group", "included"),
    filter_fields=("campaign", "group", "included"),
)
register_entity(
    CampaignGroup,
    key="campaign_group",
    module="risk",
    plural="campaign-groups",
    nav=False,
    name_derived=True,
    business_key=("campaign", "group"),
    fields=[
        FieldSpec("campaign", "ref", required=True, ref_entity="risk_campaign"),
        FieldSpec("group", "catalog", required=True, catalog="homogeneous_groups"),
        FieldSpec("characterizing_factors", "long_text"),
        FieldSpec("reference_criticality_proposed", "catalog", editable=False, catalog="bia_scale"),
        FieldSpec("reference_criticality", "catalog", catalog="bia_scale"),
        FieldSpec("contains_ict_asset", "bool", editable=False),
        FieldSpec("notes", "long_text"),
    ],
    list_fields=("group", "reference_criticality", "contains_ict_asset"),
    filter_fields=("campaign",),
)
register_entity(
    RiskAssessment,
    key="risk_assessment",
    module="risk",
    plural="assessments",
    nav=False,
    name_derived=True,
    business_key=("campaign", "scenario", "group"),
    fields=[
        FieldSpec("campaign", "ref", required=True, ref_entity="risk_campaign"),
        FieldSpec("scenario", "ref", required=True, ref_entity="risk_scenario"),
        FieldSpec("group", "ref", ref_entity="campaign_group"),
        FieldSpec("target_type", "select", editable=False, choices=("group", "organization")),
        FieldSpec(
            "applicability_proposed",
            "select",
            editable=False,
            choices=("applicable", "not_applicable"),
        ),
        FieldSpec("applicability", "select", choices=APPLICABILITY),
        FieldSpec("exclusion_note", "long_text"),
        FieldSpec("inherent_probability", "catalog", catalog="probability_scale"),
        *_impact_fields("inherent", proposed=True),
        *_derived_scores("inherent"),
        FieldSpec("current_probability", "catalog", catalog="probability_scale"),
        *_impact_fields("current"),
        *_derived_scores("current", with_threshold=True),
        FieldSpec("rationale", "long_text"),
        FieldSpec("evaluated_by", "user", editable=False),
        FieldSpec("evaluated_at", "date", editable=False),
        FieldSpec("status", "select", editable=False, choices=ASSESSMENT_STATES),
        FieldSpec("to_review", "bool"),
    ],
    list_fields=(
        "scenario",
        "group",
        "applicability",
        "inherent_score",
        "current_score",
        "current_band",
        "status",
    ),
    filter_fields=("campaign", "group", "current_band", "status", "applicability"),
)
register_entity(
    TreatmentPlan,
    key="treatment_plan",
    module="risk",
    plural="plans",
    prefix="PT",
    nav=False,
    name_derived=True,
    fields=[
        FieldSpec("campaign", "ref", required=True, ref_entity="risk_campaign"),
        FieldSpec("revision", "number", editable=False),
        FieldSpec("status", "select", editable=False, choices=PLAN_STATES),
        FieldSpec("submitted_at", "date", editable=False),
        FieldSpec("approval_date", "date", editable=False),
        FieldSpec("resolution_reference", "text", editable=False, max_length=300),
        FieldSpec("resolution_file", "files", editable=False),
        FieldSpec("approved_recorded_by", "user", editable=False),
        FieldSpec("notes", "long_text"),
    ],
    list_fields=("campaign", "revision", "status", "approval_date"),
    filter_fields=("campaign", "status"),
)
register_entity(
    TreatmentItem,
    key="treatment_item",
    module="risk",
    plural="plan-items",
    nav=False,
    name_derived=True,
    unit_connection="treatment-item-organization",
    fields=[
        FieldSpec("plan", "ref", required=True, ref_entity="treatment_plan"),
        FieldSpec("assessment", "ref", required=True, ref_entity="risk_assessment"),
        FieldSpec("option", "catalog", catalog="treatment_options"),
        FieldSpec("rationale", "long_text"),
        FieldSpec("expected_probability", "catalog", catalog="probability_scale"),
        *_impact_fields("expected"),
        *_derived_scores("expected"),
        FieldSpec("inherent_score", "number", editable=False),
        FieldSpec("current_score", "number", editable=False),
        FieldSpec("current_band", "catalog", editable=False, catalog="risk_bands"),
        FieldSpec("implementation_date", "date"),
        FieldSpec("implementation_date_proposed", "date", editable=False),
        FieldSpec("priority_rank", "number", editable=False),
        FieldSpec("mandatory", "bool", editable=False),
    ],
    list_fields=(
        "assessment",
        "option",
        "current_score",
        "expected_score",
        "priority_rank",
        "implementation_date",
    ),
    filter_fields=("plan", "option"),
)
