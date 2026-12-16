"""Registro dei tipi di entità.

Un tipo di entità è un modello che estende ``EntityBase`` e si registra con ``register_entity``.
Da quel momento ottiene gratis: API CRUD, custom fields, connections, storico, permessi e UI generica.
"""

from __future__ import annotations

from dataclasses import dataclass

from django.db.models.signals import post_delete


@dataclass(frozen=True)
class EntitySpec:
    key: str  # es. "asset": identificatore stabile (permessi, connections, storico)
    model: type
    module: str  # sezione dell'app a cui appartiene
    plural: str  # segmento URL: /api/<module>/<plural>/

    @property
    def path(self) -> str:
        return f"/{self.module}/{self.plural}"


_REGISTRY: dict[str, EntitySpec] = {}


def register_entity(model, *, key: str, module: str, plural: str) -> EntitySpec:
    if key in _REGISTRY:
        raise ValueError(f"Entità già registrata: {key}")
    spec = EntitySpec(key=key, model=model, module=module, plural=plural)
    _REGISTRY[key] = spec
    post_delete.connect(_cleanup_connections, sender=model, dispatch_uid=f"grc_cleanup_{key}")
    return spec


def _cleanup_connections(sender, instance, **kwargs):
    """Rete di sicurezza: cancellazioni fuori dal service non lasciano connessioni orfane."""
    from .models import Connection

    spec = spec_for_model(sender)
    if spec:
        Connection.objects.filter(from_type=spec.key, from_id=instance.pk).delete()
        Connection.objects.filter(to_type=spec.key, to_id=instance.pk).delete()


def get_spec(key: str) -> EntitySpec | None:
    return _REGISTRY.get(key)


def spec_for_model(model) -> EntitySpec | None:
    return next((s for s in _REGISTRY.values() if s.model is model), None)


def all_specs() -> list[EntitySpec]:
    from django.conf import settings

    disabled = settings.DISABLED_MODULES
    return [s for s in _REGISTRY.values() if s.module not in disabled]


def specs_for_module(module: str) -> list[EntitySpec]:
    return [s for s in all_specs() if s.module == module]
