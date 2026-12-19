from django.apps import AppConfig


class SuppliersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.suppliers"
    label = "suppliers"

    def ready(self):
        from . import derived, machines, services  # noqa: F401
