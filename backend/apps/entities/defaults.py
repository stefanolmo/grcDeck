"""Impostazioni di sistema dell'Inventario, create o aggiornate a ogni migrate (idempotenti).

- Tipi di collegamento predefiniti (non cancellabili, ma disattivabili dall'admin).
- Campi personalizzati di base: creati solo se mancano, mai sovrascritti (l'admin può modificarli o disattivarli).
"""

DEFAULT_CONNECTIONS = [
    dict(
        name="document-requirement",
        from_type="document",
        to_type="requirement",
        hierarchical=False,
        forward_labels={"it": "Requisiti soddisfatti", "en": "Requirements met"},
        reverse_labels={"it": "Documenti", "en": "Documents"},
    ),
    dict(
        name="document-process",
        from_type="document",
        to_type="process",
        hierarchical=False,
        forward_labels={"it": "Processi", "en": "Processes"},
        reverse_labels={"it": "Documenti", "en": "Documents"},
    ),
    dict(
        name="document-system",
        from_type="document",
        to_type="system",
        hierarchical=False,
        forward_labels={"it": "Sistemi", "en": "Systems"},
        reverse_labels={"it": "Documenti", "en": "Documents"},
    ),
    dict(
        name="document-scenario",
        from_type="document",
        to_type="risk_scenario",
        hierarchical=False,
        forward_labels={"it": "Scenari di rischio", "en": "Risk scenarios"},
        reverse_labels={"it": "Documenti", "en": "Documents"},
    ),
    dict(
        name="document-owner-unit",
        from_type="document",
        to_type="organization",
        hierarchical=False,
        forward_labels={"it": "Articolazione owner", "en": "Owner unit"},
        reverse_labels={"it": "Documenti di competenza", "en": "Documents owned"},
    ),
    dict(
        name="document-target-unit",
        from_type="document",
        to_type="organization",
        hierarchical=False,
        forward_labels={"it": "Articolazioni destinatarie", "en": "Target units"},
        reverse_labels={"it": "Documenti destinati", "en": "Documents addressed"},
    ),
    dict(
        name="treatment-item-organization",
        from_type="treatment_item",
        to_type="organization",
        hierarchical=False,
        forward_labels={"it": "Owner (articolazioni)", "en": "Owners (units)"},
        reverse_labels={"it": "Righe di piano in carico", "en": "Plan items owned"},
    ),
    dict(
        name="treatment-item-action",
        from_type="treatment_item",
        to_type="action",
        hierarchical=False,
        forward_labels={"it": "Misure di sicurezza ulteriori", "en": "Further security measures"},
        reverse_labels={"it": "Righe di piano", "en": "Plan items"},
    ),
    dict(
        name="requirement-status-organization",
        from_type="requirement_status",
        to_type="organization",
        hierarchical=False,
        forward_labels={"it": "Articolazione responsabile", "en": "Responsible unit"},
        reverse_labels={"it": "Requisiti in carico", "en": "Requirements owned"},
    ),
    dict(
        name="requirement-status-system",
        from_type="requirement_status",
        to_type="system",
        hierarchical=False,
        forward_labels={
            "it": "Sistemi con copertura volontaria",
            "en": "Systems with voluntary coverage",
        },
        reverse_labels={
            "it": "Requisiti coperti volontariamente",
            "en": "Requirements voluntarily covered",
        },
    ),
    dict(
        name="action-organization",
        from_type="action",
        to_type="organization",
        hierarchical=False,
        forward_labels={"it": "Articolazione responsabile", "en": "Responsible unit"},
        reverse_labels={"it": "Azioni", "en": "Actions"},
    ),
    dict(
        name="action-requirement",
        from_type="action",
        to_type="requirement",
        hierarchical=False,
        forward_labels={"it": "Requisiti", "en": "Requirements"},
        reverse_labels={"it": "Azioni", "en": "Actions"},
    ),
    dict(
        name="system-process",
        from_type="system",
        to_type="process",
        hierarchical=False,
        forward_labels={"it": "Processi supportati", "en": "Processes supported"},
        reverse_labels={"it": "Sistemi di supporto", "en": "Supporting systems"},
    ),
    dict(
        name="system-hardware",
        from_type="system",
        to_type="hardware",
        hierarchical=False,
        forward_labels={"it": "Hardware", "en": "Hardware"},
        reverse_labels={"it": "Sistemi", "en": "Systems"},
    ),
    dict(
        name="system-software",
        from_type="system",
        to_type="software",
        hierarchical=False,
        forward_labels={"it": "Software", "en": "Software"},
        reverse_labels={"it": "Sistemi", "en": "Systems"},
    ),
    dict(
        name="system-network",
        from_type="system",
        to_type="network",
        hierarchical=False,
        forward_labels={"it": "Reti", "en": "Networks"},
        reverse_labels={"it": "Sistemi", "en": "Systems"},
    ),
    dict(
        name="system-data",
        from_type="system",
        to_type="data",
        hierarchical=False,
        forward_labels={"it": "Dati trattati", "en": "Data handled"},
        reverse_labels={"it": "Sistemi", "en": "Systems"},
    ),
    dict(
        name="system-organization",
        from_type="system",
        to_type="organization",
        hierarchical=False,
        forward_labels={
            "it": "Articolazione o fornitore responsabile",
            "en": "Responsible unit or supplier",
        },
        reverse_labels={"it": "Sistemi gestiti", "en": "Managed systems"},
    ),
    dict(
        name="incident-system",
        from_type="incident",
        to_type="system",
        hierarchical=False,
        forward_labels={"it": "Sistemi coinvolti", "en": "Systems involved"},
        reverse_labels={"it": "Incidenti", "en": "Incidents"},
    ),
    dict(
        name="incident-process",
        from_type="incident",
        to_type="process",
        hierarchical=False,
        forward_labels={"it": "Processi coinvolti", "en": "Processes involved"},
        reverse_labels={"it": "Incidenti", "en": "Incidents"},
    ),
    dict(
        name="incident-contract",
        from_type="incident",
        to_type="contract",
        hierarchical=False,
        forward_labels={"it": "Forniture coinvolte", "en": "Supplies involved"},
        reverse_labels={"it": "Incidenti", "en": "Incidents"},
    ),
    dict(
        name="incident-organization",
        from_type="incident",
        to_type="organization",
        hierarchical=False,
        forward_labels={
            "it": "Fornitori o articolazioni coinvolti",
            "en": "Suppliers or units involved",
        },
        reverse_labels={"it": "Incidenti", "en": "Incidents"},
    ),
    dict(
        name="incident-scenario",
        from_type="incident",
        to_type="risk_scenario",
        hierarchical=False,
        forward_labels={"it": "Scenari di rischio", "en": "Risk scenarios"},
        reverse_labels={"it": "Incidenti", "en": "Incidents"},
    ),
    dict(
        name="incident-document",
        from_type="incident",
        to_type="document",
        hierarchical=False,
        forward_labels={"it": "Documenti correlati", "en": "Related documents"},
        reverse_labels={"it": "Incidenti", "en": "Incidents"},
    ),
    dict(
        name="audit-framework",
        from_type="audit",
        to_type="framework",
        hierarchical=False,
        forward_labels={"it": "Framework in ambito", "en": "Frameworks in scope"},
        reverse_labels={"it": "Audit", "en": "Audits"},
    ),
    dict(
        name="audit-requirement",
        from_type="audit",
        to_type="requirement",
        hierarchical=False,
        forward_labels={"it": "Requisiti in ambito", "en": "Requirements in scope"},
        reverse_labels={"it": "Audit", "en": "Audits"},
    ),
    dict(
        name="audit-process",
        from_type="audit",
        to_type="process",
        hierarchical=False,
        forward_labels={"it": "Processi in ambito", "en": "Processes in scope"},
        reverse_labels={"it": "Audit", "en": "Audits"},
    ),
    dict(
        name="audit-system",
        from_type="audit",
        to_type="system",
        hierarchical=False,
        forward_labels={"it": "Sistemi in ambito", "en": "Systems in scope"},
        reverse_labels={"it": "Audit", "en": "Audits"},
    ),
    dict(
        name="audit-contract",
        from_type="audit",
        to_type="contract",
        hierarchical=False,
        forward_labels={"it": "Forniture in ambito", "en": "Supplies in scope"},
        reverse_labels={"it": "Audit", "en": "Audits"},
    ),
    dict(
        name="audit-organization",
        from_type="audit",
        to_type="organization",
        hierarchical=False,
        forward_labels={
            "it": "Fornitori o articolazioni in ambito",
            "en": "Suppliers or units in scope",
        },
        reverse_labels={"it": "Audit", "en": "Audits"},
    ),
    dict(
        name="finding-requirement",
        from_type="finding",
        to_type="requirement",
        hierarchical=False,
        forward_labels={"it": "Requisiti interessati", "en": "Requirements concerned"},
        reverse_labels={"it": "Rilievi", "en": "Findings"},
    ),
    dict(
        name="finding-organization",
        from_type="finding",
        to_type="organization",
        hierarchical=False,
        forward_labels={"it": "Articolazione responsabile", "en": "Responsible unit"},
        reverse_labels={"it": "Rilievi", "en": "Findings"},
    ),
    dict(
        name="contract-system",
        from_type="contract",
        to_type="system",
        hierarchical=False,
        forward_labels={"it": "Sistemi coperti", "en": "Systems covered"},
        reverse_labels={"it": "Forniture", "en": "Supplies"},
    ),
    dict(
        name="hardware-children",
        from_type="hardware",
        to_type="hardware",
        hierarchical=True,
        forward_labels={"it": "Componenti", "en": "Components"},
        reverse_labels={"it": "Parte di", "en": "Part of"},
    ),
    dict(
        name="hardware-site",
        from_type="hardware",
        to_type="site",
        hierarchical=False,
        forward_labels={"it": "Sede", "en": "Site"},
        reverse_labels={"it": "Hardware presente", "en": "Hardware on site"},
    ),
    dict(
        name="hardware-network",
        from_type="hardware",
        to_type="network",
        hierarchical=False,
        forward_labels={"it": "Reti collegate", "en": "Connected networks"},
        reverse_labels={"it": "Hardware collegato", "en": "Connected hardware"},
    ),
    dict(
        name="software-hardware",
        from_type="software",
        to_type="hardware",
        hierarchical=False,
        forward_labels={"it": "Eseguito su", "en": "Runs on"},
        reverse_labels={"it": "Software installato", "en": "Installed software"},
    ),
    dict(
        name="network-site",
        from_type="network",
        to_type="site",
        hierarchical=False,
        forward_labels={"it": "Sedi servite", "en": "Sites served"},
        reverse_labels={"it": "Reti", "en": "Networks"},
    ),
    dict(
        name="site-children",
        from_type="site",
        to_type="site",
        hierarchical=True,
        forward_labels={"it": "Locali e sedi interne", "en": "Inner sites"},
        reverse_labels={"it": "Ubicata in", "en": "Located in"},
    ),
    dict(
        name="organization-children",
        from_type="organization",
        to_type="organization",
        hierarchical=True,
        forward_labels={"it": "Unità subordinate", "en": "Sub-units"},
        reverse_labels={"it": "Dipende da", "en": "Reports to"},
    ),
    dict(
        name="person-organization",
        from_type="person",
        to_type="organization",
        hierarchical=False,
        forward_labels={"it": "Organizzazione", "en": "Organization"},
        reverse_labels={"it": "Persone", "en": "People"},
    ),
    dict(
        name="process-children",
        from_type="process",
        to_type="process",
        hierarchical=True,
        forward_labels={"it": "Sotto-processi", "en": "Sub-processes"},
        reverse_labels={"it": "Processo padre", "en": "Parent process"},
    ),
    dict(
        name="process-organization",
        from_type="process",
        to_type="organization",
        hierarchical=False,
        forward_labels={"it": "Unità responsabili", "en": "Responsible units"},
        reverse_labels={"it": "Processi", "en": "Processes"},
    ),
    dict(
        name="process-software",
        from_type="process",
        to_type="software",
        hierarchical=False,
        forward_labels={"it": "Software utilizzati", "en": "Software used"},
        reverse_labels={"it": "Processi supportati", "en": "Processes supported"},
    ),
    dict(
        name="contract-organization",
        from_type="contract",
        to_type="organization",
        hierarchical=False,
        forward_labels={"it": "Controparte", "en": "Counterparty"},
        reverse_labels={"it": "Contratti", "en": "Contracts"},
    ),
    dict(
        name="contract-software",
        from_type="contract",
        to_type="software",
        hierarchical=False,
        forward_labels={"it": "Software coperto", "en": "Software covered"},
        reverse_labels={"it": "Contratti", "en": "Contracts"},
    ),
    dict(
        name="contract-hardware",
        from_type="contract",
        to_type="hardware",
        hierarchical=False,
        forward_labels={"it": "Hardware coperto", "en": "Hardware covered"},
        reverse_labels={"it": "Contratti", "en": "Contracts"},
    ),
    dict(
        name="data-software",
        from_type="data",
        to_type="software",
        hierarchical=False,
        forward_labels={"it": "Conservato in", "en": "Stored in"},
        reverse_labels={"it": "Dati trattati", "en": "Data handled"},
    ),
    dict(
        name="data-process",
        from_type="data",
        to_type="process",
        hierarchical=False,
        forward_labels={"it": "Processi che lo trattano", "en": "Processes using it"},
        reverse_labels={"it": "Dati trattati", "en": "Data handled"},
    ),
    dict(
        name="flow-data",
        from_type="flow",
        to_type="data",
        hierarchical=False,
        forward_labels={"it": "Dati trasferiti", "en": "Data transferred"},
        reverse_labels={"it": "Flussi", "en": "Flows"},
    ),
    dict(
        name="flow-source-software",
        from_type="flow",
        to_type="software",
        hierarchical=False,
        forward_labels={"it": "Sistema di origine", "en": "Source system"},
        reverse_labels={"it": "Flussi in uscita", "en": "Outgoing flows"},
    ),
    dict(
        name="flow-destination-software",
        from_type="flow",
        to_type="software",
        hierarchical=False,
        forward_labels={"it": "Sistema di destinazione", "en": "Destination system"},
        reverse_labels={"it": "Flussi in entrata", "en": "Incoming flows"},
    ),
    dict(
        name="flow-source-organization",
        from_type="flow",
        to_type="organization",
        hierarchical=False,
        forward_labels={"it": "Organizzazione di origine", "en": "Source organization"},
        reverse_labels={"it": "Flussi in uscita", "en": "Outgoing flows"},
    ),
    dict(
        name="flow-destination-organization",
        from_type="flow",
        to_type="organization",
        hierarchical=False,
        forward_labels={"it": "Organizzazione destinataria", "en": "Destination organization"},
        reverse_labels={"it": "Flussi in entrata", "en": "Incoming flows"},
    ),
]


def _opt(value, it, en, tone=None):
    o = {"value": value, "labels": {"it": it, "en": en}}
    if tone:
        o["tone"] = tone
    return o


DEFAULT_FIELDS = [
    dict(
        entity_type="organization",
        name="kind",
        type="select",
        required=True,
        position=0,
        labels={"it": "Tipo", "en": "Type"},
        options=[
            _opt("department", "Reparto", "Department"),
            _opt("business_function", "Funzione aziendale", "Business function"),
            _opt("supplier", "Fornitore", "Supplier"),
            _opt("other", "Altro", "Other"),
        ],
    ),
    dict(
        entity_type="contract",
        name="start_date",
        type="date",
        position=0,
        labels={"it": "Data di inizio", "en": "Start date"},
    ),
    dict(
        entity_type="contract",
        name="end_date",
        type="date",
        position=1,
        labels={"it": "Data di scadenza", "en": "End date"},
    ),
    dict(
        entity_type="data",
        name="classification",
        type="select",
        position=0,
        labels={"it": "Classificazione", "en": "Classification"},
        options=[
            _opt("public", "Pubblico", "Public", "neutral"),
            _opt("internal", "Interno", "Internal", "info"),
            _opt("confidential", "Riservato", "Confidential", "warn"),
            _opt("restricted", "Strettamente riservato", "Restricted", "high"),
        ],
    ),
    dict(
        entity_type="data",
        name="personal_data",
        type="checkbox",
        position=1,
        labels={"it": "Contiene dati personali", "en": "Contains personal data"},
    ),
]


def ensure_default_connections(sender=None, **kwargs):
    from .models import ConnectionDefinition
    from .registry import get_spec

    for d in DEFAULT_CONNECTIONS:
        if get_spec(d["from_type"]) is None or get_spec(d["to_type"]) is None:
            continue  # modulo spento o non ancora installato
        ConnectionDefinition.objects.update_or_create(
            name=d["name"], defaults={**d, "is_system": True}
        )


def ensure_default_fields(sender=None, **kwargs):
    from .models import CustomFieldDefinition
    from .registry import get_spec

    for d in DEFAULT_FIELDS:
        if get_spec(d["entity_type"]) is None:
            continue
        # get_or_create: un campo già presente (magari modificato o disattivato dall'admin) non si tocca
        CustomFieldDefinition.objects.get_or_create(
            entity_type=d["entity_type"],
            name=d["name"],
            defaults={k: v for k, v in d.items() if k not in ("entity_type", "name")},
        )
