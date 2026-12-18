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
    """Processo aziendale. Gerarchico tramite 'process-children'."""

    class Meta(EntityBase.Meta):
        pass


class Contract(EntityBase):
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
)
register_entity(Contract, key="contract", module="inventory", plural="contracts", prefix="CTR")
register_entity(DataAsset, key="data", module="inventory", plural="data", prefix="DAT")
register_entity(DataFlow, key="flow", module="inventory", plural="flows", prefix="FLW")
