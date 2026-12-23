from django.apps import AppConfig


class BcmConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.bcm"
    label = "bcm"

    def ready(self):
        from . import analysis, continuity, derived, machines, reactions  # noqa: F401  (registra hook e macchine a stati)

        analysis.register_check(continuity.coherence_checks)
