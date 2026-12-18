from django.apps import AppConfig


class NotificationsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.notifications"
    label = "notifications"

    def ready(self):
        from apps.jobs.registry import register_schedule

        from . import services  # noqa: F401  (registra i job)

        register_schedule("notifications.digest", "notifications.digest", every_seconds=3600)
