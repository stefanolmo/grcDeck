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
    prefix: str = ""  # prefisso del codice visibile (SYS → SYS-001); vuoto = solo #id
    code_digits: int = 3
    fields: tuple = ()  # FieldSpec: campi di modello tipizzati (vedi modelfields.py)
    # Ambito «della mia articolazione»: nome del collegamento verso Organizzazione che dice a quale
    # articolazione appartiene l'elemento (o ``unit_self`` per l'Organizzazione stessa). Senza: nessun effetto.
    unit_connection: str | None = None
    unit_self: bool = False
    # Campi utente che, oltre ai responsabili, fanno un elemento «assegnato a me» (es. l'assegnatario di un'azione)
    assigned_fields: tuple = ()
    # Chiave di business (nomi di campo, "name" incluso): unicità controllata dai service e chiave di upsert degli import
    business_key: tuple = ()
    search_fields: tuple = ()  # campi di testo del modello inclusi nella ricerca per nome
    aliases: tuple = ()  # altri segmenti URL che servono la stessa API (es. dopo una ridenominazione)
    nav: bool = True  # False: non compare come scheda del modulo (entità figlia, usata dentro un'altra pagina)
    name_derived: bool = (
        False  # il nome si deriva da altri campi (hook before_save): il client può ometterlo
    )
    list_fields: tuple = ()  # campi di modello mostrati come colonne nella lista
    filter_fields: tuple = ()  # campi di modello offerti come filtri nella lista

    def code(self, incremental_id: int) -> str:
        if not self.prefix:
            return f"#{incremental_id}"
        return f"{self.prefix}-{incremental_id:0{self.code_digits}d}"

    def field(self, name: str):
        return next((f for f in self.fields if f.name == name), None)

    @property
    def path(self) -> str:
        return f"/{self.module}/{self.plural}"


_REGISTRY: dict[str, EntitySpec] = {}


def register_entity(
    model,
    *,
    key: str,
    module: str,
    plural: str,
    prefix: str = "",
    code_digits: int = 3,
    fields=(),
    unit_connection: str | None = None,
    unit_self: bool = False,
    list_fields=(),
    filter_fields=(),
    assigned_fields=(),
    business_key=(),
    search_fields=(),
    name_derived=False,
    nav=True,
    aliases=(),
) -> EntitySpec:
    if key in _REGISTRY:
        raise ValueError(f"Entità già registrata: {key}")
    reserved = {
        "id",
        "incremental_id",
        "name",
        "description",
        "custom_fields",
        "version",
        "created_at",
        "updated_at",
        "created_by",
        "updated_by",
        "responsible_users",
    }
    clash = [f.name for f in fields if f.name in reserved]
    if clash:
        raise ValueError(f"{key}: i campi {clash} sono riservati al motore di entità")
    spec = EntitySpec(
        key=key,
        model=model,
        module=module,
        plural=plural,
        prefix=prefix,
        code_digits=code_digits,
        fields=tuple(fields),
        unit_connection=unit_connection,
        unit_self=unit_self,
        list_fields=tuple(list_fields),
        filter_fields=tuple(filter_fields),
        assigned_fields=tuple(assigned_fields),
        business_key=tuple(business_key),
        search_fields=tuple(search_fields),
        name_derived=name_derived,
        nav=nav,
        aliases=tuple(aliases),
    )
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
