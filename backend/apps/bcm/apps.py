from django.apps import AppConfig


class BcmConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.bcm"
    label = "bcm"

    def ready(self):
        from . import derived  # noqa: F401  (registra gli hook)
