from apps.entities.models import EntityBase
from apps.entities.registry import register_entity


class Asset(EntityBase):
    """Asset (hardware, dati, servizi…). Gerarchico tramite la connessione 'asset-children'."""

    class Meta(EntityBase.Meta):
        pass


class System(EntityBase):
    class Meta(EntityBase.Meta):
        pass


class Process(EntityBase):
    """Processo aziendale. Gerarchico tramite 'process-children'."""

    class Meta(EntityBase.Meta):
        pass


class BusinessFunction(EntityBase):
    class Meta(EntityBase.Meta):
        pass


class Department(EntityBase):
    class Meta(EntityBase.Meta):
        pass


register_entity(Asset, key="asset", module="inventory", plural="assets")
register_entity(System, key="system", module="inventory", plural="systems")
register_entity(Process, key="process", module="inventory", plural="processes")
register_entity(
    BusinessFunction, key="business_function", module="inventory", plural="business-functions"
)
register_entity(Department, key="department", module="inventory", plural="departments")
