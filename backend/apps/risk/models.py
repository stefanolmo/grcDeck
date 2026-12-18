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
    ],
    list_fields=("code", "scope", "cia_dimensions", "applicability_factors", "active"),
    filter_fields=("scope", "active"),
)
