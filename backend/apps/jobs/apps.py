from django.apps import AppConfig


class JobsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.jobs"
    label = "jobs"

    def ready(self):
        from django.db.models.signals import post_migrate

        from .runner import ensure_default_schedules

        post_migrate.connect(
            ensure_default_schedules, sender=self, dispatch_uid="grc_job_schedules"
        )
