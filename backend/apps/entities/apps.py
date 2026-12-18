from django.apps import AppConfig


class EntitiesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.entities"
    label = "entities"

    def ready(self):
        from django.db.models.signals import post_migrate

        from .defaults import ensure_default_connections, ensure_default_fields

        post_migrate.connect(
            ensure_default_connections, sender=self, dispatch_uid="grc_conn_defaults"
        )
        post_migrate.connect(ensure_default_fields, sender=self, dispatch_uid="grc_field_defaults")
