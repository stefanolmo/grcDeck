"""Definizioni di connessione di sistema (create/aggiornate a ogni migrate)."""

DEFAULT_CONNECTIONS = [
    dict(
        name="asset-children",
        from_type="asset",
        to_type="asset",
        hierarchical=True,
        forward_labels={"it": "Componenti", "en": "Components"},
        reverse_labels={"it": "Parte di", "en": "Part of"},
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
        name="system-assets",
        from_type="system",
        to_type="asset",
        forward_labels={"it": "Asset del sistema", "en": "System assets"},
        reverse_labels={"it": "Sistemi", "en": "Systems"},
    ),
    dict(
        name="process-systems",
        from_type="process",
        to_type="system",
        forward_labels={"it": "Sistemi utilizzati", "en": "Systems used"},
        reverse_labels={"it": "Processi supportati", "en": "Processes supported"},
    ),
    dict(
        name="process-functions",
        from_type="process",
        to_type="business_function",
        forward_labels={"it": "Funzioni aziendali", "en": "Business functions"},
        reverse_labels={"it": "Processi", "en": "Processes"},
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
