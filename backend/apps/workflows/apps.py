from django.apps import AppConfig


class WorkflowsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.workflows"
    label = "workflows"

    def ready(self):
        from apps.core import statemachine

        from . import runtime

        statemachine.set_overlay_provider(runtime.load_overlays)
