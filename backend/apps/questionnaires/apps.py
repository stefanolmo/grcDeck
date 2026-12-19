from django.apps import AppConfig


class QuestionnairesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.questionnaires"
    label = "questionnaires"

    def ready(self):
        from . import derived, machines  # noqa: F401
