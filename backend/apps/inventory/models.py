"""Inventario: tipi di elemento del patrimonio informativo e organizzativo.

L'ordine di registrazione è l'ordine delle schede nell'interfaccia. Sono tutti ``EntityBase``: i campi
specifici si aggiungono dall'amministrazione (campi personalizzati) e le relazioni sono connessioni
(vedi ``apps/entities/defaults.py``).
"""

from django.conf import settings
from django.db import models

from apps.entities.modelfields import FieldSpec
from apps.entities.models import EntityBase
from apps.entities.registry import register_entity


class System(EntityBase):
    """Sistema informativo e di rete (definizione normativa nel testo di aiuto). Prima scheda dell'Inventario.

    ``bia_criticality`` è calcolata (massimo delle criticità BIA dei processi collegati con ``system-process``);
    se nessun processo ha una criticità vale il valore manuale ``bia_criticality_manual``.
    """

    system_type = models.CharField(max_length=60, blank=True)
    bia_criticality = models.CharField(max_length=60, blank=True)
    bia_criticality_manual = models.CharField(max_length=60, blank=True)
    bia_criticality_source = models.CharField(
        max_length=10, blank=True
    )  # computed | manual | vuoto
    regulatory_qualifications = models.JSONField(default=list, blank=True)
    context_factors = models.JSONField(default=list, blank=True)
    context_notes = models.TextField(blank=True)
    operation_types = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=20, blank=True)
    notes = models.TextField(blank=True)

    class Meta(EntityBase.Meta):
        pass


class Hardware(EntityBase):
    """Dispositivi e infrastrutture fisiche. Gerarchico ('hardware-children'): un rack contiene dei server."""

    class Meta(EntityBase.Meta):
        pass


class Software(EntityBase):
    """Applicazioni e sistemi software."""

    class Meta(EntityBase.Meta):
        pass


class Network(EntityBase):
    """Reti (LAN, VLAN, WAN, VPN…)."""

    class Meta(EntityBase.Meta):
        pass


class Person(EntityBase):
    """Persona. ``user`` la abbina a un utente GRaCe (destinatario di notifiche, ambito dati)."""

    email = models.CharField(max_length=254, blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta(EntityBase.Meta):
        pass


class Site(EntityBase):
    """Sedi, edifici e locali. Gerarchico ('site-children')."""

    class Meta(EntityBase.Meta):
        pass


class Organization(EntityBase):
    """Struttura organizzativa e terze parti: il campo «Tipo» (reparto, funzione, fornitore…) li distingue.
    Gerarchico ('organization-children'). I fornitori collegati ai contratti vivono qui."""

    class Meta(EntityBase.Meta):
        pass


class Process(EntityBase):
    """Processo aziendale. Gerarchico tramite 'process-children'.

    ``bia_criticality`` e ``nis_categorization`` sono manuali fino al modulo BIA (specifica §12)."""

    bia_criticality = models.CharField(max_length=60, blank=True)
    nis_categorization = models.CharField(max_length=60, blank=True)

    class Meta(EntityBase.Meta):
        pass


class Contract(EntityBase):
    """Contratto = fornitura (§9.2): gli assessment di terze parti si fanno su di esso (modulo ``suppliers``)."""

    subject = models.TextField(blank=True)
    technical_referent = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    supplier_contacts = models.JSONField(default=list, blank=True)
    supply_status = models.CharField(max_length=20, blank=True, db_index=True)
    supply_classification = models.CharField(max_length=60, blank=True)
    supply_risk_level = models.CharField(max_length=60, blank=True)
    next_review_date = models.DateField(null=True, blank=True)
    offboarding_notes = models.TextField(blank=True)

    class Meta(EntityBase.Meta):
        pass


class DataAsset(EntityBase):
    """Dati e informazioni (categorie di dati)."""

    class Meta(EntityBase.Meta):
        pass


class DataFlow(EntityBase):
    """Flussi di dati tra sistemi e organizzazioni."""

    class Meta(EntityBase.Meta):
        pass


register_entity(
    System,
    key="system",
    module="inventory",
    plural="systems",
    prefix="SYS",
    unit_connection="system-organization",
    fields=[
        FieldSpec("system_type", "catalog", required=True, catalog="system_types"),
        FieldSpec(
            "status",
            "select",
            choices=("in_esercizio", "in_dismissione", "dismesso"),
            default="in_esercizio",
        ),
        FieldSpec("bia_criticality", "catalog", editable=False, catalog="bia_scale"),
        FieldSpec(
            "bia_criticality_source", "select", editable=False, choices=("computed", "manual")
        ),
        FieldSpec("bia_criticality_manual", "catalog", catalog="bia_scale"),
        FieldSpec(
            "regulatory_qualifications", "multi_catalog", catalog="regulatory_qualifications"
        ),
        FieldSpec("context_factors", "multi_catalog", catalog="context_factors"),
        FieldSpec("context_notes", "long_text"),
        FieldSpec("operation_types", "multi_catalog", catalog="operation_types"),
        FieldSpec("notes", "long_text"),
    ],
    list_fields=("system_type", "bia_criticality", "regulatory_qualifications", "status"),
    filter_fields=("system_type", "bia_criticality", "regulatory_qualifications", "status"),
)
register_entity(Hardware, key="hardware", module="inventory", plural="hardware", prefix="HW")
register_entity(Software, key="software", module="inventory", plural="software", prefix="SW")
register_entity(Network, key="network", module="inventory", plural="networks", prefix="NET")
register_entity(
    Person,
    key="person",
    module="inventory",
    plural="people",
    prefix="PER",
    unit_connection="person-organization",
    fields=[FieldSpec("email", "text", max_length=254), FieldSpec("user", "user")],
)
register_entity(Site, key="site", module="inventory", plural="sites", prefix="SIT")
register_entity(
    Organization,
    key="organization",
    module="inventory",
    plural="organizations",
    prefix="ORG",
    unit_self=True,
)
register_entity(
    Process,
    key="process",
    module="inventory",
    plural="processes",
    prefix="PRC",
    unit_connection="process-organization",
    fields=[
        FieldSpec("bia_criticality", "catalog", catalog="bia_scale"),
        FieldSpec("nis_categorization", "catalog", catalog="nis_categorization"),
    ],
)
SUPPLY_STATES = ("in_valutazione", "attiva", "in_rinnovo", "cessata")
register_entity(
    Contract,
    key="contract",
    module="inventory",
    plural="contracts",
    prefix="CTR",
    assigned_fields=("technical_referent",),
    fields=[
        FieldSpec("subject", "long_text"),
        FieldSpec("technical_referent", "user"),
        FieldSpec("supplier_contacts", "json", default=[]),
        FieldSpec("supply_status", "select", choices=SUPPLY_STATES, default="in_valutazione"),
        FieldSpec("supply_classification", "catalog", catalog="supply_classification"),
        FieldSpec("supply_risk_level", "catalog", catalog="supply_risk_level"),
        FieldSpec("next_review_date", "date"),
        FieldSpec("offboarding_notes", "long_text"),
    ],
    list_fields=(
        "supply_status",
        "supply_classification",
        "supply_risk_level",
        "technical_referent",
        "next_review_date",
    ),
    filter_fields=("supply_status", "supply_classification", "supply_risk_level"),
)
register_entity(DataAsset, key="data", module="inventory", plural="data", prefix="DAT")
register_entity(DataFlow, key="flow", module="inventory", plural="flows", prefix="FLW")
