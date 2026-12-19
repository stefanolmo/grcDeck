from django.apps import AppConfig


class PoliciesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.policies"
    label = "policies"

    def ready(self):
        from . import derived, machines, services  # noqa: F401
